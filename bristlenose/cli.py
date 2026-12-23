"""Command-line interface for Bristlenose."""

from __future__ import annotations

import asyncio
import os
import shlex
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, NoReturn

import typer
from rich.console import Console

from bristlenose import __version__, startup_trace
from bristlenose.config import load_settings
from bristlenose.cost import compute_run_cost
from bristlenose.events import CauseCategoryEnum, KindEnum, PipelineAbandonedError
from bristlenose.i18n import SUPPORTED_LOCALES as _I18N_LOCALES
from bristlenose.i18n import set_locale as _set_locale
from bristlenose.ports import DEFAULT_SERVE_PORT, PORT_SCAN_ATTEMPTS
from bristlenose.preflight import PreflightAbortedError
from bristlenose.preflight.whisper import WHISPER_SIZE_HUMAN
from bristlenose.run_lifecycle import ConcurrentRunError, run_lifecycle
from bristlenose.ui_kinds import MessageKind, cli_prefix
from bristlenose.utils.fs import display_path
from bristlenose.utils.text import count_noun

startup_trace.mark("cli-imported")

if TYPE_CHECKING:  # imported lazily at runtime; mypy still resolves the name
    from collections.abc import Callable

    from fastapi import FastAPI

    from bristlenose.config import BristlenoseSettings
    from bristlenose.server.db import StudyIsNewerError, StudyUpgradeNeedsConsentError
    from bristlenose.status import ProjectStatus
    from bristlenose.timing import PipelineEvent, TimingEstimator
    from bristlenose.utils.study_startup import StudyStartupRefusedError

# Known commands — used by _maybe_inject_run() to detect bare directory arguments
_COMMANDS = {
    "run", "transcribe", "analyze", "analyse", "render", "doctor", "help", "configure", "use",
    "serve", "status", "codebooks", "pipeline", "delete-session",
}


def _maybe_inject_run() -> None:
    """If the first argument is a directory (not a command), inject 'run'.

    This allows `bristlenose project-ikea` as shorthand for `bristlenose run project-ikea`.
    """
    if len(sys.argv) < 2:
        return  # No arguments — let Typer show help

    first_arg = sys.argv[1]

    # Skip if it's a known command or a flag
    if first_arg in _COMMANDS or first_arg.startswith("-"):
        return

    # Check if it's an existing directory
    if Path(first_arg).is_dir():
        sys.argv.insert(1, "run")


# Inject 'run' before Typer parses arguments
_maybe_inject_run()


#: The CLI's own symbols, in plain ASCII, for output that is not UTF-8. One
#: character each for the status glyphs so a table keeps its columns. The dashes,
#: quotes and dots are here too: cp1252 can encode them, but PowerShell re-reads a
#: pipe in the OEM codepage and prints the em dash as "ù".
_ASCII_GLYPHS = str.maketrans({
    "✓": "+", "✗": "x", "⚠": "!", "ℹ": "i",
    "—": "-", "–": "-", "─": "-", "·": "-", "×": "x", "●": "*", "○": "o", "•": "*", "▸": ">",
    "→": "->", "⇒": "=>", "…": "...", "≥": ">=", "±": "+/-",
    "‘": "'", "’": "'", "“": '"', "”": '"',
})


class _AsciiGlyphStream:
    """Writes through to *stream*, translating ``_ASCII_GLYPHS`` on the way."""

    def __init__(self, stream: object) -> None:
        self._stream = stream

    def write(self, text: str) -> int:
        return self._stream.write(text.translate(_ASCII_GLYPHS))  # type: ignore[attr-defined,no-any-return]

    def __getattr__(self, name: str) -> object:
        return getattr(self._stream, name)


def _tolerate_narrow_output_encoding() -> None:
    """Make a non-UTF-8 stdout/stderr readable rather than a crash or a ``?``.

    A Windows console is UTF-8 (PEP 528), but redirected — ``> out.txt``, a
    pipe, PowerShell's ``| Out-Host`` — stdout takes the ANSI codepage, cp1252
    in the West, which has no ``✓``. Every command that printed one raised
    UnicodeEncodeError before any output; then, with ``errors="replace"``, a
    saved doctor log showed ``?`` for a pass and a fail alike. The CLI's own
    symbols now become ASCII (``+`` pass, ``x`` fail, ``!`` warning), and the
    codepage is kept for everything else, so a participant's accented name
    still reaches the file as it is.
    """
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        encoding = (getattr(stream, "encoding", None) or "").lower().replace("-", "")
        if encoding == "utf8" or isinstance(stream, _AsciiGlyphStream):
            continue
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(errors="replace")
            except (ValueError, OSError):
                pass
        setattr(sys, name, _AsciiGlyphStream(stream))


_tolerate_narrow_output_encoding()

app = typer.Typer(
    name="bristlenose",
    help="User-research transcription and quote extraction engine.",
    no_args_is_help=True,
)
# A line someone copies or clicks (a link, a token) prints with soft_wrap=True: Rich crops
# or folds every print at this width, no_wrap and overflow="ignore" included (23 Dec 2026).
console = Console(width=min(80, Console().width))


def _stdin_is_a_terminal() -> bool:
    """Whether a question can be asked and answered. A seam for tests."""
    # A closed stdin (`<&-`) is None, not a stream.
    return bool(getattr(sys.stdin, "isatty", lambda: False)() and sys.stdout.isatty())


def _project_name_for_run(
    given: str | None, output_dir: Path, fallback: str,
) -> tuple[str, bool]:
    """The name a run or analyze gives its project, and whether it was given.

    ``-p`` names or renames the project. Without it the project keeps the name
    its ``metadata.json`` already holds, so a re-run never resets a name to the
    folder's (the name is Bristlenose's own, ruling 10); only a project with no
    stored name takes ``fallback``. The second value says the name was chosen
    with ``-p``, now or by the run that stored it, and is written back so the
    importer applies it to the report (docs/design-project-name.md).

    Read before anything moves the output aside: ``--clean`` stashes the
    folder that holds the stored name.
    """
    if given is not None:
        name = given.strip()
        if not name:
            # The rename endpoint's rule, so a name the CLI accepts is one the
            # report can hold.
            _say(MessageKind.ERROR, "A project name cannot be empty.")
            raise typer.Exit(2)
        return name, True
    from bristlenose.stages.s12_render_output import stored_project_name

    stored, stored_given = stored_project_name(output_dir)
    if stored is not None:
        return stored, stored_given
    return fallback, False


def _confirm_clean_discards(output_dir: Path, project: str) -> None:
    """Ask before `--clean` discards the researcher's work on a report.

    Typing --clean is a deliberate act, but a terminal is easy to skim and the
    loss can't be undone (owner, 24 Oct 2026). Something counted, or a count
    that couldn't be taken, asks. **A real zero does not ask, on purpose**: the
    Mac's sheet always asks since 12 Nov 2026 (N130, option C), but the owner
    kept the command line silent there, since "the cli people get a bit less
    handholding" and an unattended `run --clean` must not start refusing.
    Where nobody can answer, it refuses rather than guess; --yes skips.
    """
    from bristlenose import curation_counts

    counts = curation_counts.read(output_dir)
    if counts is not None and counts.total == 0:
        return
    if not _stdin_is_a_terminal():
        if counts is None:
            reason = ("--clean may discard your stars, tags and edits on this study "
                      "(Bristlenose couldn't count them).")
        else:
            reason = (f"--clean would discard your work on this study: "
                      f"{', '.join(counts.lines())}.")
        _say(MessageKind.ERROR, f"{reason} Add --yes to re-analyse anyway.")
        raise typer.Exit(2)
    console.print(f"Re-analyse \u201c{project}\u201d?", markup=False)
    if counts is not None and counts.sessions:
        interviews = ("1 interview" if counts.sessions == 1
                      else f"all {count_noun(counts.sessions, 'interview')}")
        console.print(f"Bristlenose will transcribe and analyse {interviews} again from scratch.")
    if counts is None:
        console.print("Bristlenose couldn't count your stars, tags and edits \u2014 "
                      "re-analysing may discard them.")
    else:
        console.print("Your work on this study will be discarded:")
        for line in counts.lines():
            console.print(f"  {line}")
    if not typer.confirm("Discard it and re-analyse?", default=False):
        console.print("Nothing changed.")
        raise typer.Exit(0)


def _refuse_unsafe_study(output_dir: Path) -> None:
    from bristlenose.server.db import (
        StudyIsNewerError,
        StudyUpgradeNeedsConsentError,
        refuse_a_newer_study,
        refuse_an_unconsented_upgrade,
    )
    from bristlenose.utils.study_startup import StudyStartupRefusedError, require_study_startup

    # A newer build's study first: its events can't be read here, and the startup check
    # would refuse it as an unverifiable analysis rather than say "update" (review, 11 Dec).
    try:
        refuse_a_newer_study(output_dir)
    except StudyIsNewerError as exc:
        _refuse_newer_study(exc)
    try:
        refuse_an_unconsented_upgrade(output_dir)
    except StudyUpgradeNeedsConsentError as exc:
        _ask_before_upgrade(exc)
    try:
        require_study_startup(output_dir)
    except StudyStartupRefusedError as exc:
        _exit_startup_refusal(exc)


def _exit_startup_refusal(exc: StudyStartupRefusedError) -> NoReturn:
    from bristlenose.utils.study_startup import STUDY_STARTUP_REFUSAL_EXIT_CODE

    if os.environ.get("_BRISTLENOSE_HOSTED_BY_DESKTOP") == "1":
        import json

        facts = {"reason": exc.reason.value, "machine_name": exc.machine_name,
                 "started_at": exc.started_at}
        console.print("@study-startup-refused " + json.dumps(facts, ensure_ascii=False),
                      markup=False, highlight=False, soft_wrap=True)
    _say(MessageKind.WARNING, str(exc))
    raise typer.Exit(STUDY_STARTUP_REFUSAL_EXIT_CODE) from exc


def _refuse_newer_study(exc: StudyIsNewerError) -> NoReturn:
    """Name who made the study newer and say what to do (plan step 6, R8).

    The Mac gets the facts on one machine line and says it in its own words; the
    terminal gets the approved English (``utils/newer_study.py``).
    """
    from rich.markup import escape

    from bristlenose import __version__
    from bristlenose.utils.install_channel import writer_channel
    from bristlenose.utils.newer_study import desktop_facts, terminal_lines
    from bristlenose.utils.study_startup import STUDY_STARTUP_REFUSAL_EXIT_CODE

    lines = terminal_lines(exc, writer_channel(), __version__)
    hosted = os.environ.get("_BRISTLENOSE_HOSTED_BY_DESKTOP") == "1"
    if hosted:
        import json

        console.print("@study-startup-refused " + json.dumps(desktop_facts(exc), ensure_ascii=False),
                      markup=False, highlight=False, soft_wrap=True)
    _say(MessageKind.ERROR, escape(lines[0]))
    for line in lines[1:]:
        console.print("  " + line, markup=False, highlight=False)
    raise typer.Exit(STUDY_STARTUP_REFUSAL_EXIT_CODE if hosted else 2) from exc


def _ask_before_upgrade(exc: StudyUpgradeNeedsConsentError) -> NoReturn:
    """A .dmg beta or Debug build stops before an upgrade no release could open.

    The Mac asks "Work on a copy of this project?" and starts again with the answer
    (plan step 6). Nothing else sets the channels that ask, so the terminal line is for
    a maintainer who set one by hand.
    """
    from bristlenose.server.db import UPGRADE_CONSENT_ENV
    from bristlenose.utils.study_startup import STUDY_STARTUP_REFUSAL_EXIT_CODE

    hosted = os.environ.get("_BRISTLENOSE_HOSTED_BY_DESKTOP") == "1"
    if hosted:
        console.print('@study-startup-refused {"reason": "upgrade_needs_consent"}',
                      markup=False, highlight=False, soft_wrap=True)
    # The answer names the study it is for (db._answered_for), so "=1" is no answer.
    _say(MessageKind.WARNING,
         f"{exc} To go ahead, set {UPGRADE_CONSENT_ENV} to the study's bristlenose-output folder.")
    raise typer.Exit(STUDY_STARTUP_REFUSAL_EXIT_CODE if hosted else 2) from exc


def _create_admitted_app(project_dir: Path | None, dev: bool, verbose: bool) -> FastAPI:
    """Keep a second factory-level refusal on the same native/CLI error path."""
    from bristlenose.server.app import create_app
    from bristlenose.server.db import StudyIsNewerError, StudyUpgradeNeedsConsentError
    from bristlenose.server.study_format import NotAStudyError, StudyUpgradeError
    from bristlenose.utils.study_startup import StudyStartupRefusedError

    try:
        return create_app(project_dir=project_dir, dev=dev, verbose=verbose)
    except StudyStartupRefusedError as exc:
        _exit_startup_refusal(exc)
    except StudyIsNewerError as exc:
        # An older build on a newer study (N147): who made it newer, not a traceback.
        _refuse_newer_study(exc)
    except StudyUpgradeNeedsConsentError as exc:
        _ask_before_upgrade(exc)
    except (StudyUpgradeError, NotAStudyError) as exc:
        # Refused or rolled back, the study unchanged (docs/design-schema-evolution.md
        # R10). The message is written for the researcher; the cause is in the log.
        _say(MessageKind.ERROR, str(exc))
        raise typer.Exit(2) from None


def _say(kind: MessageKind, message: str, *, indent: str = "") -> None:
    """Print a status line prefixed with the canonical glyph for ``kind``.

    Glyph and colour come from :mod:`bristlenose.ui_kinds`. Use for any
    line that communicates state ("X happened" / "Y failed"); decorative
    ``[dim]…[/dim]`` annotations stay as plain ``console.print``.
    """
    console.print(f"{indent}{cli_prefix(kind)} {message}")


def _text(value: object) -> str:
    """A path or a name as Rich markup text.

    A folder called ``[draft] Acme`` is read by Rich as a style tag and loses its
    word, and one holding ``[/`` raises MarkupError (N150; the N107 class). Every
    path, folder or project name interpolated into a printed line goes through this.
    """
    from rich.markup import escape

    return escape(str(value))


def _refuse_missing_folder(path: Path) -> None:
    """Exit 1 with one plain line when ``path`` is not a folder (BR-26).

    ``status`` and ``serve`` take a folder from the user's own typing; one that does
    not exist is a typo, and saying "run bristlenose run" on it suggested analysing
    a folder that is not there (``serve`` raised a traceback).
    """
    try:
        if path.is_dir():
            return
        reason = "is not a folder" if path.exists() else "doesn't exist"
    except OSError:
        reason = "can't be read"  # permission or an unmounted volume: not "doesn't exist"
    _say(MessageKind.ERROR, f"[bold]{_text(path)}[/bold] {reason}. Check the folder name.")
    raise typer.Exit(1)


def _typed(command: str, *args: object) -> str:
    """A command as the shell reads it back, as Rich markup text (N149).

    ``bristlenose run 'Acme onboarding/'``: each argument quoted for the shell, so a
    pasted line is the command that was meant, and escaped for Rich so brackets
    survive.
    """
    return _text(" ".join([command, *(shlex.quote(str(a)) for a in args)]))


def _validate_codebook_slug(slug: str) -> None:
    """Raise ``typer.Exit(2)`` with the available-slugs list when ``slug`` is unknown.

    Cheap probe via :func:`bristlenose.server.codebook.get_template`; on miss,
    prints the recognised slugs and a pointer to ``bristlenose codebooks``.
    """
    from bristlenose.server.codebook import get_template, list_available_slugs

    if get_template(slug) is not None:
        return
    available = list_available_slugs()
    _say(MessageKind.ERROR, f"Unknown codebook: {slug!r}")
    if available:
        console.print(f"  Available: {', '.join(available)}")
    console.print("  Run [bold]bristlenose codebooks[/bold] for full details.")
    raise typer.Exit(2)


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"bristlenose {__version__}")
        raise typer.Exit()


def _lang_callback(value: str | None) -> None:
    if value:
        _set_locale(value)


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version", "-V",
            help="Show version and exit.",
            callback=_version_callback,
            is_eager=True,
        ),
    ] = False,
    lang: Annotated[
        str | None,
        typer.Option(
            "--lang",
            envvar="BRISTLENOSE_LANG",
            help=f"UI language ({', '.join(_I18N_LOCALES)}).",
            callback=_lang_callback,
            is_eager=True,
        ),
    ] = None,
) -> None:
    """User-research transcription and quote extraction engine."""


# ---------------------------------------------------------------------------
# Doctor helpers (needed by pipeline commands)
# ---------------------------------------------------------------------------

_DOCTOR_SENTINEL_DIR = Path("~/.config/bristlenose").expanduser()
_DOCTOR_SENTINEL_FILE = _DOCTOR_SENTINEL_DIR / ".doctor-ran"


def _doctor_sentinel_dir() -> Path:
    """Return sentinel directory, respecting $SNAP_USER_COMMON."""

    snap_common = os.environ.get("SNAP_USER_COMMON")
    if snap_common:
        return Path(snap_common)
    return _DOCTOR_SENTINEL_DIR


def _doctor_sentinel_file() -> Path:
    return _doctor_sentinel_dir() / ".doctor-ran"


def _should_auto_doctor() -> bool:
    """Check if auto-doctor should run (first run or version changed)."""
    sentinel = _doctor_sentinel_file()
    if not sentinel.exists():
        return True
    try:
        content = sentinel.read_text(encoding="utf-8").strip()
        return content != __version__
    except OSError:
        return True


def _install_man_page() -> None:
    """Install man page to ~/.local/share/man/man1/ for pip/pipx users.

    Skipped for every packaged install — snap, Homebrew and the Fedora RPM all
    install their own man page, and a second copy in the user's home is worse
    than none. `man` searches ~/.local/share/man BEFORE /usr/share/man, so the
    unowned copy wins; and because no package owns it, `dnf remove` (or
    `snap remove`, or `brew uninstall`) leaves it behind, so `man bristlenose`
    goes on working after the tool is gone, showing whatever version last
    wrote it. Observed on a Copr install, 27 Aug 2026.
    """
    import shutil

    from bristlenose.doctor_fixes import detect_install_method

    # One source of truth rather than a second set of sniffs — and a future
    # packager that drops the .install-method marker is covered automatically.
    if detect_install_method() != "pip":
        return

    source = Path(__file__).resolve().parent / "data" / "bristlenose.1"
    if not source.exists():
        return

    man_dir = Path.home() / ".local" / "share" / "man" / "man1"
    try:
        man_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, man_dir / "bristlenose.1")
    except OSError:
        pass  # non-critical


def _write_doctor_sentinel() -> None:
    """Write the sentinel file after a successful auto-doctor."""
    sentinel = _doctor_sentinel_file()
    try:
        sentinel.parent.mkdir(parents=True, exist_ok=True)
        sentinel.write_text(__version__, encoding="utf-8")
    except OSError:
        pass  # non-critical
    _install_man_page()


def _format_doctor_table(report: object) -> None:
    """Print the doctor results table using Rich."""
    from bristlenose.doctor import CheckStatus, DoctorReport

    assert isinstance(report, DoctorReport)

    for result in report.results:
        if result.status == CheckStatus.OK:
            icon = cli_prefix(MessageKind.SUCCESS)
        elif result.status == CheckStatus.WARN:
            icon = cli_prefix(MessageKind.WARNING)
        elif result.status == CheckStatus.FAIL:
            icon = cli_prefix(MessageKind.ERROR)
        else:
            icon = cli_prefix(MessageKind.SKIPPED)

        from rich.markup import escape

        # Escaped: details carry install specs, and Rich read `[voice]` in
        # `"bristlenose[voice]"` as a style tag and printed `"bristlenose"`.
        label = f"{escape(result.label):<16}"
        detail = f"[dim]{escape(result.detail)}[/dim]" if result.detail else ""
        console.print(f" {icon} {label}{detail}")


def _print_doctor_fixes(
    report: object, *, skip_keys: set[str] | None = None
) -> None:
    """Print fix instructions for failures and warnings.

    The table already shows what passed/failed/skipped with details.
    ``skip_keys`` lets the caller suppress fix messages that were already
    handled interactively (e.g. MLX auto-install prompt).
    """
    from bristlenose.doctor import DoctorReport
    from bristlenose.doctor_fixes import get_fix

    assert isinstance(report, DoctorReport)

    failures = report.failures
    warnings = report.warnings

    all_fixable = failures + warnings
    if skip_keys:
        all_fixable = [r for r in all_fixable if r.fix_key not in skip_keys]
    if all_fixable:
        console.print()  # Blank line after table
        for result in all_fixable:
            fix = get_fix(result.fix_key)
            if fix:
                # markup=False so e.g. `'bristlenose[voice]'` isn't parsed as
                # a Rich style tag and silently stripped from the output.
                console.print(fix, markup=False)
                console.print()  # Blank line between fixes


def _maybe_offer_mlx_install(report: object) -> bool:
    """Offer to install MLX if the report contains the mlx_not_installed warning.

    Only prompts in interactive terminals (skips CI, piped output).
    Returns ``True`` if the warning was handled (accepted or declined
    interactively) so the caller can suppress the duplicate fix text.
    """
    from bristlenose.doctor import CheckStatus, DoctorReport

    assert isinstance(report, DoctorReport)

    mlx_warn = next(
        (
            r
            for r in report.results
            if r.fix_key == "mlx_not_installed" and r.status == CheckStatus.WARN
        ),
        None,
    )
    if mlx_warn is None:
        return False

    if not sys.stdout.isatty():
        return False

    console.print()
    console.print(
        "Apple Silicon detected but MLX not installed.\n"
        "[dim]MLX enables GPU-accelerated transcription (faster)."
        " CPU works fine without it.[/dim]"
    )
    console.print()

    try:
        answer = input("Install MLX for GPU-accelerated transcription? [Y/n] ")
    except (EOFError, KeyboardInterrupt):
        console.print()
        return True

    if answer.strip().lower() in ("n", "no"):
        from bristlenose.doctor_fixes import get_fix

        fix = get_fix("mlx_not_installed")
        if fix:
            console.print()
            console.print(fix)
        return True

    from bristlenose.doctor_fixes import get_mlx_install_command, install_mlx, verify_mlx_installed

    _cmd, display = get_mlx_install_command()
    console.print()
    console.print(f"[dim]Running: {display}[/dim]")
    console.print()

    if install_mlx() and verify_mlx_installed():
        console.print()
        _say(MessageKind.SUCCESS, "MLX installed. GPU transcription is now available.", indent="  ")
    else:
        console.print()
        _say(MessageKind.ERROR, "Installation failed. Try manually:", indent="  ")
        console.print(f"  {display}")

    return True


def _maybe_auto_doctor(settings: object, command: str) -> bool:
    """Run auto-doctor on first invocation or after version change.

    If any check fails, print the table and exit. If all pass, write the
    sentinel and continue.

    Returns True if auto-doctor ran (so the caller can skip the preflight,
    which would duplicate the same checks).
    """
    from bristlenose.config import BristlenoseSettings
    from bristlenose.doctor import run_preflight

    assert isinstance(settings, BristlenoseSettings)

    if not _should_auto_doctor():
        return False

    console.print("[dim]Checking your setup[/dim]")

    # The same switch the every-run preflight honours: with transcription off,
    # FFmpeg and Whisper are not needed. Without it the first run after an install
    # stopped on a missing FFmpeg and, the sentinel being written only on a pass,
    # so did every run after it (N152).
    report = run_preflight(
        settings, command, skip_transcription=bool(getattr(settings, "skip_transcription", False))
    )
    _format_doctor_table(report)
    mlx_handled = _maybe_offer_mlx_install(report)

    if report.has_failures:
        skip = {"mlx_not_installed"} if mlx_handled else None
        _print_doctor_fixes(report, skip_keys=skip)
        console.print()
        raise typer.Exit(1)

    # Passed — write sentinel
    _write_doctor_sentinel()
    return True


def _run_preflight(settings: object, command: str, *, skip_transcription: bool = False) -> None:
    """Run pre-flight checks on every pipeline invocation.

    Always prints the full doctor table so the user sees their setup context.
    Exits on failure with fix instructions.
    """
    from bristlenose.config import BristlenoseSettings
    from bristlenose.doctor import run_preflight

    assert isinstance(settings, BristlenoseSettings)

    console.print("[dim]Checking your setup[/dim]")

    report = run_preflight(settings, command, skip_transcription=skip_transcription)
    _format_doctor_table(report)
    mlx_handled = _maybe_offer_mlx_install(report)

    if report.has_failures:
        skip = {"mlx_not_installed"} if mlx_handled else None
        _print_doctor_fixes(report, skip_keys=skip)
        console.print()
        raise typer.Exit(1)


# ---------------------------------------------------------------------------
# Interactive first-run provider selection
# ---------------------------------------------------------------------------


# User-typed CLI spelling for each canonical provider id (the reverse of the
# alias map): what to show in "bristlenose use <x>" / "bristlenose configure <x>"
# suggestions.
_CANONICAL_TO_CLI = {
    "anthropic": "claude",
    "openai": "chatgpt",
    "google": "gemini",
    "azure": "azure",
    "local": "local",
    "anyllm": "any-llm",
}


def _is_tty() -> bool:
    """True when both stdin and stdout are terminals (safe to print guidance)."""
    return sys.stdin.isatty() and sys.stdout.isatty()


def _print_provider_guidance() -> None:
    """Show how to set up an LLM provider — teach ``configure``, no numbered menu.

    First-run guidance: where to get a key for each cloud provider, and the one
    command that validates and persists it. The store name is resolved live
    (``get_credential_store_label``) so it's correct per platform — Keychain /
    Secret Service / config file — never hardcoded to "Keychain".
    """
    from bristlenose.credentials import get_credential_store_label

    store = get_credential_store_label()

    console.print()
    console.print("[bold]No LLM provider configured.[/bold]")
    console.print()
    console.print(
        "Set one up once — [bold cyan]bristlenose configure <provider>[/bold cyan] validates your",
        highlight=False,
    )
    # "securely" only where it is earned: the config-file fallback (Windows,
    # a Linux box with no Secret Service) is a plain owner-only .env.
    how = "stores it" if store == "config file" else "stores it securely"
    console.print(
        f"key and {how} ({store}):",
        highlight=False,
    )
    console.print()
    for name, url in (
        ("Claude", "https://platform.claude.com/settings/keys"),
        ("ChatGPT", "https://platform.openai.com/api-keys"),
        ("Gemini", "https://aistudio.google.com/apikey"),
        ("Azure", "https://portal.azure.com"),
    ):
        console.print(f"  {name.ljust(9)}[link={url}]{url}[/link]")
    # configure azure stores the key without checking it (no endpoint or
    # deployment is asked for yet), so the line above is not true for it.
    console.print(
        "[dim]Azure is the exception: configure azure stores the key without checking it, and "
        "also needs an endpoint and a deployment name.[/dim]",
        highlight=False,
    )
    console.print()
    console.print(
        "For local models via Ollama:  [bold cyan]bristlenose configure local[/bold cyan]",
        highlight=False,
    )
    console.print(
        "For Mistral, OpenRouter and others:  "
        "[bold cyan]bristlenose configure any-llm[/bold cyan]",
        highlight=False,
    )
    console.print()


def _setup_local_provider() -> str | None:
    """Set up local provider, installing Ollama and pulling model if needed.

    Returns 'local' if ready, or None if setup failed.
    """
    import webbrowser

    from rich.prompt import Confirm

    from bristlenose.ollama import (
        DEFAULT_MODEL,
        WINGET_INSTALL_CMD,
        check_ollama,
        get_install_method,
        install_ollama,
        is_ollama_installed,
        pull_model,
        start_ollama_serve,
    )

    status = check_ollama()

    if not status.is_running:
        console.print()
        _say(MessageKind.INFO, "Ollama is not running.")

        if is_ollama_installed():
            console.print()
            console.print("Starting Ollama...")
            if start_ollama_serve():
                _say(MessageKind.SUCCESS, "Ollama started.")
                status = check_ollama()  # Re-check status
            else:
                console.print()
                console.print("Could not start automatically. Run manually:")
                console.print()
                console.print("  [bold]ollama serve[/bold]")
                console.print()
                console.print("Then try again.")
                return None
        else:
            # Ollama not installed — offer to install it
            method = get_install_method()
            if method is not None:
                console.print()
                console.print("Ollama is not installed.")
                console.print("[dim](Free, open-source, no account needed)[/dim]")
                console.print()

                # Show what we'll run
                if method == "brew":
                    install_cmd = "brew install ollama"
                elif method == "snap":
                    install_cmd = "sudo snap install ollama"
                elif method == "winget":
                    install_cmd = " ".join(WINGET_INSTALL_CMD)
                else:
                    install_cmd = "curl -fsSL https://ollama.com/install.sh | sh"

                if Confirm.ask("Install Ollama now?", default=True):
                    console.print()
                    console.print(f"[dim]Running: {install_cmd}[/dim]")
                    console.print()
                    if install_ollama(method):
                        console.print()
                        _say(MessageKind.SUCCESS, "Ollama installed.")
                        console.print("Starting Ollama...")
                        if start_ollama_serve():
                            _say(MessageKind.SUCCESS, "Ollama started.")
                            status = check_ollama()
                        else:
                            console.print()
                            console.print("Installed but could not start. Run manually:")
                            console.print()
                            console.print("  [bold]ollama serve[/bold]")
                            console.print()
                            console.print("Then try again.")
                            return None
                    else:
                        # Installation failed — fall back to download page
                        console.print()
                        _say(MessageKind.ERROR, "Installation failed.")
                        console.print("Install manually from: [link]https://ollama.com/download[/link]")
                        if Confirm.ask("Open the download page?", default=True):
                            webbrowser.open("https://ollama.com/download")
                        return None
                else:
                    return None
            else:
                # No install method available (Windows without winget, or missing tools)
                console.print()
                console.print("Install Ollama from: [link]https://ollama.com/download[/link]")
                console.print("[dim](Single download, no account needed)[/dim]")
                console.print()
                console.print("After installing, run:")
                console.print()
                console.print(f"  [bold]ollama pull {DEFAULT_MODEL}[/bold]")
                console.print()
                console.print("Then try again.")
                console.print()
                if Confirm.ask("Open the download page?", default=True):
                    webbrowser.open("https://ollama.com/download")
                return None

    if not status.has_suitable_model:
        console.print()
        _say(MessageKind.WARNING, "Ollama is running but no suitable model found.")
        console.print()

        import platform

        # Apple silicon gets Ollama's MLX build of Gemma 4 E4B; others the GGUF.
        apple = sys.platform == "darwin" and platform.machine() == "arm64"
        size = "9.5 GB" if apple else "6.6 GB"
        if Confirm.ask(f"Download {DEFAULT_MODEL} ({size})?", default=True):
            console.print()
            if pull_model(DEFAULT_MODEL):
                console.print()
                _say(MessageKind.SUCCESS, f"Downloaded {DEFAULT_MODEL}")
                _use_local_model(DEFAULT_MODEL, [DEFAULT_MODEL])
                return "local"
            console.print()
            _say(MessageKind.ERROR, "Download failed.")
            console.print(f"Try manually: [bold]ollama pull {DEFAULT_MODEL}[/bold]")
            return None
        return None

    # Ready to go
    assert status.recommended_model is not None  # has_suitable_model
    model = _use_local_model(status.recommended_model, status.available_models)
    console.print()
    _say(MessageKind.SUCCESS, f"Using local AI ({model})")
    console.print("[dim]This is slower than cloud APIs but completely free and private.[/dim]")
    console.print("[dim]For production quality: bristlenose configure claude (or chatgpt, gemini)[/dim]")
    console.print()

    return "local"


def _use_local_model(found: str, available: list[str]) -> str:
    """The model the next run will ask Ollama for, saved if it has to change.

    An interim model picker: fix, don't grow (docs/design-pluggable-llm-routing.md §Interim model pickers).

    The configured model (``BRISTLENOSE_LOCAL_MODEL``, default
    ``gemma4:e4b``) is kept when Ollama has it. Otherwise ``found`` is saved
    to the user-level config, beside the current provider — before this,
    setup said "Using local AI (<found>)" and saved nothing, so the next run
    asked for the default and was refused because it was not installed.
    """
    from bristlenose.config import hosted_by_desktop, load_settings
    from bristlenose.credentials import write_user_config_var
    from bristlenose.ollama import ollama_has_model

    configured = load_settings().local_model
    if ollama_has_model(configured, available) or hosted_by_desktop():  # GUI owns it there
        return configured

    write_user_config_var("BRISTLENOSE_LOCAL_MODEL", found)
    env_override = os.environ.get("BRISTLENOSE_LOCAL_MODEL")
    if env_override and env_override != found:
        _say(
            MessageKind.WARNING,
            f"BRISTLENOSE_LOCAL_MODEL={env_override} is set in your environment "
            "and overrides this choice — unset it to make this stick.",
        )
    return found


def _maybe_guide_provider_setup(settings: object) -> None:
    """Stop before the run when the provider can't be resolved. Never prompts.

    ``run``/``analyze`` are non-interactive by contract — the only interactive
    step anywhere is the key paste inside ``configure``. Reads the resolution
    recorded by ``load_settings()`` (see ``ProviderResolution``):

    - ``none``      — no choice, no keys: setup guidance (TTY, exit 0) or a
      terse actionable error (non-TTY, exit 2).
    - ``ambiguous`` — 2+ providers have keys and none is chosen: name them and
      the two ways to choose; exit 2. Never resolved by a vendor default.
    - ``explicit``  — the chosen provider must have its key; if missing, name
      the exact gap (not "no provider configured") and exit 2.
    - ``derived`` / ``hosted`` — nothing to do.
    """
    from bristlenose.config import (
        _CLOUD_KEY_FIELDS,
        BristlenoseSettings,
        get_provider_resolution,
    )
    from bristlenose.providers import PROVIDERS, get_provider_aliases

    assert isinstance(settings, BristlenoseSettings)

    res = get_provider_resolution()
    if res is None or res.status in ("hosted", "derived"):
        return

    if res.status == "none":
        if _is_tty():
            _print_provider_guidance()
            raise typer.Exit(0)
        _say(MessageKind.ERROR, "No AI provider configured.")
        console.print(
            "Run bristlenose configure <claude|chatgpt|gemini|azure|local|any-llm>, "
            "or set BRISTLENOSE_LLM_PROVIDER and its key.",
        )
        raise typer.Exit(2)

    if res.status == "ambiguous":
        names = ", ".join(
            PROVIDERS[p].display_name for p in res.configured if p in PROVIDERS
        )
        cli_names = "|".join(
            _CANONICAL_TO_CLI.get(p, p) for p in res.configured
        )
        first = _CANONICAL_TO_CLI.get(res.configured[0], res.configured[0])
        _say(
            MessageKind.ERROR,
            f"{count_noun(len(res.configured), 'AI provider')} are configured "
            f"({names}) and none is selected.",
        )
        console.print(f"  Pick one to stay current:  [bold]bristlenose use {cli_names}[/bold]")
        console.print(f"  Or just for this run:      [bold]--llm {first}[/bold]")
        raise typer.Exit(2)

    # status == "explicit": the chosen provider must actually have a key.
    aliases = get_provider_aliases()
    canonical = aliases.get(res.provider, res.provider)
    if canonical == "local":
        return  # Ollama has no key; its own preflight covers readiness
    if canonical == "anyllm":
        # Model, add-on and key are any-llm's to check, offline; a run that
        # can't send a call stops here, never prompts (docs/design-any-llm.md).
        from bristlenose.llm import anyllm

        ready = anyllm.readiness(settings)
        if not ready.ready:
            _say_anyllm_problem(ready)
            raise typer.Exit(2)
        return
    if canonical not in PROVIDERS:
        _say(MessageKind.ERROR, f"Unknown AI provider: {res.provider}")
        console.print("Valid choices: claude, chatgpt, gemini, azure, local, any-llm")
        raise typer.Exit(2)
    key_field = _CLOUD_KEY_FIELDS.get(canonical)
    if key_field and not getattr(settings, key_field):
        display = PROVIDERS[canonical].display_name
        cli_name = _CANONICAL_TO_CLI.get(canonical, canonical)
        _say(
            MessageKind.ERROR,
            f"{display} is selected but no {display} key is configured.",
        )
        console.print(f"  Run:  [bold]bristlenose configure {cli_name}[/bold]")
        raise typer.Exit(2)


def _say_anyllm_problem(ready: object) -> None:
    """Print why any-llm can't run: an error line, then the fix, plain text.

    The lines come from ``anyllm.explain`` (one wording everywhere) and carry
    install commands with brackets and model strings with colons, so markup and
    the highlighter are both off: Rich reads ``[any-llm]`` as a style tag and
    ``anthropic:claude`` as an IPv6 address.
    """
    from bristlenose.llm import anyllm

    assert isinstance(ready, anyllm.Readiness)
    lines = anyllm.explain(ready)
    if not lines:
        return
    console.print(f"{cli_prefix(MessageKind.ERROR)} ", end="")
    console.print(lines[0], markup=False, highlight=False)
    for line in lines[1:]:
        console.print(f"  {line}", markup=False, highlight=False)


# ---------------------------------------------------------------------------
# Pipeline header and summary output
# ---------------------------------------------------------------------------


def _print_header(settings: BristlenoseSettings, *, show_provider: bool = True, show_hardware: bool = True) -> None:
    """Print the Bristlenose version + provider + hardware header line."""
    from bristlenose._build import build_label
    from bristlenose.providers import PROVIDERS
    from bristlenose.utils.hardware import detect_hardware

    parts: list[str] = [f"v{__version__}"]
    label = build_label()
    if label:
        parts.append(label)
    if show_provider:
        provider_name = PROVIDERS.get(
            settings.llm_provider, PROVIDERS["anthropic"]
        ).display_name
        parts.append(provider_name)
    if show_hardware:
        from bristlenose.utils.hardware import HardwareInfo, effective_accelerator

        hw = detect_hardware()
        used = effective_accelerator(hw, settings)
        if used is not hw.accelerator:
            # BRISTLENOSE_WHISPER_DEVICE overrides the hardware: name what runs.
            hw = HardwareInfo(accelerator=used, cuda_available=used.value == "cuda")
        parts.append(hw.label)
    console.print(f"\nBristlenose [dim]{' · '.join(parts)}[/dim]\n")
    if show_provider and settings.llm_provider == "anyllm" and settings.anyllm_model:
        from bristlenose.llm import anyllm

        split = anyllm.split_model(settings.anyllm_model)
        where = anyllm.destination(split[0]) if split else ""
        console.print(
            f"Analysis: {settings.anyllm_model} via any-llm → {where}",
            style="dim", markup=False, highlight=False,
        )
        if split and anyllm.insecure_base(split[0]):
            _say(
                MessageKind.WARNING,
                "Plain HTTP to another machine: your key and transcripts cross the "
                "network unencrypted.",
            )


def _named_participant_summary(
    people: object, n_participants: int, *, skip_sessions: frozenset[str] = frozenset()
) -> str:
    """Build a short summary of named participants for the stats line.

    Returns the short names joined by comma (e.g. "Martin, Sarah, Fred, Fritz")
    when all participants are named, or "3 of 5 named" when partial, or ""
    when no names exist.  Only considers participant codes (p1, p2, ...)
    — moderators and observers are excluded. Entries of *skip_sessions* (sessions
    that failed and produced no transcript) are left out, so a failed file is
    not "unnamed".
    """
    if people is None:
        return ""
    participants = getattr(people, "participants", None)
    if not participants:
        return ""

    named: list[str] = []
    total = 0
    for pid, entry in participants.items():
        if not pid.startswith("p"):
            continue
        if getattr(getattr(entry, "computed", None), "session_id", "") in skip_sessions:
            continue
        total += 1
        ed = getattr(entry, "editable", None)
        if ed:
            short = getattr(ed, "short_name", "") or getattr(ed, "full_name", "")
            if short:
                named.append(short)

    if not named:
        return ""
    if len(named) == total and total <= 8:
        return ", ".join(named)
    return f"{len(named)} of {total} named"


def _partial_sessions(summary: object) -> str:
    """"8 of 10 sessions analysed" when a run analysed fewer than it tried.

    Empty when nothing failed, when every session was analysed, when there is
    nothing to count, and when every failure is a recording waiting for
    Whisper: that is not a warning. The same test, over every bucket, as the
    Mac row's (`ProjectSubtitle.resolve`), so one run reads alike on both
    (decision #134).
    """
    from bristlenose.events import PipelineSummary, sessions_analysed

    if not isinstance(summary, PipelineSummary):
        return ""
    failures = [f for bucket in (summary.ingest, summary.transcripts, summary.topics,
                                 summary.quotes, summary.themes)
                if bucket is not None for f in bucket.failed]
    if not failures or all(f.cause.category == CauseCategoryEnum.DEFERRED for f in failures):
        return ""
    counted = sessions_analysed(summary)
    if counted is None or counted[0] >= counted[1]:
        return ""
    done, total = counted
    return f"{done} of {count_noun(total, 'session')} analysed"


def _ran_but_found_nothing(result: object) -> bool:
    """The model was called and no quote came out: the summary's "Finished with errors"
    case, and what ``analyze`` exits 1 for (N151, owner ruling 1 Nov 2026). One predicate, so
    the line printed and the code returned cannot disagree."""
    return getattr(result, "llm_calls", 0) > 0 and getattr(result, "total_quotes", 0) == 0


def _print_quote_retry(summary: object, folder: Path | None) -> None:
    """``Run bristlenose run interviews/ again to retry s9.`` (owner, 5 Dec 2026).

    Only for ``run``, whose next pass retries the failed sessions alone; the
    folder is named as the failure banner names it.
    """
    from bristlenose.events import PipelineSummary
    from bristlenose.pipeline import _session_list

    if folder is None or not isinstance(summary, PipelineSummary) or summary.quotes is None:
        return
    lost = [f.session_id for f in summary.quotes.failed if f.session_id]
    if not lost:
        return
    retry_cmd = _typed("bristlenose run", f"{folder.name or folder}/")
    console.print(f"  Run [bold]{retry_cmd}[/bold] again to retry {_session_list(lost)}.")


def _print_pipeline_summary(
    result: object,
    *,
    serve_url: str | None = None,
    quiet_errors: bool = False,
    sessions_line: bool = True,
    retry_folder: Path | None = None,
) -> None:
    """Print a clean summary after any pipeline command.

    *retry_folder* is the folder ``run`` was given: when a session's quote
    extraction failed, the summary says how to retry it, since ``run`` again
    does that session and only that one (its manifest records it FAILED).

    A run that analysed fewer sessions than it set out to ends "Done with
    warnings — 8 of 10 sessions analysed" when nothing more specific was said
    (decision #134). *sessions_line* is False for ``transcribe``, which
    analyses nothing.

    Adapts to the fields available on the result (LLM usage, timing, etc.).
    When *serve_url* is given, prints the serve URL instead of a file:// link.

    When *quiet_errors* is True, suppresses the "Finished with errors" speech
    act so the caller can render its own researcher-facing banner (used by
    the legacy 0-quotes path post-A3 which says "no usable content found"
    rather than blaming API credits).
    """
    from bristlenose.llm.pricing import PRICING_URLS, estimate_cost
    from bristlenose.pipeline import _format_duration

    # Stats line — build dynamically from what's available
    parts: list[str] = []
    participants = getattr(result, "participants", [])
    # A session that failed before it had a transcript is not a participant in
    # the report: counting it printed "5 participants (3 of 5 named)" for a run
    # that analysed three. Ids stay as issued; only the count changes.
    run_summary = getattr(result, "summary", None)
    transcripts_bucket = getattr(run_summary, "transcripts", None)
    # Failures are per file: a session whose .vtt failed but whose recording or
    # other transcript was read still has a transcript, and stays counted.
    transcribed = {t.session_id for t in getattr(result, "raw_transcripts", [])}
    failed_sessions = frozenset(
        f.session_id for f in (transcripts_bucket.failed if transcripts_bucket else [])
        if f.session_id and f.session_id not in transcribed
    )
    participants = [
        p for p in participants if getattr(p, "session_id", None) not in failed_sessions
    ]
    if participants:
        people = getattr(result, "people", None)
        named = _named_participant_summary(
            people, len(participants), skip_sessions=failed_sessions
        )
        if named:
            parts.append(f"{count_noun(len(participants), 'participant')} ({named})")
        else:
            parts.append(count_noun(len(participants), "participant"))
    screen_clusters = getattr(result, "screen_clusters", [])
    if screen_clusters:
        parts.append(count_noun(len(screen_clusters), "screen"))
    theme_groups = getattr(result, "theme_groups", [])
    if theme_groups:
        parts.append(count_noun(len(theme_groups), "theme"))
    total_quotes = getattr(result, "total_quotes", 0)
    if total_quotes:
        parts.append(count_noun(total_quotes, "quote"))
    if parts:
        console.print(f"\n  [dim]{' · '.join(parts)}[/dim]")

    # LLM usage line
    llm_calls = getattr(result, "llm_calls", 0)
    if llm_calls > 0:
        llm_in = getattr(result, "llm_input_tokens", 0)
        llm_out = getattr(result, "llm_output_tokens", 0)
        model = getattr(result, "llm_model", "")
        provider = getattr(result, "llm_provider", "")
        cost = estimate_cost(model, llm_in, llm_out)
        cost_str = f" · ~${cost:.2f} estimated" if cost is not None else ""
        console.print(
            f"  [dim]LLM: {llm_in:,} in · {llm_out:,} out{cost_str} ({model})[/dim]"
        )
        # A call cut off at the deadline logged no tokens, so the line above leaves
        # it out, though the provider may bill the input and any partial output.
        cancelled = getattr(result, "llm_cancelled_calls", 0) or 0
        if cancelled > 0:
            pronoun = "it" if cancelled == 1 else "them"
            console.print(
                f"  [dim]Not counted: {count_noun(cancelled, 'call')} stopped after "
                f"running too long. Your provider may still bill {pronoun}.[/dim]"
            )
        url = PRICING_URLS.get(provider, "")
        if url:
            console.print(f"  [dim]Pricing → [link={url}]{url}[/link][/dim]")

    # Done / error line
    elapsed = getattr(result, "elapsed_seconds", 0.0)
    # The pipeline's own warning ("no quotes from s2, s3") is the more specific
    # one and wins; this fills the gap a run that lost only recordings left.
    p_warning = getattr(result, "pipeline_warning", "") or (
        _partial_sessions(getattr(result, "summary", None)) if sessions_line else ""
    )
    has_errors = _ran_but_found_nothing(result)

    if has_errors and not quiet_errors:
        time_str = f" in {_format_duration(elapsed)}" if elapsed else ""
        p_error = getattr(result, "pipeline_error", "")
        p_error_link = getattr(result, "pipeline_error_link", "")
        if p_error:
            console.print()
            _say(MessageKind.ERROR, f"Finished with errors{time_str} — {p_error}", indent="  ")
            if p_error_link:
                console.print(
                    f"  [dim]Billing → [link={p_error_link}]{p_error_link}[/link][/dim]"
                )
        else:
            console.print()
            _say(
                MessageKind.ERROR,
                f"Finished with errors{time_str} — 0 quotes extracted (check API credits or logs)",
                indent="  ",
            )
        console.print("  [dim]Run [bold]bristlenose doctor[/bold] to diagnose[/dim]")
    elif has_errors and quiet_errors:
        # Caller will print the researcher-facing banner. We still show the
        # elapsed-time line so the user has timing context.
        if elapsed:
            console.print()
            _say(MessageKind.WARNING, f"Finished in {_format_duration(elapsed)}", indent="  ")
    elif p_warning:
        time_str = f" in {_format_duration(elapsed)}" if elapsed else ""
        console.print()
        _say(MessageKind.WARNING, f"Done with warnings{time_str} — {p_warning}", indent="  ")
        _print_quote_retry(getattr(result, "summary", None), retry_folder)
    elif elapsed:
        console.print()
        _say(MessageKind.SUCCESS, f"Done in {_format_duration(elapsed)}", indent="  ")
    else:
        console.print()
        _say(MessageKind.SUCCESS, "Done.", indent="  ")

    # Report line — only print when serving. The static HTML still exists on
    # disk as a sealed byproduct of stage 12, but it's not the product and we
    # don't surface its path. Failure paths print no Report: line at all.
    if serve_url:
        console.print(f"\n  Report:  [bold cyan]{serve_url}[/bold cyan]", soft_wrap=True)
        from urllib.parse import urlparse

        _print_mcp_connect(urlparse(serve_url).port or DEFAULT_SERVE_PORT)


def _print_pipeline_failure(
    cause: object, input_dir: Path, settings: BristlenoseSettings, command: str = "run",
) -> None:
    """Print a researcher-facing failure banner from a structured Cause.

    Maps cause.category to actionable copy; falls back to cause.message for
    categories without a custom mapping. Never prints engineer text like
    'category=QUOTA' or stack traces. Naming the user's actual folder in
    retry hints (`bristlenose run interviews/`) matches their mental model.

    Intentional minimalism — only the banner, no stats line, no elapsed
    time, no LLM cost. When the pipeline abandons (QUOTA, AUTH, NETWORK,
    etc.), the researcher's question is "what do I do?", not "how many
    sessions made it through?". Partial-run details remain available in
    `pipeline-events.jsonl` for diagnostic follow-up; the CLI banner is
    deliberately scoped to recovery action. If a future cohort tester
    asks for partial-run context in mid-run DISK / MISSING_BINARY cases,
    surface it via a `--verbose` flag on `run`, not by default.
    """
    from rich.markup import escape

    from bristlenose.events import CauseCategoryEnum
    from bristlenose.llm.billing_hints import billing_for
    from bristlenose.providers import PROVIDERS

    folder = input_dir.name or str(input_dir)
    retry_cmd = _typed(f"bristlenose {command}", f"{folder}/")
    category = getattr(cause, "category", None)
    message = getattr(cause, "message", "") or ""
    provider_key = getattr(cause, "provider", None) or getattr(settings, "llm_provider", None)
    provider_display = (
        PROVIDERS[provider_key].display_name
        if provider_key and provider_key in PROVIDERS
        else "the API"
    )
    configure_hint = "bristlenose configure"
    if provider_key == "anyllm":
        # The account is the inner provider's (Mistral, OpenRouter), never the
        # library's: "Your any-llm account ran out of credit" names nothing the
        # researcher signed up for.
        from bristlenose.llm import anyllm

        provider_display = anyllm.account_name(settings) or "the API"
        configure_hint = "bristlenose configure any-llm"

    model_host = getattr(cause, "model_host", None) if provider_key == "anyllm" else None

    console.print()
    if model_host is not None:
        # The gateway (OpenRouter) took the key and passed the request on; the
        # model's host turned it away. "Rate-limited by OpenRouter" sent the
        # researcher the wrong way: the 23 Oct 2026 walk saw Mistral's shared
        # pool stay full for over half an hour.
        host = escape(model_host) if model_host else "The model's host"
        if category == CauseCategoryEnum.QUOTA:
            _say(MessageKind.ERROR, f"{host}, reached through {provider_display}, is busy.")
        elif category == CauseCategoryEnum.MODEL_UNAVAILABLE:
            _say(
                MessageKind.ERROR,
                f"{host}, reached through {provider_display}, doesn't offer the model.",
            )
        else:
            _say(
                MessageKind.ERROR,
                f"{host}, reached through {provider_display}, couldn't serve the model.",
            )
        if category == CauseCategoryEnum.MODEL_UNAVAILABLE:
            # The host no longer serves it: waiting won't help (R102).
            console.print(
                "  Pick another model:  [bold]bristlenose use provider:model[/bold],",
                highlight=False,
            )
            console.print(f"  then run  [bold]{retry_cmd}[/bold]  again.")
        else:
            console.print(
                f"  Run  [bold]{retry_cmd}[/bold]  again later, or pick another model:  "
                "[bold]bristlenose use provider:model[/bold]",
                highlight=False,
            )
    elif category == CauseCategoryEnum.OUT_OF_CREDIT and getattr(cause, "key_spend_limit", None):
        # The key's own spend limit (ChatGPT's per-key "Monthly spend limit"), not
        # the account: topping up changes nothing, so the banner says so and sends
        # the researcher to the keys page instead of billing (owner, 5 Dec 2026).
        _say(MessageKind.ERROR, f"Your {provider_display} key reached its spend limit.")
        console.print(
            "  The limit is on this key, so adding credit to your account won't lift it."
        )
        billing = billing_for(provider_key) if provider_key else None
        if billing:
            console.print(f"  Raise it at {billing.keys_url}")
        console.print(f"  then run  [bold]{retry_cmd}[/bold]  again.")
    elif category == CauseCategoryEnum.OUT_OF_CREDIT:
        _say(MessageKind.ERROR, f"Your {provider_display} account ran out of credit.")
        billing = billing_for(provider_key) if provider_key else None
        if billing:
            console.print(f"  Top up at {billing.billing_url}")
        console.print(f"  then run  [bold]{retry_cmd}[/bold]  again.")
    elif category == CauseCategoryEnum.QUOTA:
        # QUOTA is now the transient rate-limit / throttling bucket (billing
        # exhaustion routes to OUT_OF_CREDIT above). Waiting helps here.
        _say(MessageKind.ERROR, f"Rate-limited by {provider_display}.")
        console.print(f"  Wait a minute and run  [bold]{retry_cmd}[/bold]  again.")
    elif category == CauseCategoryEnum.API_REQUEST:
        _say(MessageKind.ERROR, f"{provider_display} rejected the request.")
        console.print("  This can happen with an unsupported model or malformed input.")
    elif category == CauseCategoryEnum.MODEL_UNAVAILABLE:
        # Retired, deprecated, unknown, or no such Azure deployment (R102). The
        # same model is refused on every attempt, so the remedy is another one,
        # named in the setting this provider reads it from.
        from bristlenose.config import wire_model

        model = wire_model(settings, provider_key)
        named = f" {escape(model)}" if model else ""
        if provider_key == "local":  # a model not pulled, not one Ollama withdrew
            headline = f"Ollama doesn't have the model{named}."
        else:
            headline = f"{provider_display} doesn't offer the model{named}."
        _say(MessageKind.ERROR, headline)
        console.print(f"  {_model_choice_hint(provider_key, model)}", highlight=False)
        console.print(f"  then run  [bold]{retry_cmd}[/bold]  again.")
    elif category == CauseCategoryEnum.API_SERVER:
        _say(MessageKind.ERROR, f"{provider_display} had a server error.")
        console.print("  Try again in a few minutes.")
    elif category == CauseCategoryEnum.NETWORK:
        _say(MessageKind.ERROR, f"Couldn't reach {provider_display}.")
        console.print("  Check your network connection.")
    elif category == CauseCategoryEnum.AUTH:
        suffix = _active_api_key_suffix(settings, provider_key)
        suffix_part = f" (…{suffix})" if suffix else ""
        _say(MessageKind.ERROR, f"{provider_display} rejected your API key{suffix_part}.")
        console.print(f"  Run  [bold]{configure_hint}[/bold]  to set a new key.")
    elif category == CauseCategoryEnum.DISK:
        _say(MessageKind.ERROR, "Ran out of disk space.")
        if message:
            console.print(f"  {escape(message)}")
    elif category in (
        CauseCategoryEnum.MISSING_BINARY,
        CauseCategoryEnum.MISSING_DEP,
        CauseCategoryEnum.MISSING_INPUT,
    ):
        _say(MessageKind.ERROR, escape(message) or "Required component missing.")
    elif (
        provider_key == "local"
        and category == CauseCategoryEnum.UNKNOWN
        and "LocalCallTimeoutError" in message
    ):
        # _build_cause names the class in the message; it is bristlenose's own
        # text, never the model's (option 1B, owner 30 Nov 2026).
        from bristlenose.config import wire_model

        _say(MessageKind.ERROR, "Ollama took over an hour on one request.")
        console.print(
            f"  The model was {escape(wire_model(settings, 'local'))}. Close other apps, "
            "or use a cloud provider",
            highlight=False,
        )
        console.print(
            f"  ([bold]bristlenose use <provider>[/bold]), then run  [bold]{retry_cmd}[/bold]"
            "  again.",
            highlight=False,
        )
    else:
        # Provider error text can land here; through a gateway any model host
        # writes it, and Rich would render its [link=…] markup.
        _say(MessageKind.ERROR, escape(message) or "Pipeline failed.")
        model = getattr(settings, "anyllm_model", "") if provider_key == "anyllm" else ""
        if model and category == CauseCategoryEnum.UNKNOWN:
            # Through any-llm an unexplained failure is most often the model
            # (too slow, or replies we can't read), and the remedy is another
            # one; name the one that ran, since the user may not remember.
            console.print(
                f"  The model was {escape(model)}. To try another:  "
                "[bold]bristlenose use provider:model[/bold]",
                highlight=False,
            )


def _model_choice_hint(provider: str | None, model: str) -> str:
    """How to choose another model on the CLI, for this provider (Rich markup)."""
    from rich.markup import escape

    if provider == "azure":
        return "Set BRISTLENOSE_AZURE_DEPLOYMENT to a deployment name from the Azure portal,"
    if provider == "local":
        pull = f"ollama pull {escape(model)}" if model else "ollama pull <model>"
        return (
            f"Pull it with  [bold]{pull}[/bold],  or set BRISTLENOSE_LOCAL_MODEL,"
        )
    if provider == "anyllm":
        return "Choose another:  [bold]bristlenose use provider:model[/bold],"
    return "Choose another by setting BRISTLENOSE_LLM_MODEL,"


def _active_api_key_suffix(settings: object, provider: str | None) -> str:
    """Return the last 3 chars of the active provider's API key, or empty.

    Reads the key from settings (already populated from keychain / env / .env
    by ``load_settings`` — including any ``BRISTLENOSE_*_API_KEY`` env-var
    overrides via pydantic-settings; the doctor table uses the same source).
    Returns empty string for providers without a key-bearing concept (local)
    or when the key isn't set.

    Suffix length matches ``bristlenose doctor``'s key masking
    (`doctor.py:351,385,435,470` — all `key[-3:]`). A3's banner names the
    provider in the surrounding sentence ("Claude rejected your API key
    (…wAA)") so we don't repeat the doctor table's provider-stem prefix.
    """
    if not provider:
        return ""
    if provider == "anyllm":
        from bristlenose.config import BristlenoseSettings
        from bristlenose.llm import anyllm

        if not isinstance(settings, BristlenoseSettings):
            return ""
        key = anyllm.active_key(settings)
        return key[-3:] if len(key) >= 3 else ""
    field_map = {
        "anthropic": "anthropic_api_key",
        "openai": "openai_api_key",
        "azure": "azure_api_key",
        "google": "google_api_key",
    }
    field = field_map.get(provider)
    if not field:
        return ""
    key = getattr(settings, field, "") or ""
    if len(key) < 3:
        return ""
    return key[-3:]


# ---------------------------------------------------------------------------
# Time estimation
# ---------------------------------------------------------------------------


def _build_estimator(
    settings: BristlenoseSettings,
) -> tuple[TimingEstimator | None, Callable[[PipelineEvent], None] | None]:
    """Build a TimingEstimator and an event callback for printing estimates.

    Returns (estimator, on_event) — both may be None if something goes wrong.
    """
    from bristlenose.timing import TimingEstimator, build_hardware_key

    try:
        hw_key = build_hardware_key(settings)
        config_dir = _doctor_sentinel_dir()
        estimator = TimingEstimator(hw_key, config_dir)
    except Exception:
        return None, None

    def _on_event(event: PipelineEvent) -> None:
        if event.kind == "estimate" and event.estimate is not None:
            console.print(f"\n   [dim]Estimated time: {event.estimate.range_str}[/dim]\n")
        # "remaining" events are still emitted (for future progress-bar UI)
        # but not printed to the CLI — the per-stage recalculation adds
        # visual noise without enough accuracy to be useful as text.

    return estimator, _on_event


def _has_no_deliverable(output_dir: Path) -> bool:
    """True when *output_dir* holds no analysis worth protecting — only state.

    A run that dies before producing anything still leaves a directory behind,
    and that detritus must not wall off the user's next attempt with "Output
    directory already exists". The advice attached to that refusal — *use
    --clean* — is unusable from the desktop app, which has no way to pass a
    flag, so a researcher who hits it is simply stuck.

    **The test is "is there a deliverable?", not "which files are these?"**
    This was previously an allowlist of one filename prefix (`bristlenose.log`
    and its rotations), which meant any run that got marginally further defeated
    it. A hung run on 19 Aug 2026 left a db, an events file, a shoal feed and a
    `last-run-failure.log` beside the log; every one of those is state or
    telemetry, none is an analysis, and the allowlist refused all of them —
    walling off the retry in exactly the way this function exists to prevent.

    Everything Bristlenose *produces* — the report, `sessions/`,
    `transcripts-raw/`, `assets/` — lands at the top level of the output
    directory. Everything under `.bristlenose/` is internal state. So a folder
    containing nothing but `.bristlenose/` has nothing to lose, whatever is
    inside it. The resume path (a valid manifest) is handled by the caller
    before this is reached.
    """
    from bristlenose.study_marker import BEACON_FILENAME
    from bristlenose.utils.fs import is_os_metadata

    for entry in output_dir.iterdir():
        if is_os_metadata(entry):
            continue
        if entry.name == BEACON_FILENAME and entry.is_file():
            continue  # the study's search beacon is state, not a deliverable
        if entry.name != ".bristlenose" or not entry.is_dir():
            return False
    return True


# ---------------------------------------------------------------------------
# Pipeline commands (run, transcribe, analyze, render)
# ---------------------------------------------------------------------------


def _refuse_unsuitable_input(input_dir: Path) -> None:
    """Refuse a home folder or system root by name, before anything is written.

    Raised from inside the scan it reached the researcher as a traceback, after
    the output folder, a ``--clean`` stash and the setup checks (RE#20, #110).
    """
    from bristlenose.stages.s01_ingest import (
        UnsuitableInputDirError,
        refuse_unsuitable_input_dir,
    )

    try:
        refuse_unsuitable_input_dir(input_dir)
    except UnsuitableInputDirError as exc:
        _say(MessageKind.ERROR, str(exc))
        raise typer.Exit(2) from exc


@app.command()
def run(
    input_dir: Annotated[
        Path,
        typer.Argument(
            help="Directory containing audio, video, subtitle, or docx files.",
            exists=True,
            file_okay=False,
            dir_okay=True,
        ),
    ],
    output_dir: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Output directory (default: bristlenose-output/ inside input folder)."),
    ] = None,
    project_name: Annotated[
        str | None,
        typer.Option("--project", "-p", help="Name the project, or rename it (default: the name it already has, else the input folder's name)."),
    ] = None,
    whisper_backend: Annotated[
        str | None,
        typer.Option(
            "--whisper-backend",
            "-b",
            help="Transcription backend: auto (detect hardware), mlx (Apple Silicon GPU), faster-whisper (CUDA/CPU). [default: auto]",
        ),
    ] = None,
    whisper_model: Annotated[
        str | None,
        typer.Option(
            "--whisper-model",
            "-w",
            help="Whisper model size: tiny, base, small, medium, large-v3, large-v3-turbo. [default: large-v3-turbo]",
        ),
    ] = None,
    whisper_language: Annotated[
        str | None,
        typer.Option(
            "--whisper-language",
            help="Spoken language of the recordings as a Whisper code (es, ne, yue…), or auto to detect per file. [default: auto]",
        ),
    ] = None,
    llm_provider: Annotated[
        str | None,
        typer.Option(
            "--llm", "-l", help="LLM provider: claude, chatgpt, azure, gemini, local, any-llm."
        ),
    ] = None,
    codebook: Annotated[
        str | None,
        typer.Option(
            "--codebook",
            help="Codebook framework for AutoCode (run `bristlenose codebooks` to list).",
        ),
    ] = None,
    skip_transcription: Annotated[
        bool,
        typer.Option("--skip-transcription", help="Skip audio transcription."),
    ] = False,
    redact_pii: Annotated[
        bool,
        typer.Option("--redact-pii", help="Redact personally identifying information from transcripts."),
    ] = False,
    retain_pii: Annotated[
        bool,
        typer.Option("--retain-pii", help="Retain PII in transcripts (default behaviour)."),
    ] = False,
    no_serve: Annotated[
        bool,
        typer.Option(
            "--no-serve",
            help=(
                "Don't start the local report server when the pipeline finishes: "
                "print the summary and exit. Runs without a terminal (cron, pipes, "
                "CI) never start it."
            ),
        ),
    ] = False,
    clean: Annotated[
        bool,
        typer.Option("--clean", help="Start afresh. The previous report is replaced once the fresh analysis has produced a session."),
    ] = False,
    yes: Annotated[
        bool,
        typer.Option(
            "--yes", "-y",
            help="With --clean, don't ask before discarding the previous report's stars, tags and edits.",
        ),
    ] = False,
    dev: Annotated[
        bool,
        typer.Option("--dev", help="Development mode: enable responsive playground in served report."),
    ] = False,
    verbose: Annotated[
        bool,
        typer.Option("--verbose", "-v", help="Enable verbose logging."),
    ] = False,
    no_fetch: Annotated[
        bool,
        typer.Option(
            "--no-fetch",
            help="Abort instead of downloading missing models (Whisper, spaCy). "
            "Run `bristlenose doctor --fetch` first to pre-warm the cache.",
        ),
    ] = False,
) -> None:
    """Analyse a folder of interviews and serve the report."""
    _refuse_unsuitable_input(input_dir)
    if os.environ.get("_BRISTLENOSE_HOSTED_BY_DESKTOP") == "1":
        # Leaving the app stops the run, a force-quit or crash included (R19).
        # Our stdout is a pipe to the app, so a run that outlived it failed at
        # its next print ("CLI exited with code 1") after a relaunch had read
        # "Resuming…". The watcher's SIGTERM is our own cancel: run_cancelled,
        # "Stopped", resumed from the cache. 0.5 s, not the serve's 2 s: a
        # print inside the window still fails, and a run prints at every stage.
        from bristlenose.server.lifecycle import install_parent_death_watcher

        install_parent_death_watcher(poll_interval_sec=0.5)
    # Default output location: inside the input folder
    if output_dir is None:
        output_dir = input_dir / "bristlenose-output"

    _refuse_unsafe_study(output_dir)
    _finish_cut_off_delete(input_dir, output_dir)

    # A hard crash runs no handler, so the previous run's report may still be
    # sitting in a stashed backup with nothing pointing at it. Recover it BEFORE
    # anything inspects the output directory — `output_exists` and the resume
    # branch below both read the disk, and both would read the wrong thing if a
    # restore happened after them. See utils/output_backup.py.
    from bristlenose.utils import output_backup

    _reclaim = output_backup.reclaim_stale(output_dir)
    if _reclaim is output_backup.RestoreOutcome.FAILED:
        # The only surviving copy of a previous report is stranded, and the
        # stash below would sweep it. Refuse rather than destroy it.
        _say(
            MessageKind.ERROR,
            f"A previous report is stranded at "
            f"{_text(output_backup.backup_path_for(output_dir))} and could not be "
            f"recovered. Move it somewhere safe, then re-run.",
        )
        raise typer.Exit(1)
    if _reclaim is output_backup.RestoreOutcome.CARRY_INCOMPLETE:
        _say_carry_incomplete(output_dir)
        if clean:
            # The stash below would refuse over the unspent backup, and the run
            # would quietly resume the fresh analysis instead of starting afresh.
            raise typer.Exit(1)

    # Fail early if output exists and --clean not given — but allow resume
    # when a pipeline manifest exists (Phase 1c/1d crash recovery).
    output_exists = output_dir.exists() and any(output_dir.iterdir())
    if output_exists and not clean:
        from bristlenose.manifest import has_manifest

        # The file, not its contents: a manifest that will not read still says
        # a run was here, and reads as no record, so the run recomputes rather
        # than refusing the folder (R111).
        if has_manifest(output_dir):
            # Print a one-line resume summary from the manifest (Phase 1e)
            from bristlenose.status import format_resume_summary, get_project_status

            _status = get_project_status(output_dir)
            if _status is not None:
                console.print(f"[dim]{format_resume_summary(_status)}[/dim]")
            # Otherwise the manifest is there and will not read: nothing is
            # resumed, so nothing is said here; the run sets the file aside and
            # says what that costs (decision #18 — this used to read "Resuming
            # from previous run..." while every stage ran again).
        elif _has_no_deliverable(output_dir):
            # Nothing but internal state survives from a run that produced no
            # analysis. Reuse the directory silently — demanding --clean here
            # walls off the user's second attempt, and the desktop app has no
            # way to pass --clean at all.
            output_exists = False
        else:
            from rich.markup import escape

            console.print(
                f"[red]{escape(str(output_dir))} holds a report Bristlenose can't resume.[/red]\n"
                f"To start afresh, use [bold]--clean[/bold] (it discards that report's "
                f"stars, tags and edits)."
            )
            raise typer.Exit(1)

    # Above the --clean prompt, which names the project, and the stash, which
    # moves the stored name aside.
    project_name, project_name_given = _project_name_for_run(
        project_name, output_dir, input_dir.resolve().name,
    )

    # The Mac asks before it starts a Re-analyse (its counted sheet) and runs
    # us hosted, so only a terminal run is asked here (R113, decision #135).
    if output_exists and clean and not yes:
        from bristlenose.config import hosted_by_desktop

        if not hosted_by_desktop():
            _confirm_clean_discards(output_dir, project_name)

    if redact_pii and retain_pii:
        _say(MessageKind.ERROR, "Cannot use both --redact-pii and --retain-pii.")
        raise typer.Exit(1)

    if codebook is not None:
        _validate_codebook_slug(codebook)

    settings_kwargs: dict[str, object] = {
        "input_dir": input_dir,
        "output_dir": output_dir,
        "project_name": project_name,
        "skip_transcription": skip_transcription,
        "no_fetch": no_fetch,
    }
    # Only pass these as overrides when explicitly set on the CLI — otherwise let
    # injected env vars (BRISTLENOSE_LLM_PROVIDER/MODEL, BRISTLENOSE_WHISPER_*)
    # or config-file defaults take effect. A non-None llm_provider default here
    # would override the desktop-injected BRISTLENOSE_LLM_PROVIDER: the desktop
    # injects openai, the old `--llm` default "claude" beat it (cli-override),
    # and the model env var (gpt-4o) rode along → anthropic endpoint + gpt-4o
    # → 404. See docs/private/ikea-run-debug-log.md.
    # --redact-pii / --retain-pii are two flags, both defaulting False, so
    # "neither given" is no CLI opinion and must NOT override the environment.
    # Passing `redact_pii` unconditionally made that False default beat
    # BRISTLENOSE_PII_ENABLED — and the desktop injects env — so a requested
    # redaction was silently dropped on the one command that can redact.
    # Exactly the --llm trap described just below. It also finally gives
    # --retain-pii something to do; it was validated above and never read.
    if redact_pii:
        settings_kwargs["pii_enabled"] = True
    elif retain_pii:
        settings_kwargs["pii_enabled"] = False

    if llm_provider is not None:
        settings_kwargs["llm_provider"] = llm_provider
    if whisper_backend is not None:
        settings_kwargs["whisper_backend"] = whisper_backend
    if whisper_model is not None:
        settings_kwargs["whisper_model"] = whisper_model
    if whisper_language is not None:
        settings_kwargs["whisper_language"] = whisper_language
    if codebook is not None:
        settings_kwargs["codebook"] = codebook
    # Record the forward-or-not decision in the resolution ledger BEFORE resolving,
    # attributed to this CLI layer. load_settings only sees the result (llm_provider
    # present in overrides or not); this names the actor that chose. See the 8 Jun
    # 404: a non-None --llm default silently beat the desktop-injected env var.
    from bristlenose.config import (
        describe_cli_provider_decision,
        hosted_by_desktop,
        note_resolution_input,
    )

    note_resolution_input(
        describe_cli_provider_decision(
            llm_provider, hosted=hosted_by_desktop(), command="run"
        )
    )
    settings = load_settings(**settings_kwargs)

    # First-run: no provider configured → print setup guidance and exit.
    # Runs BEFORE setup_logging so the gated exit creates nothing on disk —
    # setup_logging mkdirs <output>/.bristlenose, and that leftover made the
    # post-configure second run fail with "Output directory already exists".
    _maybe_guide_provider_setup(settings)

    # Configure logging BEFORE preflight so the provider/model resolution ledger
    # and the api-key preflight call (where a provider/model-mismatch 404 fires)
    # land in <output>/.bristlenose/bristlenose.log. Without this, both run
    # before pipeline._configure_logging attaches the file handler and are lost.
    from bristlenose.config import log_resolution_trace
    from bristlenose.logging import setup_logging

    setup_logging(output_dir=output_dir, verbose=verbose)
    log_resolution_trace()

    # Header is the first visible output
    _print_header(settings)

    if not _maybe_auto_doctor(settings, "run"):
        _run_preflight(settings, "run", skip_transcription=skip_transcription)

    # API-key validation against billing. Runs after _maybe_guide_provider_setup
    # so a freshly-pasted key gets validated immediately. Aborts cleanly with
    # provider-specific recovery copy on invalid-key / billing-empty / etc.
    from bristlenose.preflight.api_key import (
        ApiKeyPreflightAbortedError,
        preflight_api_key,
    )

    try:
        preflight_api_key(settings=settings, console=console)
    except ApiKeyPreflightAbortedError as exc:
        _say(MessageKind.ERROR, str(exc))
        raise typer.Exit(2) from exc

    # Clean after checks so user sees setup context first.
    #
    # "Clean" MOVES the previous report aside; it does not destroy it. The old
    # `shutil.rmtree` here ran before the pipeline had demonstrated it could do
    # anything, so a crash seconds later left the project with neither its old
    # report nor a new one — which is exactly what happened twice on 30 Aug 2026
    # (docs/sidecar-transcription-crash.md). The backup is discarded once the run
    # succeeds, and restored if it doesn't. See utils/output_backup.py.
    output_stash: Path | None = None
    run_produced_a_report = False
    if output_exists and clean:
        # From the stash on, a Stop or a Quit must reach the `finally` below,
        # which puts the report back. Unhandled, the app's SIGTERM ended the
        # process there with the report set aside, and the next start refused
        # the study (9 Nov 2026). `run_lifecycle` installs the same handlers
        # later; installing is idempotent.
        from bristlenose.run_lifecycle import _install_signal_handlers

        _install_signal_handlers()
    # The try opens before the stash, not after the pipeline is built: an
    # interrupt between the two once left the report set aside with no run
    # to name its owner (9 Nov 2026).
    try:
        if output_exists and clean:
            # The log file is open inside output_dir, and Windows will not rename a
            # folder with an open file in it — the stash failed there every time.
            from bristlenose.logging import release_log_file

            release_log_file()
            # A Re-analyse resets the analysis, not the study: the id the output
            # folder carries crosses into the new output (design-project-identity.md §8).
            from bristlenose import study_marker
            from bristlenose.session_registry import starts_by_content, write_carried_starts

            study_id = study_marker.read(output_dir)
            study_copied_from = study_marker.copied_from(output_dir)
            carried_starts = starts_by_content(output_dir)
            output_stash = output_backup.stash(
                output_dir, previous_backup_is_spent=_reclaim.report_is_back
            )
            setup_logging(output_dir=output_dir, verbose=verbose)
            if output_stash is not None:
                # Must not raise: a failure here would end the run before it
                # starts, for a carry whose loss costs only a re-minted id or a
                # worse start.
                try:
                    if study_id is not None:
                        study_marker.write(
                            output_dir, study_id, minted_by="run", copied_from=study_copied_from
                        )
                    write_carried_starts(output_dir, carried_starts)
                except OSError as exc:
                    import logging

                    logging.getLogger("bristlenose").warning(
                        "could not carry the study id or start times into the new output: %s", exc
                    )
            if output_stash is not None:
                console.print(f"\n[dim]Cleaned {_text(output_dir)}[/dim]")
            else:
                # `stash` returns None when the move failed (cross-device,
                # permissions) and deliberately does NOT fall back to deleting. The
                # run then writes over the previous output, so saying "Cleaned"
                # would be the opposite of what happened.
                console.print(
                    f"\n[dim]Could not set {_text(output_dir)} aside — "
                    f"this run will write over it[/dim]"
                )
        if output_stash is not None:
            from bristlenose.run_lifecycle import set_backstop_settle

            _set_aside = output_stash
            # A hosted Stop whose unwind sticks is ended by a backstop that would
            # otherwise exit with the report still set aside (#29).
            set_backstop_settle(lambda: output_backup.settle(_set_aside, output_dir))

        from bristlenose.pipeline import Pipeline

        estimator, on_event = _build_estimator(settings)
        pipeline = Pipeline(
            settings, verbose=verbose, on_event=on_event,
            estimator=estimator, project_name_given=project_name_given,
        )
        # The stash is settled in `finally`, not in the handlers: the failure paths
        # below each raise `typer.Exit`, and every one of them — plus KeyboardInterrupt,
        # which is the single most likely way a run ends early — has to reach the same
        # decision. One place to get right rather than four.
        with run_lifecycle(output_dir, KindEnum.RUN, _startup_checked=True) as _run_handle:
            pipeline.set_progress_sink(_run_handle.progress)
            # `--clean` reads every file even when the stash above failed and
            # the run writes over the previous output: the freeze on an
            # analysed session's files (#129) is never applied to it.
            result = asyncio.run(pipeline.run(input_dir, output_dir, fresh_start=clean))
            _run_handle.set_cost(compute_run_cost(
                result.llm_model,
                result.llm_input_tokens,
                result.llm_output_tokens,
            ))
            _run_handle.set_summary(result.summary)
        # ASSERT THE THING, NOT A PROXY. "No exception" is not "a report
        # exists": fifteen lines below is the documented path where the
        # pipeline runs cleanly and produces zero quotes (silent audio, an
        # unsupported codec, a transcription backend that produced nothing).
        # Keyed on the absence of an exception, that path discarded the
        # previous report and then told the researcher nothing was found —
        # the original incident, living inside its own fix.
        run_produced_a_report = getattr(result, "total_quotes", 0) > 0
    except ConcurrentRunError as exc:
        # NOT a restore case, and the only one: another process owns this output
        # directory and is writing to it right now. Putting our stash back would
        # trample a live run. Drop the reference so `finally` leaves it alone —
        # `reclaim_stale` on the next run is the recovery path instead.
        output_stash = None
        _say(MessageKind.ERROR, str(exc))
        raise typer.Exit(1) from exc
    except PreflightAbortedError as exc:
        _say(MessageKind.ERROR, str(exc))
        raise typer.Exit(2) from exc
    except PipelineAbandonedError as exc:
        _print_pipeline_failure(exc.cause, input_dir, settings)
        raise typer.Exit(1) from exc
    finally:
        from bristlenose.run_lifecycle import holding_exit, set_backstop_settle

        # A fresh start replaces the report it set aside once it holds an
        # analysed session, even with other sessions failed: the rest is an
        # ordinary Analyse away (owner, 23 Oct 2026). One that produced nothing
        # puts it back. `settle` reads that from disk, so a run that raised or
        # was stopped after a session landed is decided the same way. Held from
        # the log release to the outcome line: a hosted backstop exiting in
        # between loses the settle or what it says.
        with holding_exit():
            set_backstop_settle(None)
            if output_stash is not None:
                # Windows will not rename a folder with an open file in it, and
                # the pipeline's log file is open inside output_dir.
                from bristlenose.logging import release_log_file

                release_log_file()
            outcome = output_backup.settle(
                output_stash, output_dir, produced=run_produced_a_report,
            )
            if output_stash is not None:
                # Re-attach before saying anything: the released handler — or,
                # where renaming an open file works, one still pointing at the
                # tree `restore` just moved away — would put every line from
                # here, including the one a post-mortem looks for, nowhere useful.
                setup_logging(output_dir=output_dir, verbose=verbose)
            if outcome is output_backup.RestoreOutcome.RESTORED:
                _say(
                    MessageKind.INFO,
                    "Your previous report is still here — this run changed nothing.",
                    indent="  ",
                )
            elif outcome is output_backup.RestoreOutcome.RESTORED_WITHOUT_HISTORY:
                # The events tail is the OLD run_completed, so the project will
                # read as having succeeded. Say so rather than let the UI lie.
                _say(
                    MessageKind.WARNING,
                    "Your previous report is back, but this run's history could "
                    "not be preserved — the project may still show as completed.",
                    indent="  ",
                )
            elif outcome is output_backup.RestoreOutcome.CARRY_INCOMPLETE:
                _say_carry_incomplete(output_dir, indent="  ")
            elif outcome is output_backup.RestoreOutcome.FAILED:
                _say(
                    MessageKind.ERROR,
                    f"Could not put your previous report back. It is safe at "
                    f"{_text(output_backup.backup_path_for(output_dir))} — the next "
                    f"run will recover it.",
                    indent="  ",
                )
        output_stash = None

    # Legacy path: pipeline ran cleanly but produced zero usable quotes
    # (silent audio, no spoken content). Not an abandon — just empty input.
    pipeline_errored = _ran_but_found_nothing(result)

    # Every recording Apple's first-run model sent on to Whisper (the wrong
    # language for the one it assumed) is waiting, not empty: the next run once
    # Whisper is on disk transcribes them (docs/design-apple-first-transcription.md §2).
    _summary = getattr(result, "summary", None)
    _deferred = [
        f for f in (_summary.transcripts.failed if _summary and _summary.transcripts else [])
        if f.cause.category == CauseCategoryEnum.DEFERRED
    ]
    _none_transcribed = bool(_summary and _summary.transcripts) and (
        _summary.transcripts.succeeded == 0  # type: ignore[union-attr]
    )
    if _deferred and _none_transcribed and getattr(result, "total_quotes", 0) == 0:
        _print_pipeline_summary(result, quiet_errors=True)
        console.print()
        _say(
            MessageKind.INFO,
            f"Waiting for Whisper: {count_noun(len(_deferred), 'recording')} will be "
            "transcribed once it has downloaded.",
            indent="  ",
        )
        return

    if pipeline_errored:
        _print_pipeline_summary(result, quiet_errors=True)
        console.print()
        _say(MessageKind.WARNING, "No usable content found in this folder.", indent="  ")
        console.print(
            "  Bristlenose looks for spoken interviews. If this folder contains them,"
        )
        console.print(
            "  the audio may be too quiet or in an unsupported format. Try:"
        )
        console.print("    [bold]bristlenose doctor[/bold]")
        console.print("  to check your install.")
        raise typer.Exit(1)

    # uvicorn is guaranteed importable here — preflight gates `serve_deps`.

    # `--no-serve` (also the desktop sidecar's flag; ServeManager runs serve
    # itself): summary prints, then exit without binding a port. A headless run
    # (no terminal on stdin/stdout: cron, pipe, CI) behaves the same, because a
    # blocking server there would never exit. BR-27.
    if no_serve or not _stdin_is_a_terminal():
        _print_pipeline_summary(result, retry_folder=input_dir)
        return

    try:
        port = _find_open_port()
    except RuntimeError:
        _print_pipeline_summary(result, retry_folder=input_dir)
        last = DEFAULT_SERVE_PORT + PORT_SCAN_ATTEMPTS - 1
        _say(MessageKind.WARNING, f"No available port ({DEFAULT_SERVE_PORT}–{last})", indent="  ")
        return

    serve_url = _report_entry_url(port)
    if port != DEFAULT_SERVE_PORT:
        console.print(f"  [dim]Port {DEFAULT_SERVE_PORT} in use, trying {port}… ok[/dim]")
    _print_pipeline_summary(result, serve_url=serve_url, retry_folder=input_dir)
    if dev:
        console.print("  [dim]Dev mode: responsive playground enabled[/dim]")
    console.print("  [dim]Press Ctrl-C to stop the server[/dim]")

    # The run is over: the report that serves now is a serve, not a run, and it holds no
    # lock. Kept, a delete in it conflicted with its own process and refused run_in_progress
    # for as long as the report served (found by review, 19 Dec 2026).
    from bristlenose.utils import study_lock

    study_lock.drop_shared(output_dir)
    try:
        _start_server(
            _serve_root_for(input_dir, output_dir),
            port=port, open_browser=False, dev=dev, verbose=verbose,
        )
    except Exception as exc:
        _say_server_not_started(exc, getattr(result, "report_path", None))


def _say_server_not_started(exc: BaseException, report_path: Path | None) -> None:
    """The fallback when the report server will not start: why, and the file instead.

    Neither the exception text nor the path is Rich markup: a folder called
    ``Acme [draft]`` made the old f-string raise MarkupError here, replacing the
    server's real error with a traceback, and a ``]`` in a path corrupted the link.
    """
    from rich.style import Style
    from rich.text import Text

    console.print()
    _say(MessageKind.WARNING, f"Could not start server: {_text(exc)}", indent="  ")
    # Show file link as fallback
    if report_path and report_path.exists():
        # as_uri() percent-encodes the path and Style(link=) takes it whole: the
        # raw path in a style string split on spaces, so a folder with a space
        # lost its link without a word.
        file_url = report_path.resolve().as_uri()
        try:
            display_path: Path | str = report_path.resolve().relative_to(Path.cwd())
        except ValueError:
            display_path = report_path.name
        console.print(Text("  Report:  ") + Text(str(display_path), style=Style(link=file_url)))


@app.command(name="transcribe")
def transcribe(
    input_dir: Annotated[
        Path,
        typer.Argument(
            help="Directory containing audio, video, subtitle, or docx files.",
            exists=True,
            file_okay=False,
            dir_okay=True,
        ),
    ],
    output_dir: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Output directory (default: bristlenose-output/ inside input folder)."),
    ] = None,
    whisper_model: Annotated[
        str | None,
        typer.Option("--whisper-model", "-w", help="Whisper model size. [default: large-v3-turbo]"),
    ] = None,
    whisper_language: Annotated[
        str | None,
        typer.Option("--whisper-language", help="Spoken language of the recordings as a Whisper code (es, ne, yue…), or auto to detect per file. [default: auto]"),
    ] = None,
    verbose: Annotated[
        bool,
        typer.Option("--verbose", "-v", help="Enable verbose logging."),
    ] = False,
    no_fetch: Annotated[
        bool,
        typer.Option(
            "--no-fetch",
            help="Abort instead of downloading missing models. "
            "Run `bristlenose doctor --fetch` first to pre-warm the cache.",
        ),
    ] = False,
) -> None:
    """Only run transcription (no LLM analysis). Produces raw transcripts."""
    _refuse_unsuitable_input(input_dir)
    # Default output location: inside the input folder
    if output_dir is None:
        output_dir = input_dir / "bristlenose-output"

    _refuse_unsafe_study(output_dir)
    _finish_cut_off_delete(input_dir, output_dir)

    settings_kwargs: dict[str, object] = {
        "output_dir": output_dir,
        "skip_transcription": False,
        "no_fetch": no_fetch,
    }
    if whisper_model is not None:
        settings_kwargs["whisper_model"] = whisper_model
    if whisper_language is not None:
        settings_kwargs["whisper_language"] = whisper_language
    settings = load_settings(**settings_kwargs)

    _print_header(settings, show_provider=False)

    if not _maybe_auto_doctor(settings, "transcribe-only"):
        _run_preflight(settings, "transcribe-only")

    from bristlenose.pipeline import Pipeline

    pipeline = Pipeline(settings, verbose=verbose)
    try:
        with run_lifecycle(output_dir, KindEnum.TRANSCRIBE_ONLY) as _run_handle:
            # A model or language asked for is a transcription asked for again:
            # the cache's fingerprint carries neither (R115).
            result = asyncio.run(pipeline.run_transcription_only(
                input_dir, output_dir,
                reuse_transcription=whisper_model is None and whisper_language is None,
            ))
            _run_handle.set_summary(result.summary)
    except ConcurrentRunError as exc:
        _say(MessageKind.ERROR, str(exc))
        raise typer.Exit(1) from exc
    except PreflightAbortedError as exc:
        _say(MessageKind.ERROR, str(exc))
        raise typer.Exit(2) from exc
    except PipelineAbandonedError as exc:
        # As `run` does: the banner, not typer's traceback (R121).
        _print_pipeline_failure(exc.cause, input_dir, settings, command="transcribe")
        raise typer.Exit(1) from exc

    _print_pipeline_summary(result, sessions_line=False)
    # Transcript-specific: point to the transcripts dir, not the report
    raw_dir = result.output_dir / "transcripts-raw"
    if raw_dir.exists():
        console.print(f"\n  Transcripts  {_text(raw_dir)}")


@app.command()
def analyze(
    transcripts_dir: Annotated[
        Path,
        typer.Argument(
            help="Directory of existing transcript .txt files to analyze.",
            exists=True,
            file_okay=False,
            dir_okay=True,
        ),
    ],
    output_dir: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Output directory (default: parent of transcripts_dir, or bristlenose-output/ if transcripts_dir is named transcripts-raw)."),
    ] = None,
    project_name: Annotated[
        str | None,
        typer.Option("--project", "-p", help="Name the project, or rename it (default: the name it already has, else the project folder's name)."),
    ] = None,
    llm_provider: Annotated[
        str | None,
        typer.Option(
            "--llm", "-l", help="LLM provider: claude, chatgpt, azure, gemini, local, any-llm."
        ),
    ] = None,
    codebook: Annotated[
        str | None,
        typer.Option(
            "--codebook",
            help="Codebook framework for AutoCode (run `bristlenose codebooks` to list).",
        ),
    ] = None,
    verbose: Annotated[
        bool,
        typer.Option("--verbose", "-v", help="Enable verbose logging."),
    ] = False,
    no_fetch: Annotated[
        bool,
        typer.Option(
            "--no-fetch",
            help="Abort instead of downloading missing models. "
            "Run `bristlenose doctor --fetch` first to pre-warm the cache.",
        ),
    ] = False,
) -> None:
    """Run LLM analysis on existing transcripts (skip ingestion and transcription)."""
    _refuse_unsuitable_input(transcripts_dir)
    if output_dir is None:
        # The default report lands in the parent (beside the transcripts, or as
        # the parent itself for a `transcripts-raw`), which makes the parent the
        # study: `analyze ~` wrote /Users/bristlenose-output (decision #160).
        _refuse_unsuitable_input(transcripts_dir.parent)
    # Default output location: if transcripts_dir is transcripts-raw/ inside a bristlenose-output,
    # use the parent; otherwise create bristlenose-output/ alongside transcripts_dir
    if output_dir is None:
        if transcripts_dir.name in ("transcripts-raw", "transcripts-cooked", "raw_transcripts", "cooked_transcripts"):
            output_dir = transcripts_dir.parent
        else:
            output_dir = transcripts_dir.parent / "bristlenose-output"

    _refuse_unsafe_study(output_dir)
    # An analysis rewrites the study's output too: it holds the study's lock as a run does.
    _finish_cut_off_delete(output_dir.parent, output_dir)

    if codebook is not None:
        _validate_codebook_slug(codebook)

    # A project's own transcripts folder is not its name: `analyze
    # <p>/bristlenose-output/transcripts-raw` used to call the project
    # "transcripts-raw", and every render removes the reports of names that
    # are not the current one — so that run deleted the project's real report.
    # Take the recorded name, then the project folder.
    inside_output = transcripts_dir.resolve().parent == output_dir.resolve()
    if inside_output and output_dir.name == "bristlenose-output":
        fallback_name = output_dir.resolve().parent.name
    else:
        fallback_name = transcripts_dir.resolve().name
    project_name, project_name_given = _project_name_for_run(
        project_name, output_dir, fallback_name,
    )

    settings_kwargs: dict[str, object] = {
        "output_dir": output_dir,
        "project_name": project_name,
        "no_fetch": no_fetch,
    }
    # Only override provider when explicitly set — otherwise honour the injected
    # BRISTLENOSE_LLM_PROVIDER env var / config default (see run() for rationale).
    if llm_provider is not None:
        settings_kwargs["llm_provider"] = llm_provider
    if codebook is not None:
        settings_kwargs["codebook"] = codebook
    # See run() — record the --llm forward-or-not decision in the ledger, attributed
    # to this CLI layer, before load_settings resolves the winner.
    from bristlenose.config import (
        describe_cli_provider_decision,
        hosted_by_desktop,
        note_resolution_input,
    )

    note_resolution_input(
        describe_cli_provider_decision(
            llm_provider, hosted=hosted_by_desktop(), command="analyze"
        )
    )
    settings = load_settings(**settings_kwargs)

    # First-run: no provider configured → print setup guidance and exit
    _maybe_guide_provider_setup(settings)

    _print_header(settings)

    if not _maybe_auto_doctor(settings, "analyze"):
        _run_preflight(settings, "analyze")

    from bristlenose.pipeline import Pipeline

    estimator, on_event = _build_estimator(settings)
    pipeline = Pipeline(
        settings, verbose=verbose, on_event=on_event,
        estimator=estimator, project_name_given=project_name_given,
    )
    try:
        with run_lifecycle(output_dir, KindEnum.ANALYZE) as _run_handle:
            pipeline.set_progress_sink(_run_handle.progress)
            result = asyncio.run(pipeline.run_analysis_only(transcripts_dir, output_dir))
            _run_handle.set_cost(compute_run_cost(
                result.llm_model,
                result.llm_input_tokens,
                result.llm_output_tokens,
            ))
            _run_handle.set_summary(result.summary)
    except ConcurrentRunError as exc:
        _say(MessageKind.ERROR, str(exc))
        raise typer.Exit(1) from exc
    except PreflightAbortedError as exc:
        _say(MessageKind.ERROR, str(exc))
        raise typer.Exit(2) from exc
    except PipelineAbandonedError as exc:
        # As `run` does: the banner, not typer's traceback (R121).
        _print_pipeline_failure(exc.cause, transcripts_dir, settings, command="analyze")
        raise typer.Exit(1) from exc

    _print_pipeline_summary(result)
    if _ran_but_found_nothing(result):
        # The summary has said "Finished with errors"; a script reads the code, not the line.
        raise typer.Exit(1)


# British English alias for analyze
analyse = app.command(name="analyse", hidden=True)(analyze)


@app.command(
    name="render",
    hidden=True,
    context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
)
def render(ctx: typer.Context) -> None:
    """Removed — use `bristlenose run` or `bristlenose serve`."""
    _say(MessageKind.ERROR, "bristlenose render was removed.")
    console.print()
    console.print("  To analyse interviews:        [bold]bristlenose run[/bold] <folder>")
    console.print("  To open a previous report:    [bold]bristlenose serve[/bold] <folder>")
    raise typer.Exit(2)


def _find_open_port(
    start: int = DEFAULT_SERVE_PORT, attempts: int = PORT_SCAN_ATTEMPTS
) -> int:
    """Find an available port starting from *start*.

    Tries *attempts* consecutive ports.  Raises RuntimeError if all are taken.
    """
    import socket

    for port in range(start, start + attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    msg = f"No available port in {start}–{start + attempts - 1}"
    raise RuntimeError(msg)


def _serve_root_for(input_dir: Path, output_dir: Path) -> Path:
    """The folder ``serve`` is handed after a run: the interview folder in the
    default layout, the output folder itself under ``-o`` — where serving the
    interview folder would root the server at a ``bristlenose-output/`` that
    does not exist."""
    if output_dir.resolve() == (input_dir / "bristlenose-output").resolve():
        return input_dir
    return output_dir


def _start_server(
    project_dir: Path,
    *,
    port: int,
    open_browser: bool = True,
    dev: bool = False,
    verbose: bool = False,
    announce_after_bind: bool = False,
) -> None:
    """Start the FastAPI server (blocking).  Used by both serve() and run().

    ``announce_after_bind`` (``serve``, N148): print the Report and MCP lines, and open the
    browser, only once the fixed port is really bound, instead of the caller printing them
    first.

    Two paths:

    - ``port != 0``: classic ``uvicorn.run(app, port=port)``. Caller knows the
      port up-front (CLI's djb2-derived choice, or an explicit ``--port``).
    - ``port == 0``: kernel-assigned port via ``bind(0)`` — needed when the
      desktop host spawns the sidecar and reads the chosen port from
      stdout. Uses the programmatic ``uvicorn.Config`` + ``Server`` API so
      we can read the bound port from the socket and emit the ``Report:``
      line *after* the bind succeeds (the host parses that URL for both
      readiness and the actual port).

    Independent of port path:

    - ``install_exit_logger`` is always called — one structured INFO line
      on every exit makes "why did it die?" a single-grep question.
    - ``install_parent_death_watcher`` runs only when
      ``_BRISTLENOSE_HOSTED_BY_DESKTOP=1`` is set by the caller. CLI users
      may ``nohup`` and outlive their starting shell; desktop users
      shouldn't have an orphan sidecar after a host crash.
    """
    import uvicorn

    from bristlenose.server.lifecycle import (
        install_exit_logger,
        install_parent_death_watcher,
    )

    install_exit_logger()
    if os.environ.get("_BRISTLENOSE_HOSTED_BY_DESKTOP") == "1":
        install_parent_death_watcher()

    if port == 0:
        _serve_dynamic_port(project_dir, dev=dev, verbose=verbose)
        return
    if announce_after_bind:
        _serve_dynamic_port(
            project_dir, dev=dev, verbose=verbose, port=port, open_browser=open_browser,
        )
        return

    report_url = _report_entry_url(port)
    if open_browser:
        _schedule_browser_open(report_url)

    app_instance = _create_admitted_app(project_dir, dev, verbose)
    uvicorn.run(
        app_instance,
        host="127.0.0.1",
        port=port,
        log_level="info" if verbose else "warning",
    )


def _may_open_browser() -> bool:
    """Whether serve may open a browser itself: macOS and Windows only (owner, 23 Dec 2026).

    The report link carries the server's token, and on Linux and the other Unixes a browser's
    argv is readable by every local user. The old token-free detour, a private file:// page,
    went to Text Editor on stock Ubuntu (xdg-open follows the text/html file default) and
    cannot reach the Firefox snap from a strict snap. So there serve only prints the link.
    That keeps serve from putting the token in argv; a browser the user starts from the link
    can still show it there.
    """
    return sys.platform in ("darwin", "win32")


def _schedule_browser_open(report_url: str, *, delay_sec: float = 1.0) -> None:
    """Open the report URL in the default browser after a short delay (never on Linux)."""
    if not _may_open_browser():
        return
    import threading
    import time
    import webbrowser

    def _open() -> None:
        time.sleep(delay_sec)
        webbrowser.open(report_url)

    threading.Thread(target=_open, daemon=True).start()


def _report_entry_url(port: int, *, dev: bool = False) -> str:
    """Return the report URL a human opens, minting its token before printing.

    The desktop host consumes the bare readiness URL and reads its credential
    from the preceding redacted stdout line.  ``serve --dev`` deliberately
    remains unauthenticated so the external-server desktop scheme works.
    """
    url = f"http://127.0.0.1:{port}/report/"
    if dev or os.environ.get("_BRISTLENOSE_HOSTED_BY_DESKTOP") == "1":
        return url
    import secrets
    from urllib.parse import urlencode

    token = os.environ.setdefault("_BRISTLENOSE_AUTH_TOKEN", secrets.token_urlsafe(32))
    # create_app treats an empty inherited override as absent too.
    if not token:
        token = secrets.token_urlsafe(32)
        os.environ["_BRISTLENOSE_AUTH_TOKEN"] = token
    return f"{url}?{urlencode({'t': token})}"


def _print_mcp_connect(port: int) -> None:
    """Vendor-neutral MCP connect block (design-mcp-server.md §9a).

    Prints the two primitives (URL + assembled Authorization header) and the
    permanent docs URL — never a vendor's command: dialects rot, so they
    live in the manual (and the Mac sheet) where they can update. Gated on
    ``import mcp`` succeeding, so a present-but-broken install prints the unavailable line rather
    than a working-looking block over a dead endpoint. (``mount_mcp_server`` no longer imports the
    package: it asks ``find_spec`` and builds on the first request, so there the same broken
    install is mounted and fails on first use. This import is after the bind and never runs for
    the desktop-hosted sidecar, so it is off the launch path.)
    """
    if os.environ.get("_BRISTLENOSE_HOSTED_BY_DESKTOP") == "1":
        # The desktop-hosted sidecar's stdout is a machine channel
        # (ServeManager parses it; "Copy error details" pastes it) and Mac
        # exposure is a later cycle — keep the block out of that buffer.
        return
    try:
        import mcp  # noqa: F401
    except ImportError:
        from rich.markup import escape

        from bristlenose.utils.install_channel import add_extra_command

        console.print(f"  [dim]MCP:    unavailable — {escape(add_extra_command('mcp'))}[/dim]")
        return
    # Pre-mint the auth token if no serve has minted one yet (the run path
    # prints this block BEFORE create_app runs). create_app recovers this
    # env var, so the printed header is always the served one.
    import secrets as _secrets

    os.environ.setdefault("_BRISTLENOSE_AUTH_TOKEN", _secrets.token_urlsafe(32))
    docs_url = "https://bristlenose.app/docs/connect-an-agent.html"
    console.print(f"  MCP:    [bold cyan]http://127.0.0.1:{port}/mcp/[/bold cyan]")
    console.print()
    console.print(
        "  [dim]Connect an agent — give it the MCP URL and this header. Works with any\n"
        "  MCP-compatible agent (Claude, ChatGPT, Codex). It can read your report.[/dim]"
    )
    # Use the same gate as the tool responses; do not promise codes-only when
    # names are included. The researcher-wide preference is read on every call
    # (docs/design-user-preferences.md), so this states it as it is at start.
    from bristlenose.server.grounding import _mcp_anonymise_active

    if _mcp_anonymise_active(None):
        names_message = "Anonymise for agents: On. MCP tools omit speaker names and use codes."
    else:
        names_message = "Anonymise for agents: Off. MCP tools include available speaker names."
    console.print(f"  [dim]{names_message}[/dim]")
    console.print(
        "  [dim]Quote text is shared as written and may contain names.\n"
        "  This CLI header also grants access to the report API, including names. How-to:[/dim]"
    )
    console.print(f"  [link={docs_url}]{docs_url}[/link]", soft_wrap=True)
    token = os.environ.get("_BRISTLENOSE_AUTH_TOKEN", "")
    if token:
        # markup=False: this line must be byte-exact. A minted token is
        # bracket-free, but an inherited env token might not be, and Rich
        # would silently eat [\w]+ sequences as style tags.
        console.print(f"\n    Authorization: Bearer {token}", markup=False, soft_wrap=True)
    console.print()


def _serve_dynamic_port(
    project_dir: Path,
    *,
    dev: bool,
    verbose: bool,
    port: int = 0,
    open_browser: bool = False,
) -> None:
    """Bind, then print the ``Report:`` and MCP lines once the socket is ready.

    Used when the caller passed ``--port 0`` (the desktop host does this
    so it can never collide with a slow-dying orphan sidecar — every
    launch gets a fresh port). Prints the ``Report:`` line *after* bind
    so the URL the host reads is the one actually accepting connections.

    ``port != 0`` (``bristlenose serve`` on its stable port, N148): the same, so a port
    another study is already serving prints no link, opens no browser, and ends with
    uvicorn's own refusal instead of a Report line for a server that never came up.
    """
    import asyncio

    import uvicorn

    startup_trace.mark("serve-entered")
    app_instance = _create_admitted_app(project_dir, dev, verbose)
    startup_trace.mark("app-built")
    config = uvicorn.Config(
        app_instance,
        host="127.0.0.1",
        port=port,
        log_level="info" if verbose else "warning",
    )
    server = uvicorn.Server(config)

    async def _run() -> None:
        # Run uvicorn in the background so we can read the assigned port
        # as soon as the socket is bound. ``server.started`` flips True
        # after the lifespan startup completes, by which point
        # ``server.servers[0].sockets`` is populated.
        startup_trace.mark("serve-task-created")
        serve_task = asyncio.create_task(server.serve())
        # Wait for the bind for as long as the server task lives. uvicorn opens the socket only
        # after the lifespan has started, so a slow lifespan is a late bind, not a missing one:
        # a bound server is announced however long it took (a fixed 10 s bound used to leave a
        # running server with no Report line and no browser). A refused bind or a failed
        # lifespan ends the task (SystemExit), which ends this wait with it.
        while not serve_task.done():
            if server.started and server.servers and server.servers[0].sockets:
                break
            await asyncio.sleep(0.05)
        if server.started and server.servers and server.servers[0].sockets:
            actual_port = server.servers[0].sockets[0].getsockname()[1]
            report_url = _report_entry_url(actual_port)
            startup_trace.mark("socket-bound")
            console.print(f"\n  Report: [bold cyan]{report_url}[/bold cyan]\n", soft_wrap=True)
            _print_mcp_connect(actual_port)
            if open_browser:
                _schedule_browser_open(report_url, delay_sec=0.0)
        await serve_task

    asyncio.run(_run())


def _available_palettes() -> list[str]:
    """Colour-palette identifiers, discovered from the theme's palette-*.css files.

    Mirrors the CSS palette files (and the frontend ``PALETTES`` list) so a new
    ``palette-<name>.css`` is a valid ``--palette`` value with no edit here.
    """
    colors_dir = Path(__file__).resolve().parent / "theme" / "colors"
    return sorted(p.stem.removeprefix("palette-") for p in colors_dir.glob("palette-*.css"))


@app.command()
def serve(
    project_dir: Annotated[
        Path | None,
        typer.Argument(
            help="Directory containing bristlenose-output/ from a previous run.",
        ),
    ] = None,
    port: Annotated[
        int,
        typer.Option("--port", "-p", help="Port to serve on."),
    ] = DEFAULT_SERVE_PORT,
    dev: Annotated[
        bool,
        typer.Option("--dev", help="Development mode: auto-reload on Python changes."),
    ] = False,
    palette: Annotated[
        str | None,
        typer.Option(
            "--palette",
            envvar="BRISTLENOSE_PALETTE",
            help="Colour palette for the report (e.g. default, edo, solarized).",
        ),
    ] = None,
    open_browser: Annotated[
        bool,
        typer.Option(
            "--open/--no-open",
            help="Open the report in the default browser (macOS and Windows; on Linux,"
            " open the printed link).",
        ),
    ] = True,
    verbose: Annotated[
        bool,
        typer.Option("--verbose", "-v", help="Enable verbose logging."),
    ] = False,
    check_startup_only: Annotated[
        bool,
        typer.Option("--check-startup-only", hidden=True),
    ] = False,
    standby: Annotated[
        bool,
        typer.Option("--standby", hidden=True),
    ] = False,
) -> None:
    """Serve a previous report (no analysis)."""
    if standby:
        # The Mac app's pre-started sidecar: import now, take the study from stdin, then carry on
        # exactly as if it had been given on the command line (docs/design-standby-sidecar.md).
        if project_dir is not None or check_startup_only:
            console.print("[red]--standby takes its study from stdin, not an argument.[/red]")
            raise typer.Exit(2)
        from bristlenose.standby import await_claim

        project_dir = await_claim()
    if project_dir is not None and not check_startup_only:
        _refuse_missing_folder(project_dir)
    if project_dir is not None:
        from bristlenose.output_paths import project_output_dir

        _refuse_unsafe_study(project_output_dir(project_dir))
    if check_startup_only:
        if project_dir is None:
            raise typer.Exit(2)
        # Internal native Retry probe: no settings, recovery, app, log or socket.
        return
    # --palette / BRISTLENOSE_PALETTE → env for app.py._html_root_attrs, which
    # renders data-color-theme onto <html>. The internal attribute keeps its
    # name; only the user-facing --palette / BRISTLENOSE_PALETTE spelling is new.
    if palette is not None:
        _allowed = _available_palettes()
        if palette not in _allowed:
            from rich.markup import escape

            console.print(
                f"[red]Unknown palette '{escape(palette)}'.[/red] "
                f"Available: {', '.join(_allowed)}"
            )
            raise typer.Exit(2)
        os.environ["BRISTLENOSE_PALETTE"] = palette
    startup_trace.mark("cli-settings-begin")
    settings = load_settings()
    startup_trace.mark("cli-settings-loaded")
    _run_preflight(settings, "serve")
    import uvicorn  # noqa: F401 — needed in the dev-mode branch below
    if not _may_open_browser():
        open_browser = False

    # The report is the database-backed SPA.  Static HTML belongs to the
    # pipeline's completed output, not server startup: a first analysis has a
    # deliberately partial intermediate directory, and serving must remain
    # available throughout it.

    # ``--port 0`` defers the Report: line to ``_serve_dynamic_port`` because
    # the actual port isn't known until uvicorn binds the socket. Used by the
    # macOS desktop host to avoid orphan-port collisions.
    if port == 0 and dev:
        console.print(
            "[red]--port 0 is not supported with --dev[/red] — "
            "uvicorn reload spawns workers that need a fixed port."
        )
        raise typer.Exit(1)
    if port != 0 and dev:
        # Dev (uvicorn reload) cannot print after a bind it does not make: the lines go first.
        report_url = _report_entry_url(port, dev=True)
        console.print(f"\n  Report: [bold cyan]{report_url}[/bold cyan]", soft_wrap=True)
        _print_mcp_connect(port)
        console.print("  [dim]Dev mode: responsive playground enabled[/dim]")
        console.print()

    if dev:
        import atexit
        import signal
        import socket
        import subprocess
        import threading
        import webbrowser

        # Open browser for dev mode (non-dev uses _start_server which handles this)
        def _open_browser_fn() -> None:
            import time

            time.sleep(1.0)
            webbrowser.open(report_url)

        if open_browser:
            threading.Thread(target=_open_browser_fn, daemon=True).start()

        # Start Vite dev server as a subprocess (unless already running).
        vite_proc: subprocess.Popen[bytes] | None = None
        frontend_dir = Path(__file__).resolve().parent.parent / "frontend"
        if frontend_dir.is_dir():
            vite_port = 5173
            # Check if Vite is already running on the port.
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                port_in_use = sock.connect_ex(("127.0.0.1", vite_port)) == 0
            if port_in_use:
                console.print(f"  [dim]Vite already running on :{vite_port}[/dim]")
            else:
                console.print(f"  [dim]Starting Vite dev server on :{vite_port}[/dim]")
                vite_proc = subprocess.Popen(
                    ["npx", "vite", "--port", str(vite_port)],
                    cwd=str(frontend_dir),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )

                def _cleanup_vite() -> None:
                    if vite_proc and vite_proc.poll() is None:
                        vite_proc.send_signal(signal.SIGINT)
                        try:
                            vite_proc.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            vite_proc.kill()

                atexit.register(_cleanup_vite)

        # In serve --dev uvicorn uses the explicit ungated factory
        # itself (needed for reload). Stash project_dir in the environment
        # so the factory can recover it.
        if project_dir is not None:
            os.environ["_BRISTLENOSE_PROJECT_DIR"] = str(project_dir.resolve())
        os.environ["_BRISTLENOSE_DEV"] = "1"
        os.environ["_BRISTLENOSE_PORT"] = str(port)
        if verbose:
            os.environ["_BRISTLENOSE_VERBOSE"] = "1"

        uvicorn.run(
            "bristlenose.server.app:create_dev_app",
            host="127.0.0.1",
            port=port,
            reload=True,
            # Watch the package, not the working directory: from the repo root the default
            # watches everything, and a sidecar rebuild under desktop/Bristlenose/Resources/
            # restarted the server dozens of times (12 Oct 2026). CSS and templates under
            # bristlenose/theme/ are served live in dev mode and need no restart.
            reload_dirs=[str(Path(__file__).resolve().parent)],
            # The one generated file in the package: the sidecar build writes it at the
            # start of every Xcode build, so a Mac build restarted the dev server (13 Oct).
            reload_excludes=["_build_info.py"],
            factory=True,
            log_level="info" if verbose else "warning",
        )
    else:
        _start_server(
            project_dir or Path("."),
            port=port,
            open_browser=open_browser,
            verbose=verbose,
            announce_after_bind=True,
        )


# ---------------------------------------------------------------------------
# Status command
# ---------------------------------------------------------------------------


@app.command()
def status(
    project_dir: Annotated[
        Path,
        typer.Argument(help="Input directory (or output directory) from a previous run."),
    ],
    verbose: Annotated[
        bool,
        typer.Option("-v", "--verbose", help="Show per-session detail."),
    ] = False,
) -> None:
    """Show pipeline status for a project (read-only, no LLM calls)."""
    from bristlenose.manifest import has_manifest
    from bristlenose.output_paths import project_output_dir
    from bristlenose.status import get_project_status

    _refuse_missing_folder(project_dir)
    # Resolve output directory — accept either input dir or output dir
    output_dir = _resolve_output_dir(project_dir)
    if output_dir is None:
        console.print(
            f"No pipeline data found in [bold]{_text(project_dir)}[/bold].\n"
            f"Run [bold]{_typed('bristlenose run', project_dir)}[/bold] to start."
        )
        # A hard crash can leave the previous report in the stash and no output
        # folder at all — which is when the stash is the only copy (P2).
        _report_stashed_output(project_output_dir(project_dir))
        raise typer.Exit(1)

    project_status = get_project_status(output_dir)
    if project_status is None and has_manifest(output_dir):
        # There is one and it will not read: say so, not "no manifest". Moves
        # nothing (status is read-only); the next run sets it aside (#18).
        from rich.markup import escape

        _say(
            MessageKind.WARNING,
            f"The pipeline manifest in [bold]{escape(str(output_dir))}[/bold] couldn't "
            f"be read, so Bristlenose can't tell which stages are done.",
        )
        console.print(
            f"Run [bold]{_typed('bristlenose run', project_dir)}[/bold] to rebuild it "
            f"— every stage runs again."
        )
        _report_stashed_output(output_dir)
        raise typer.Exit(1)
    if project_status is None:
        console.print(
            f"No pipeline manifest in [bold]{_text(output_dir)}[/bold].\n"
            f"Run [bold]{_typed('bristlenose run', project_dir)}[/bold] to start."
        )
        _report_stashed_output(output_dir)
        raise typer.Exit(1)

    _print_project_status(project_status, output_dir=output_dir, verbose=verbose)
    _report_stashed_output(output_dir)


def _finish_cut_off_delete(input_dir: Path, output_dir: Path) -> None:
    """Hold the study's lock shared for this run, after a cut-off Delete Session is finished.

    Taken, then looked: the lock (``utils.study_lock``) is held from here until the process
    ends, so a delete refuses while the run starts and runs, and the journal is looked for
    only under it (found by review, 19 Dec 2026). A journal found is finished or undone
    under the lock exclusive, then the hold is taken and the folder looked at again
    (``session_deletion.settle_shared``); a journal that will not go refuses the run, which
    would otherwise read a half-moved session's remaining files as the session. Recovery
    only for the study's own output folder: the journal lives there.
    """
    from bristlenose import session_deletion as sd
    from bristlenose.utils import study_lock

    def refuse() -> NoReturn:
        _say(MessageKind.ERROR, "A session is being deleted from this study. "
             "Try again once it has finished.")
        raise typer.Exit(1)

    def take() -> bool:
        return study_lock.hold_shared_for_process(output_dir, wait=60.0)

    def drop() -> None:
        study_lock.drop_shared(output_dir)

    try:
        same = output_dir.resolve() == sd.output_dir_of(input_dir).resolve()
    except OSError:
        same = False
    if not same:
        if not take():
            refuse()
        return
    try:
        state = sd.settle_shared(input_dir, output_dir, take, drop)
    except sd.DeleteInProgressError:
        refuse()
    if state == "stranded":
        # Recovery raised, so the delete's journal is still there: scanning the folder now
        # would read the half-moved session as the session (found by review, 19 Dec 2026).
        drop()
        refuse()


@app.command(name="delete-session")
def delete_session(
    project_dir: Annotated[
        Path,
        typer.Argument(help="The study's folder (the one with the recordings)."),
    ],
    session: Annotated[
        str,
        typer.Argument(help="The session to delete: its number (3) or id (s3)."),
    ],
    yes: Annotated[
        bool,
        typer.Option("-y", "--yes", help="Delete without asking."),
    ] = False,
) -> None:
    """Delete one session: its transcript, quotes and your work on it, and move its files to the Trash.

    No model is called and no analysis runs. A file the Trash won't take is moved to a
    "Deleted by Bristlenose" folder in the study instead, which Bristlenose never reads.
    """
    from bristlenose import session_deletion as sd
    from bristlenose.stages.s12_render_output import read_pipeline_metadata

    _refuse_missing_folder(project_dir)
    project_dir = project_dir.absolute()
    output_dir = sd.output_dir_of(project_dir)
    if not output_dir.is_dir():
        _say(MessageKind.ERROR, f"No analysis found in {_text(project_dir)}.")
        raise typer.Exit(1)
    sid = session if session.startswith("s") else f"s{session}"
    _refuse_unsafe_study(output_dir)
    # A delete a crash cut off is finished (or undone) before another starts. Only when there
    # is one: the recovery waits for the study's lock, which a run holds for as long as it
    # runs, so a delete during a run sat a minute and then gave the wrong reason (found
    # 19 Dec 2026). Looked at unlocked, which is safe: the delete itself looks again under
    # the lock, and refuses run_in_progress there.
    try:
        if sd.has_unfinished(output_dir):
            sd.finish_unfinished(project_dir)
    except sd.DeleteInProgressError:
        _say(MessageKind.ERROR, "Another session is being deleted from this study. "
             "Try again once it has finished.")
        raise typer.Exit(1) from None
    preview = sd.prepare(project_dir, sid)
    if preview.refusal == sd.REFUSE_UNKNOWN:
        _say(MessageKind.ERROR, f"There's no session {session} in this study.")
        raise typer.Exit(1)
    if preview.refusal == sd.REFUSE_RUNNING:
        _say(MessageKind.ERROR, "An analysis is running on this study. "
             "Delete the session once it has finished.")
        raise typer.Exit(1)
    if preview.refusal is not None:
        _say(MessageKind.ERROR, "Bristlenose can't delete the session now. Try again shortly.")
        raise typer.Exit(1)
    name = read_pipeline_metadata(output_dir).get("project_name") or project_dir.name
    trash = sd.system_trash if sd.has_system_trash() else None
    where = "the Trash" if trash is not None else f"the \u201c{sd.DELETED_DIR_NAME}\u201d folder"
    if not yes:
        if not _stdin_is_a_terminal():
            _say(MessageKind.ERROR, f"Deleting session {preview.session_number} can't be undone "
                 "from Bristlenose. Add --yes to delete it.")
            raise typer.Exit(2)
        n = preview.session_number
        what = ["transcript", count_noun(preview.quotes, "quote")]
        if preview.counts is not None:
            what += preview.counts.lines()
        console.print(f"Session {n} of \u201c{name}\u201d: {', '.join(what)}.", markup=False)
        if preview.counts is None:
            console.print("Bristlenose couldn't count your work on this session; "
                          "deleting it discards whatever there is.")
        if preview.files:
            console.print(f"Moves to {where}:", markup=False)
            for f in preview.files:
                note = "  (added after analysis)" if f.set_aside else ""
                console.print(f"  {f.rel}{note}", markup=False)
        if not typer.confirm(f"Delete session {n}?", default=False):
            console.print("Nothing changed.")
            raise typer.Exit(0)
    import time

    started = time.perf_counter()
    from bristlenose.server.db import StudyIsNewerError, StudyUpgradeNeedsConsentError
    from bristlenose.server.study_format import NotAStudyError, StudyUpgradeError

    try:
        outcome = sd.delete(project_dir, sid, preview.digest, trash=trash)
    except StudyIsNewerError as exc:
        _refuse_newer_study(exc)
    except StudyUpgradeNeedsConsentError as exc:
        _ask_before_upgrade(exc)
    except (StudyUpgradeError, NotAStudyError) as exc:
        # The database wouldn't open, and nothing moved: the delete opens it first.
        _say(MessageKind.ERROR, str(exc))
        raise typer.Exit(2) from None
    except sd.DeletionRefusedError as exc:
        # The delete looks again under the study's lock, so a refusal here can be any of
        # them, not only a folder that changed (found by review, 19 Dec 2026).
        if exc.code == sd.REFUSE_CHANGED:
            _say(MessageKind.ERROR, "The session's files changed while you were asked. "
                 "Nothing was deleted.")
        elif exc.code == sd.REFUSE_RUNNING:
            _say(MessageKind.ERROR, "An analysis is running on this study. "
                 "Delete the session once it has finished.")
        else:
            _say(MessageKind.ERROR, "Bristlenose can't delete the session now. Try again shortly.")
        raise typer.Exit(1) from None
    except sd.DeletionFailedError as exc:
        if exc.stranded:
            _say(MessageKind.ERROR, "A file of the session couldn't be moved, and some that had "
                 "moved couldn't be put back. Bristlenose tries again the next time it opens "
                 "this study.")
        else:
            _say(MessageKind.ERROR, "A file of the session couldn't be moved, so nothing was "
                 "deleted. Check that the study's folder can be written to.")
        raise typer.Exit(1) from None
    from bristlenose.pipeline import _print_step

    _print_step(f"Deleted session {preview.session_number}", time.perf_counter() - started)
    if outcome.binned and trash is not None:
        n = len(outcome.binned)
        console.print(
            f"{count_noun(n, 'file')} couldn\u2019t go to the Trash, so "
            f"{'it was' if n == 1 else 'they were'} moved to the "
            f"\u201c{sd.DELETED_DIR_NAME}\u201d folder in the project.", markup=False)


def _say_carry_incomplete(output_dir: Path, *, indent: str = "") -> None:
    """A fresh analysis replaced the report, but an export in it would not move.

    DRAFT wording (copy-for-approval-2026-10-23.md, RE#13).
    """
    from bristlenose.utils import output_backup

    _say(
        MessageKind.WARNING,
        f"An exported folder couldn't be moved into the new report, so the "
        f"previous report is kept at {_text(output_backup.backup_path_for(output_dir))} "
        f"until the next run moves it.",
        indent=indent,
    )


def _report_stashed_output(output_dir: Path) -> None:
    """Name any stashed or failed-run tree sitting beside the output.

    Both are dot-prefixed so Bristlenose cannot re-ingest a stashed report as
    interview material — which also means Finder never shows them. They hold a
    full copy of the output directory, `pii_summary.txt` included, so a
    researcher deleting a project needs to be told they are there. `SECURITY.md`
    says `status` reports them; this is that.
    """
    from rich.markup import escape
    from rich.text import Text

    from bristlenose.utils import output_backup

    backup = output_backup.backup_path_for(output_dir)
    if backup.exists():
        # While a run holds the project the stash is its safety net; otherwise it
        # is what a crash left behind, and the next run puts it back. Either way
        # it may be the only copy of the report, so no delete hint for it.
        if output_backup.project_is_locked(output_dir):
            note = "your previous report, kept while a run is in flight"
        elif output_backup.backup_is_replaced(output_dir):
            # A Re-analyse that analysed a session and was then cut short: by
            # the rule it is the report now (`output_backup.settle`).
            note = "your previous report, replaced by a fresh analysis; the next run deletes it"
        else:
            note = "your previous report; the next run puts it back"
        _say(MessageKind.INFO, f"{escape(backup.name)} — {note}")
    for leftover in output_backup.leftovers_for(output_dir):
        # Left by a put-back or a delete cut short, or kept by a build with the
        # 22 Oct hold-back. Nothing reads them. DRAFT wording (RE#13).
        if "-discarding" in leftover.name:
            note = "a replaced report, partly deleted; the next run deletes it"
        else:
            note = "a failed run's work; the next run deletes it"
        _say(MessageKind.INFO, f"{escape(leftover.name)} — {note}")
        # One line the shell reads back as `rm -rf <this path>`: quoted (a folder
        # called "Acme onboarding" otherwise pastes as two arguments and deletes a
        # sibling called "Acme"), and never folded at a space in the path.
        hint = Text("    Delete with: ")
        hint.append(f"rm -rf {shlex.quote(str(leftover))}", style="bold")
        console.print(hint, soft_wrap=True)


def _resolve_output_dir(project_dir: Path) -> Path | None:
    """Find the output directory from an input dir or output dir path.

    Returns the output directory (the one containing ``.bristlenose/``),
    or None if no pipeline data is found. One rule, ``project_output_dir``:
    this used to try ``<p>/.bristlenose`` first, so a project littered by a
    serve that had rooted itself at the interview folder reported the litter
    rather than the report (12 Oct 2026).
    """
    from bristlenose.output_paths import project_output_dir

    output_dir = project_output_dir(project_dir)
    if (output_dir / ".bristlenose").is_dir():
        return output_dir

    # Legacy layout: output/ directory
    legacy = project_dir / "output"
    if (legacy / ".bristlenose").is_dir():
        return legacy

    return None


def _print_project_status(
    project_status: ProjectStatus,
    *,
    output_dir: Path | None = None,
    verbose: bool = False,
) -> None:
    """Print formatted project status to the console."""
    from datetime import datetime

    from bristlenose.manifest import StageStatus

    # Header
    console.print(f"\n  [bold]{_text(project_status.project_name)}[/bold]")
    console.print(f"  [dim]Pipeline v{project_status.pipeline_version}[/dim]")

    # Format last run timestamp. The manifest stores UTC; show it on this
    # machine's clock (an aware value only: a naive one has no instant to move).
    # The day is written from `dt.day`, not `%-d`, which raises on Windows.
    try:
        from bristlenose.utils.timecodes import to_local

        dt = datetime.fromisoformat(project_status.last_run)
        if dt.tzinfo is not None:
            dt = to_local(dt)
        last_run_str = f"{dt.day} {dt:%b %Y %H:%M}"
    except (ValueError, TypeError):
        last_run_str = project_status.last_run
    console.print(f"  [dim]Last run: {last_run_str}[/dim]\n")

    # Stages
    for info in project_status.stages:
        if info.status == StageStatus.COMPLETE:
            icon = cli_prefix(MessageKind.SUCCESS)
        elif info.status in (StageStatus.PARTIAL, StageStatus.RUNNING):
            icon = cli_prefix(MessageKind.WARNING)
        else:
            icon = "[dim]✗[/dim]"

        from rich.markup import escape

        detail = f"  [dim]{escape(info.detail)}[/dim]" if info.detail else ""
        name_padded = info.name.ljust(20)
        console.print(f"  {icon} {name_padded}{detail}")

        if not info.file_exists:
            console.print(f"    [dim yellow]{info.file_missing_warning}[/dim yellow]")

        # Per-session detail in verbose mode
        if verbose and output_dir and info.session_total and info.status != StageStatus.PENDING:
            from bristlenose.manifest import load_manifest

            manifest = load_manifest(output_dir)
            if manifest:
                record = manifest.stages.get(info.stage_key)
                if record and record.sessions:
                    for sid, sr in sorted(record.sessions.items()):
                        s_icon = (
                            cli_prefix(MessageKind.SUCCESS)
                            if sr.status == StageStatus.COMPLETE
                            else "[dim]✗[/dim]"
                        )
                        provider_str = f"  [dim]({sr.model})[/dim]" if sr.model else ""
                        console.print(f"      {s_icon} {sid}{provider_str}")

    # Cost
    if project_status.total_cost_usd > 0:
        console.print(
            f"\n  [dim]Cost so far: ${project_status.total_cost_usd:.2f}[/dim]"
        )

    console.print()


# ---------------------------------------------------------------------------
# Utility commands (doctor, configure, help)
# ---------------------------------------------------------------------------


def _set_current_provider(canonical: str) -> None:
    """Record ``canonical`` as the current analysis provider (user-level config).

    The CLI mirror of the macOS app's behaviour: the provider stays whatever
    you last set, until you set another. Written to the user-level config .env
    (lowest priority — a project ``.env``, ``BRISTLENOSE_LLM_PROVIDER``, or
    ``--llm`` still overrides per run). Loud by design: switching happens in
    the same breath as the user's own configure/use action, never silently.
    """
    from bristlenose.config import hosted_by_desktop
    from bristlenose.credentials import read_user_config_var, write_user_config_var
    from bristlenose.providers import PROVIDERS

    if hosted_by_desktop():  # GUI owns provider choice on the desktop
        return

    previous = read_user_config_var("BRISTLENOSE_LLM_PROVIDER")
    write_user_config_var("BRISTLENOSE_LLM_PROVIDER", canonical)

    display = PROVIDERS[canonical].display_name if canonical in PROVIDERS else canonical
    if previous and previous != canonical and previous in PROVIDERS:
        was = PROVIDERS[previous].display_name
        console.print(f"{display} is now your provider for analysis (was {was}).")
        console.print(
            f"Switch back any time:  [bold]bristlenose use "
            f"{_CANONICAL_TO_CLI.get(previous, previous)}[/bold]"
        )
    else:
        console.print(f"{display} is now your provider for analysis.")

    env_override = os.environ.get("BRISTLENOSE_LLM_PROVIDER")
    if env_override and env_override != canonical:
        _say(
            MessageKind.WARNING,
            f"BRISTLENOSE_LLM_PROVIDER={env_override} is set in your environment "
            "and overrides this choice — unset it to make this stick.",
        )
    else:
        _warn_dotenv_override("BRISTLENOSE_LLM_PROVIDER", canonical)


def _warn_dotenv_override(var: str, chosen: str) -> None:
    """Warn when a .env file Bristlenose reads sets ``var`` to something else.

    The current-provider choice lives in the user-level config; a project
    ``.env`` (or the repo's own, in a dev install) is read after it and wins, so
    "any-llm is now your provider" would otherwise be announced while runs from
    that folder still use Claude (found by the any-llm walks, 23 Oct 2026).
    """
    from dotenv import dotenv_values
    from rich.markup import escape

    from bristlenose.config import _find_env_files
    from bristlenose.credentials import user_config_env_path
    from bristlenose.providers import get_provider_aliases

    user_cfg = user_config_env_path()
    aliases = get_provider_aliases()
    winner: tuple[str, str] | None = None
    for path in _find_env_files():
        if path == user_cfg:
            continue
        value = dotenv_values(path).get(var)
        if value:
            winner = (str(path), value)  # last file wins, as pydantic-settings reads them
    if winner is None:
        return
    source, value = winner
    normalised = aliases.get(value.lower(), value.lower()) if var.endswith("PROVIDER") else value
    if normalised != chosen:
        _say(
            MessageKind.WARNING,
            f"{escape(source)} sets {var}={escape(value)}, which overrides this choice "
            "for runs that read that file. Remove the line to make this stick.",
        )


@app.command()
def use(
    provider: Annotated[
        str,
        typer.Argument(
            help=(
                "Provider to use for analysis: claude, chatgpt, gemini, azure, local, "
                "any-llm, or an any-llm model as provider:model."
            )
        ),
    ],
) -> None:
    """Choose which AI provider runs the analysis.

    Persists the choice in your user-level config — the CLI equivalent of the
    macOS app keeping the provider you last set. Keys stay stored; switch any
    time. --llm and BRISTLENOSE_LLM_PROVIDER still override per run.
    """
    from bristlenose.config import _CLOUD_KEY_FIELDS
    from bristlenose.providers import PROVIDERS, get_provider_aliases

    aliases = get_provider_aliases()
    name = provider.lower()
    if ":" in name:
        # `bristlenose use mistral:mistral-large-latest` — an any-llm model.
        _use_anyllm_model(provider.strip())
        return
    canonical = aliases.get(name, name)
    if canonical not in PROVIDERS:
        _say(MessageKind.ERROR, f"Unknown provider: {provider}")
        console.print("Available: claude, chatgpt, gemini, azure, local, any-llm")
        raise typer.Exit(1)

    if canonical == "anyllm":
        settings = load_settings()
        if not settings.anyllm_model:
            # Switching with no model would announce a provider the next run
            # can't use. Name the model instead.
            _say(MessageKind.ERROR, "any-llm needs a model first")
            console.print(
                "Choose one:  [bold]bristlenose configure any-llm[/bold]  "
                "or  [bold]bristlenose use provider:model[/bold]"
            )
            raise typer.Exit(1)
        _set_current_provider("anyllm")
        console.print(f"Model: {settings.anyllm_model}", markup=False, highlight=False)
        return

    if canonical == "local":
        _set_current_provider("local")
        console.print(
            "If Ollama isn't set up yet:  [bold]bristlenose configure local[/bold]"
        )
        return

    settings = load_settings()
    display = PROVIDERS[canonical].display_name
    if not getattr(settings, _CLOUD_KEY_FIELDS[canonical]):
        _say(MessageKind.ERROR, f"No {display} key is configured.")
        console.print(
            f"  Run:  [bold]bristlenose configure "
            f"{_CANONICAL_TO_CLI.get(canonical, canonical)}[/bold]"
        )
        raise typer.Exit(1)

    _set_current_provider(canonical)


def _use_anyllm_model(model: str) -> None:
    """``bristlenose use mistral:mistral-large-latest``: switch to an any-llm model.

    Like ``use claude``: no network call, nothing asked. The key must already be
    there (the provider's environment variable, or stored by
    ``configure any-llm``); if it isn't, say so and change nothing.
    """
    from rich.markup import escape

    from bristlenose.config import BristlenoseSettings
    from bristlenose.credentials import read_user_config_var, write_user_config_var
    from bristlenose.llm import anyllm

    ready = anyllm.readiness(BristlenoseSettings(anyllm_model=model))
    if not ready.ready:
        _say_anyllm_problem(ready)
        raise typer.Exit(1)
    previous = read_user_config_var("BRISTLENOSE_ANYLLM_MODEL")
    write_user_config_var("BRISTLENOSE_ANYLLM_MODEL", model)
    _set_current_provider("anyllm")
    was = f" (was {previous})" if previous and previous != model else ""
    console.print(f"Model: {model}{was}", markup=False, highlight=False)
    env_model = os.environ.get("BRISTLENOSE_ANYLLM_MODEL")
    if env_model and env_model != model:
        _say(
            MessageKind.WARNING,
            f"BRISTLENOSE_ANYLLM_MODEL={escape(env_model)} is set in your environment "
            "and overrides this choice — unset it to make this stick.",
        )
    else:
        _warn_dotenv_override("BRISTLENOSE_ANYLLM_MODEL", model)


def _configure_anyllm(key: str | None) -> None:
    """``bristlenose configure any-llm`` (docs/design-any-llm.md §5.2).

    Asks for the model, finds or asks for that provider's key, checks it with
    the run's own preflight request, stores a typed key per inner provider, and
    makes any-llm the current provider. Every refusal comes from
    ``anyllm.readiness`` / ``explain``, so it reads the same here as at run time.
    """
    from rich.markup import escape

    from bristlenose.credentials import (
        EnvCredentialStore,
        FileCredentialStore,
        get_credential_store,
        get_credential_store_label,
        read_user_config_var,
        set_verified,
        write_user_config_var,
    )
    from bristlenose.llm import anyllm
    from bristlenose.preflight.api_key import _validate_anyllm
    from bristlenose.providers import credential_service_name

    state = anyllm.install_state()
    if state is not None:
        _say_anyllm_problem(
            anyllm.Readiness("not-installed" if state == "not-installed" else "broken",
                             detail=state)
        )
        raise typer.Exit(1)

    console.print()
    env_model = os.environ.get("BRISTLENOSE_ANYLLM_MODEL", "").strip()
    if env_model:
        model = env_model
        console.print(
            f"Model: {model}  (from BRISTLENOSE_ANYLLM_MODEL)", markup=False, highlight=False
        )
    else:
        console.print(
            "Which model? Write it as provider:model, e.g. mistral:mistral-large-latest",
            markup=False, highlight=False,
        )
        current = read_user_config_var("BRISTLENOSE_ANYLLM_MODEL") or ""
        model = typer.prompt("Model", default=current or None, show_default=bool(current)).strip()

    ready = anyllm.readiness_for_model(model, api_key=key.strip() if key else None)
    if ready.status == "no-key":
        entered = typer.prompt(
            f"Enter your {anyllm.display_name(ready.inner)} API key", hide_input=True
        ).strip()
        if not entered:
            _say(MessageKind.ERROR, "No key entered")
            raise typer.Exit(1)
        key = entered
        ready = anyllm.readiness_for_model(model, api_key=key)
    if not ready.ready:
        _say_anyllm_problem(ready)
        raise typer.Exit(1)

    name = anyllm.display_name(ready.inner)
    if ready.key_source == "environment":
        console.print(f"Using the {name} key from your environment ({ready.env_var}).")
    elif ready.key_source not in ("", "given"):
        console.print(f"Using the stored {name} key ({ready.key_source}).")

    from bristlenose.llm.billing_hints import recovery_message

    while True:
        console.print(f"Checking with {name} (estimated ~$0.0001, no transcript content)...", end=" ")
        result = _validate_anyllm(ready.api_key or "", model)
        if result.ok:
            _say(MessageKind.SUCCESS, "Valid")
            break
        if result.error_class == "network":
            _say(
                MessageKind.WARNING,
                f"Couldn't reach {name} to check: {escape(result.raw_message)}",
            )
            console.print("Saving anyway...")
            break
        if result.error_class in ("upstream_busy", "upstream_failed"):
            # The gateway accepted the key and the model's host refused the
            # request: the key is proven, only the model couldn't be checked,
            # as when the provider can't be reached above.
            _say(
                MessageKind.WARNING,
                recovery_message(
                    "anyllm", result.error_class,
                    raw_message=result.raw_message, provider_display=name,
                    host=result.host,
                ),
            )
            console.print("Saving anyway...")
            break
        _say(
            MessageKind.ERROR,
            "Not valid — "
            + recovery_message(
                "anyllm", result.error_class or "",
                raw_message=result.raw_message, provider_display=name, in_configure=True,
            ),
        )
        # A rejected key must be replaceable here: the run's failure banner
        # sends the user to this command. A stored key is asked for again; an
        # environment key can only be fixed where it is set.
        if result.error_class == "invalid_key" and ready.key_source == "environment":
            console.print(
                f"  {ready.env_var} is set in your environment and was rejected: "
                "replace or unset it, then run this again.",
                markup=False, highlight=False,
            )
            raise typer.Exit(1)
        if result.error_class != "invalid_key" or not _is_tty():
            raise typer.Exit(1)
        entered = typer.prompt(f"Enter a new {name} API key", hide_input=True).strip()
        if not entered:
            raise typer.Exit(1)
        ready = anyllm.readiness_for_model(model, api_key=entered)
        if not ready.ready:
            _say_anyllm_problem(ready)
            raise typer.Exit(1)

    if ready.shadowed_by:
        _say(
            MessageKind.WARNING,
            f"{ready.shadowed_by} is set in your environment and is used instead of a "
            "stored key: unset it to use the key you gave.",
        )
    if ready.key_source == "given" and ready.api_key:
        store = get_credential_store()
        cred_key = anyllm.credential_key(ready.inner)
        try:
            persisted = set_verified(store, cred_key, ready.api_key)
        except NotImplementedError:
            persisted = False
        if not persisted:
            _say(
                MessageKind.ERROR,
                f"Not saved — the key did not read back from {get_credential_store_label()}.",
            )
            raise typer.Exit(1)
        if isinstance(store, FileCredentialStore):
            _say(MessageKind.SUCCESS, f"Saved to {escape(display_path(store.path))}")
        elif not isinstance(store, EnvCredentialStore):
            _say(
                MessageKind.SUCCESS,
                f'Stored in {get_credential_store_label()} as "{credential_service_name(cred_key)}"',
            )

    where = anyllm.destination(ready.inner)
    if ready.inner in anyllm.GATEWAYS:
        console.print(
            f"Transcripts will go to {where}, which passes them to the model's host. "
            "Check the data policy of the host behind the model you picked.",
            style="dim", markup=False, highlight=False,
        )
    else:
        console.print(
            f"Transcripts will go to {where}.",
            style="dim", markup=False, highlight=False,
        )

    if anyllm.insecure_base(ready.inner):
        _say(
            MessageKind.WARNING,
            "That address is plain HTTP to another machine: your key and transcripts "
            "would cross the network unencrypted.",
        )

    write_user_config_var("BRISTLENOSE_ANYLLM_MODEL", model)
    console.print()
    _set_current_provider("anyllm")
    console.print("Run it with:  [bold]bristlenose run <folder>[/bold]", highlight=False)


@app.command()
def configure(
    provider: Annotated[
        str,
        typer.Argument(
            help="Provider to configure: claude, chatgpt, gemini, azure, local, any-llm, or miro."
        ),
    ],
    key: Annotated[
        str | None,
        typer.Option("--key", "-k", help="API key (if not provided, prompts interactively)."),
    ] = None,
) -> None:
    """Set up API credentials for an LLM provider.

    Validates the key with a test API call, then stores it securely in your
    system credential store (macOS Keychain or Linux Secret Service). Where
    there is none (Windows, or a Linux machine with no keyring), it persists
    the key to a protected config file instead — so the command always leaves
    you configured.
    """
    from bristlenose.credentials import (
        EnvCredentialStore,
        FileCredentialStore,
        get_credential_store,
        get_credential_store_label,
        set_verified,
    )
    from bristlenose.doctor import (
        _validate_anthropic_key,
        _validate_openai_key,
    )
    from bristlenose.providers import CREDENTIALS, PROVIDERS, credential_service_name

    provider = provider.lower()

    # Normalise aliases — the registry's, plus Miro, which is a credential
    # `configure` stores but not an LLM provider.
    provider_map = {"miro": "miro"}
    for spec in PROVIDERS.values():
        for alias in (spec.name, *spec.aliases):
            provider_map[alias] = spec.name
    canonical = provider_map.get(provider)
    if canonical is None:
        _say(MessageKind.ERROR, f"Unknown provider: {provider}")
        console.print("Available: claude, chatgpt, gemini, azure, local, any-llm, miro")
        raise typer.Exit(1)

    # Local (Ollama) has no key to store — set up the runtime instead, so the
    # `configure <provider>` verb is uniform across every provider.
    if canonical == "local":
        if _setup_local_provider() is None:
            raise typer.Exit(1)
        _set_current_provider("local")
        console.print("Run it with:  [bold]bristlenose run <folder>[/bold]")
        return

    # A key typed on the command line lands in shell history (and `ps`); the
    # prompt below is hidden input. Said once, before any provider branch, so
    # the any-llm route is covered too (docs/design-keychain.md "Accepted
    # exposures").
    if key is not None:
        _say(
            MessageKind.WARNING,
            "A key on the command line is insecure. Omit --key to be prompted "
            "with hidden input.",
        )

    # any-llm: the key belongs to the inner provider the model names, so the
    # model comes first (docs/design-any-llm.md §5.2).
    if canonical == "anyllm":
        _configure_anyllm(key)
        return

    display_name = PROVIDERS[canonical].display_name if canonical in PROVIDERS else "Miro"

    # Get key from option or prompt
    if key is None:
        console.print()
        prompt_label = (
            f"Enter your {display_name} access token"
            if canonical == "miro"
            else f"Enter your {display_name} API key"
        )
        key = typer.prompt(prompt_label, hide_input=True)

    if not key.strip():
        _say(MessageKind.ERROR, "No key entered")
        raise typer.Exit(1)

    key = key.strip()

    # Validate
    console.print("Validating...", end=" ")
    # Declared, because the four branches disagree: three validators return
    # tuple[bool | None, str] and validate_miro_token returns
    # tuple[bool | None, str | None], so inference pins `error` to whichever
    # branch is read first.
    is_valid: bool | None
    error: str | None
    if canonical == "anthropic":
        is_valid, error = _validate_anthropic_key(key)
    elif canonical == "openai":
        is_valid, error = _validate_openai_key(key)
    elif canonical == "google":
        from bristlenose.doctor import _validate_google_key

        is_valid, error = _validate_google_key(key)
    elif canonical == "miro":
        from bristlenose.miro_client import validate_miro_token

        is_valid, error = validate_miro_token(key)
    else:
        # Azure needs endpoint+deployment to validate fully; skip for now
        is_valid, error = None, "needs endpoint and deployment to validate"

    if is_valid is False:
        _say(MessageKind.ERROR, f"Invalid — {error}")
        raise typer.Exit(1)
    if is_valid is None:
        _say(MessageKind.WARNING, f"Could not validate: {error}")
        console.print("Storing anyway...")
    else:
        _say(MessageKind.SUCCESS, "Valid")

    # Store it — keyring if available, else the persisting config file — and
    # read it back. A clean `set()` is not evidence: the macOS store swallows a
    # refused `security` write by design, and a file write is shadowed by an
    # environment variable, so only the read-back says this key will be used.
    env_var = CREDENTIALS[canonical].env_var
    store = get_credential_store()
    try:
        persisted = set_verified(store, canonical, key)
    except NotImplementedError:
        # No writable store at all (a bare read-only EnvCredentialStore). This
        # should not happen now the fallback persists to a file, but keep a
        # last-resort manual path rather than losing the validated key silently.
        console.print()
        _say(MessageKind.WARNING, "No writable credential store available.")
        from rich.markup import escape

        from bristlenose.credentials import user_config_env_path

        # A bare KEY=value line, not an `export`/`setx` command: a .env file takes
        # neither, and `setx` would write the key into the Windows registry.
        console.print(f"Add this line to {escape(display_path(user_config_env_path()))}:")
        console.print()
        console.print(f"  BRISTLENOSE_{env_var}={key}", markup=False, soft_wrap=True)
        console.print()
        console.print("[dim](The key is not stored anywhere — save it yourself)[/dim]")
        raise typer.Exit(0) from None

    if not persisted:
        _say(
            MessageKind.ERROR,
            f"Not saved — the key did not read back from {get_credential_store_label()}.",
        )
        console.print(
            "Either the write was refused, or an environment variable "
            f"(BRISTLENOSE_{env_var} or {env_var}) is shadowing the stored key.",
            markup=False,
        )
        raise typer.Exit(1)

    # The name Keychain Access (or Seahorse) shows — from the same table the
    # store wrote it under, not re-derived from the product name. This line
    # said "Bristlenose Claude API Key" for an item called "Bristlenose
    # Anthropic API Key" from the product-naming change until 4 Sep 2026.
    service_name = credential_service_name(canonical)
    if isinstance(store, FileCredentialStore):
        # Persisted to the config .env — name the file so it's not a black box.
        from rich.markup import escape

        _say(MessageKind.SUCCESS, f"Saved to {escape(display_path(store.path))}")
    elif not isinstance(store, EnvCredentialStore):
        store_label = get_credential_store_label()
        _say(MessageKind.SUCCESS, f'Stored in {store_label} as "{service_name}"')

    # Azure needs additional config beyond the API key
    if canonical == "azure":
        console.print()
        console.print("[dim]Azure OpenAI also needs endpoint and deployment name.[/dim]")
        console.print("[dim]Add to .env or environment:[/dim]")
        console.print()
        console.print("  BRISTLENOSE_AZURE_ENDPOINT=https://your-resource.openai.azure.com/")
        console.print("  BRISTLENOSE_AZURE_DEPLOYMENT=your-deployment-name")

    console.print()
    if canonical == "miro":
        # The panel shipped; this line said it had not, for long enough to be
        # logged twice as a known discrepancy and fixed neither time. It told a
        # researcher who had just saved a token that the thing they saved it
        # for did not exist — the one moment they are certain to read it.
        #
        # Scoped to the browser deliberately: `AppLayout` renders the NavBar
        # (and so Send to Miro) only when NOT embedded, so the Mac app has no
        # route to this panel and naming one would repeat the defect inverted.
        console.print(
            "Miro access token saved. Open a report with "
            "[bold]bristlenose serve[/bold] and choose [bold]Send to Miro[/bold] "
            "in the report toolbar."
        )
    else:
        _set_current_provider(canonical)
        console.print("You can now run: [bold]bristlenose run interviews[/bold]")


@app.command()
def doctor(
    self_test: Annotated[
        bool,
        typer.Option(
            "--self-test",
            help="Run bundle-integrity checks only (for build-all.sh pre-archive).",
        ),
    ] = False,
    fetch: Annotated[
        bool,
        typer.Option(
            "--fetch",
            help=(
                f"Pre-download the Whisper transcription model "
                f"({WHISPER_SIZE_HUMAN}), and the voice model (40 MB) when the "
                "voice extra is installed, so a run works offline or with --no-fetch."
            ),
        ),
    ] = False,
    progress_lines: Annotated[
        bool,
        typer.Option(
            "--progress-lines",
            hidden=True,
            help="With --fetch: print machine-readable @download lines (the Mac app).",
        ),
    ] = False,
    whisper_status: Annotated[
        bool,
        typer.Option(
            "--whisper-status",
            hidden=True,
            help="Print '@whisper-status <cached|partial|missing> <repo>' and exit (the Mac app).",
        ),
    ] = False,
    mlx_probe: Annotated[
        bool,
        typer.Option(
            "--mlx-probe",
            hidden=True,
            help="Start MLX and run one tiny operation, then exit 0. Asked of a child "
            "process by the transcription check: where MLX cannot start, this one dies.",
        ),
    ] = False,
) -> None:
    """Check dependencies, API keys, and system configuration.

    With --self-test, runs only the bundle-integrity checks — asserts every
    runtime-data file the code will look for (React SPA, codebook YAMLs,
    LLM prompts, locales, theme, Alembic) is present and non-trivial.
    Exits 1 when any check fails (warnings and notes exit 0). --self-test
    exits non-zero on any failure too, and is used by desktop/scripts/build-all.sh
    step 7a to catch BUG-3/4/5-class packaging bugs at build time.
    """
    if mlx_probe:
        # Deliberately an import and a kernel launch, in a process nobody else depends on:
        # a Mac that cannot create the Metal device aborts here (SIGTRAP), not in a run.
        import mlx.core as mx

        mx.eval(mx.arange(4) + 1)
        typer.echo("@mlx-probe ok")
        return
    if whisper_status:
        # The one answer to "is Whisper on disk" (docs/design-apple-first-
        # transcription.md §3 D): the Mac app asks this rather than computing
        # the Hugging Face cache path itself, and gets the preflight's own probe,
        # which checks the weights and not just config.json.
        from bristlenose.preflight.whisper import whisper_status_line
        typer.echo(whisper_status_line(load_settings()))
        return
    if fetch and progress_lines:
        # The Mac app's download job: the Whisper model only, as @download lines
        # (preflight/whisper.py). The voice model is fetched on first use.
        from bristlenose.preflight.whisper import fetch_with_progress_lines
        from bristlenose.utils.package_install import PackageInstallError
        if os.environ.get("_BRISTLENOSE_HOSTED_BY_DESKTOP") == "1":
            # A download the app quit on must not go on in the background and
            # race the next launch's restart (two fetchers of one repo).
            from bristlenose.server.lifecycle import install_parent_death_watcher
            install_parent_death_watcher()
        try:
            fetch_with_progress_lines(load_settings())
        except (PreflightAbortedError, PackageInstallError) as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(2) from exc
        return
    if fetch:
        from bristlenose.preflight.whisper import preflight_whisper
        settings = load_settings()
        try:
            preflight_whisper(
                settings=settings, console=console, status=None, allow_fetch=True,
            )
        except PreflightAbortedError as exc:
            _say(MessageKind.ERROR, str(exc))
            raise typer.Exit(2) from exc
        from rich.markup import escape

        from bristlenose.stages.s05b_voice import (
            cached_voice_model,
            resolve_voice_model,
            voice_runtime_available,
        )
        if settings.voice_pass and voice_runtime_available():
            if cached_voice_model() is None:
                console.print("Fetching the voice model (40 MB)…")
            model, why = resolve_voice_model(allow_fetch=True)
            if model is None:
                console.print(f"[yellow]Voice model: {escape(why)}[/yellow]")
                raise typer.Exit(1)
            console.print(f"Voice model ready: {escape(str(model))}")
        return

    if self_test:
        from bristlenose.doctor import run_bundle_integrity
        report = run_bundle_integrity()
        _format_doctor_table(report)
        if report.has_failures:
            console.print("\n[bold red]Bundle integrity: FAIL[/bold red]")
            console.print(
                "One or more runtime-data dirs are missing or truncated. "
                "This build is NOT shippable. "
                "Check `desktop/bristlenose-sidecar.spec` `datas`, then "
                "rebuild via `desktop/scripts/build-sidecar.sh`."
            )
            import sys
            sys.exit(1)
        console.print("\n[dim green]Bundle integrity: OK[/dim green]\n")
        return

    from bristlenose.doctor import run_all

    settings = load_settings()

    console.print(f"\nbristlenose {__version__}\n")

    report = run_all(settings)
    _format_doctor_table(report)
    mlx_handled = _maybe_offer_mlx_install(report)

    if not report.has_failures and not report.has_warnings:
        console.print("\n[dim green]All clear.[/dim green]")
    else:
        skip = {"mlx_not_installed"} if mlx_handled else None
        _print_doctor_fixes(report, skip_keys=skip)

    # Always update sentinel on explicit doctor
    _write_doctor_sentinel()
    console.print()

    # A failed check is a non-zero exit, so a script or CI step can rely on it.
    # Warnings and notes are advice and stay 0. (Until 9 Oct 2026 doctor exited
    # 0 whatever it found, and `bristlenose doctor || true` checked nothing.)
    if report.has_failures:
        raise typer.Exit(1)


@app.command()
def codebooks() -> None:
    """List available codebook frameworks for AutoCode."""
    from rich.markup import escape

    from bristlenose.server.codebook import list_available_templates

    enabled = list_available_templates()

    console.print()
    for t in enabled:
        author_part = f" — {escape(t.author)}" if t.author else ""
        console.print(f"  [bold]{escape(t.id)}[/bold]  {escape(t.title)}{author_part}")
        if t.description:
            console.print(f"    [dim]{escape(t.description)}[/dim]")
    console.print()
    console.print(
        f"  [dim]{count_noun(len(enabled), 'codebook')} available. "
        f"Use [bold]--codebook=<id>[/bold] with [bold]run[/bold] or [bold]analyze[/bold].[/dim]"
    )
    console.print()


@app.command(name="help")
def help_cmd(
    topic: Annotated[
        str | None,
        typer.Argument(help="Topic: commands, config, workflows, or a command name."),
    ] = None,
) -> None:
    """Show detailed help on commands, configuration, and common workflows."""
    if topic is None:
        _help_overview()
    elif topic == "commands":
        _help_commands()
    elif topic == "config":
        _help_config()
    elif topic == "workflows":
        _help_workflows()
    elif topic in (
        "run", "transcribe", "analyze", "analyse", "render", "doctor", "help",
        "serve", "status", "use", "configure", "codebooks", "pipeline", "delete-session",
    ):
        import subprocess
        import sys

        subprocess.run([sys.argv[0], topic, "--help"])
    else:
        _say(MessageKind.ERROR, f"Unknown topic: {topic}")
        console.print("Try: bristlenose help commands | config | workflows")
        raise typer.Exit(1)


def _help_overview() -> None:
    console.print(f"\n[bold]bristlenose[/bold] {__version__}")
    console.print("User-research transcription and quote extraction engine.\n")
    console.print("[bold]Commands[/bold]")
    console.print("  run               Full pipeline: transcribe → analyse → render")
    console.print("  transcribe        Transcription only, no LLM calls")
    console.print("  analyze           LLM analysis on existing transcripts")
    console.print("  serve             Serve a previous report, no analysis")
    console.print("  status            Show what a project has done so far (read-only)")
    console.print("  delete-session    Delete one session; its files go to the Trash")
    console.print("  use               Choose which AI provider runs the analysis")
    console.print("  configure         Store an API key and make that provider current")
    console.print("  doctor            Check dependencies and configuration")
    console.print("  codebooks         List the codebook frameworks AutoCode can use")
    console.print("  pipeline          Show which model runs each pipeline stage")
    console.print("  help              This help (try: help commands, help config, help workflows)")
    console.print()
    console.print("[bold]Quick start[/bold]")
    console.print("  bristlenose ./interviews/ -o ./results/")
    console.print()
    console.print("[bold]More info[/bold]")
    console.print("  bristlenose help commands     All commands and their options")
    console.print("  bristlenose help config       Environment variables and config files")
    console.print("  bristlenose help workflows    Common usage patterns")
    console.print("  bristlenose <command> --help  Detailed options for a command")
    console.print()
    console.print("[dim]By Martin Storey · https://github.com/cassiocassio/bristlenose[/dim]")


def _help_commands() -> None:
    console.print("\n[bold]Commands[/bold]\n")
    console.print("[bold]bristlenose run[/bold] <input-dir> \\[options]")
    console.print("  Full pipeline. Transcribes recordings, extracts and enriches quotes")
    console.print("  via LLM, groups by screen and theme, renders HTML + Markdown reports.")
    console.print("  -o, --output DIR         Output directory (default:")
    console.print("                           <input-dir>/bristlenose-output)")
    console.print("  -p, --project NAME       Name or rename the project (later runs keep it)")
    console.print("  -b, --whisper-backend    auto | mlx | faster-whisper")
    console.print("  -w, --whisper-model      tiny | base | small | medium | large-v3 | large-v3-turbo")
    console.print("  -l, --llm               claude | chatgpt | azure | gemini | local | any-llm")
    console.print("  --redact-pii            Redact personally identifying information")
    console.print("  --retain-pii            Retain PII in transcripts (default)")
    console.print("  --clean                 Start afresh. The previous report is replaced once")
    console.print("                          the fresh analysis has produced a session.")
    console.print("  -y, --yes               With --clean, don't ask before discarding stars,")
    console.print("                          tags and edits.")
    console.print("  -v, --verbose           Verbose logging")
    console.print()
    console.print("[bold]bristlenose transcribe[/bold] <input-dir> \\[options]")
    console.print("  Transcription only. No LLM calls, no API key needed.")
    console.print("  Produces raw transcripts in bristlenose-output/transcripts-raw/.")
    console.print("  -o, --output DIR         Output directory")
    console.print("  -w, --whisper-model      Whisper model size")
    console.print("  -v, --verbose           Verbose logging")
    console.print()
    console.print("[bold]bristlenose analyze[/bold] <transcripts-dir> \\[options]")
    console.print("  LLM analysis on existing .txt transcripts. Skips transcription.")
    console.print("  -o, --output DIR         Output directory")
    console.print("  -p, --project NAME       Name or rename the project")
    console.print("  -l, --llm               LLM provider")
    console.print("  -v, --verbose           Verbose logging")
    console.print()
    console.print("[bold]bristlenose serve[/bold] [<project-dir>] \\[options]")
    console.print("  Serve a previous report. No analysis, no LLM calls.")
    console.print("  -p, --port PORT          Port to serve on")
    console.print("  --no-open                Don't open the browser (Linux never opens it)")
    console.print()
    console.print("[bold]bristlenose status[/bold] <project-dir>")
    console.print("  Show which stages a project has finished. Read-only, no LLM calls.")
    console.print("  -v, --verbose           Per-session detail")
    console.print()
    console.print("[bold]bristlenose delete-session[/bold] <project-dir> <session>")
    console.print("  Delete one session (its number, 3, or id, s3) from the study: its transcript,")
    console.print("  quotes and your work on it. Its files go to the Trash. Asks first.")
    console.print("  -y, --yes               Don't ask")
    console.print()
    console.print("[bold]bristlenose codebooks[/bold]")
    console.print("  List the codebook frameworks available to AutoCode (--codebook=<id>).")
    console.print()
    console.print("[bold]bristlenose pipeline[/bold]")
    console.print("  Show which model runs each pipeline stage. Read-only.")
    console.print()
    console.print("[bold]bristlenose configure[/bold] <provider>")
    console.print("  Store an API key and make that provider current.")
    console.print("  claude | chatgpt | gemini | azure | local | any-llm | miro")
    console.print()
    console.print("[bold]bristlenose use[/bold] <provider>")
    console.print("  Switch the current analysis provider. Keys stay stored.")
    console.print("  claude | chatgpt | gemini | azure | local | any-llm | provider:model")
    console.print()
    console.print("[bold]bristlenose doctor[/bold]")
    console.print("  Check dependencies, API keys, and system configuration.")
    console.print("  Runs automatically on first use; re-run anytime to diagnose issues.")
    console.print()


def _help_config() -> None:
    console.print("\n[bold]Configuration[/bold]\n")
    console.print("Settings are loaded in order (last wins):")
    console.print("  1. Defaults")
    console.print("  2. .env file (searched upward from CWD)")
    console.print("  3. Environment variables (prefix BRISTLENOSE_)")
    console.print("  4. CLI flags")
    console.print()
    console.print("[bold]Environment variables[/bold]\n")
    console.print("  [bold]API keys[/bold] (you only need one)")
    console.print("  BRISTLENOSE_ANTHROPIC_API_KEY    Claude API key (from platform.claude.com)")
    console.print("  BRISTLENOSE_OPENAI_API_KEY       ChatGPT API key (from platform.openai.com)")
    console.print("  BRISTLENOSE_AZURE_API_KEY        Azure OpenAI API key (from Azure portal)")
    console.print("  BRISTLENOSE_AZURE_ENDPOINT       Azure OpenAI endpoint URL")
    console.print("  BRISTLENOSE_AZURE_DEPLOYMENT     Azure OpenAI deployment name")
    console.print("  BRISTLENOSE_GOOGLE_API_KEY       Gemini API key (from aistudio.google.com)")
    console.print()
    console.print("  [bold]LLM[/bold]")
    console.print("  BRISTLENOSE_LLM_PROVIDER         claude | chatgpt | azure | gemini | local | any-llm")
    console.print("  BRISTLENOSE_ANYLLM_MODEL         any-llm's model, as provider:model", markup=False)
    console.print("  BRISTLENOSE_LLM_MODEL            Model name (default: the provider's recommended model)")
    console.print("  BRISTLENOSE_LLM_MAX_TOKENS       Max response tokens (default: 64000)")
    console.print("  BRISTLENOSE_LLM_TEMPERATURE      Temperature (default: 0.1)")
    console.print("  BRISTLENOSE_LLM_CONCURRENCY      Parallel LLM calls (default: 3)")
    console.print()
    console.print("  [bold]Transcription[/bold]")
    console.print("  BRISTLENOSE_WHISPER_BACKEND      auto | mlx | faster-whisper")
    console.print("  BRISTLENOSE_WHISPER_MODEL         Model size (default: large-v3-turbo)")
    console.print("  BRISTLENOSE_WHISPER_LANGUAGE      Language code, or auto to detect (default: auto)")
    console.print("  BRISTLENOSE_WHISPER_DEVICE        cpu | cuda | auto (faster-whisper only)")
    console.print("  BRISTLENOSE_WHISPER_COMPUTE_TYPE  int8 | float16 | float32")
    console.print()
    console.print("  [bold]PII[/bold]")
    console.print("  BRISTLENOSE_PII_ENABLED           true | false (default: false)")
    console.print("  BRISTLENOSE_PII_LLM_PASS          Extra LLM PII pass (default: false)")
    console.print("  BRISTLENOSE_PII_CUSTOM_NAMES      Comma-separated names to redact")
    console.print()
    console.print("  [bold]Pipeline[/bold]")
    console.print("  BRISTLENOSE_MIN_QUOTE_WORDS       Minimum words per quote (default: 5)")
    console.print("  BRISTLENOSE_MERGE_SPEAKER_GAP_SECONDS  Speaker merge gap (default: 2.0)")
    console.print()
    console.print("See .env.example in the repository for a template.")
    console.print()


def _help_workflows() -> None:
    console.print("\n[bold]Common workflows[/bold]\n")
    console.print("[bold]1. Full run[/bold] (most common)")
    console.print("   bristlenose ./interviews/ -o ./results/ -p 'Q1 Study'")
    console.print("   → transcribe → analyse → render")
    console.print()
    console.print("[bold]2. Transcribe first, analyse later[/bold]")
    console.print("   bristlenose transcribe ./interviews/ -o ./results/")
    console.print("   # review transcripts-raw/, then:")
    console.print("   bristlenose analyze ./results/transcripts-raw/ -o ./results/")
    console.print()
    console.print("[bold]3. Use ChatGPT instead of Claude[/bold]")
    console.print("   bristlenose ./interviews/ --llm chatgpt")
    console.print()
    console.print("[bold]4. Smaller Whisper model (faster, less accurate)[/bold]")
    console.print("   bristlenose ./interviews/ -w small")
    console.print()
    console.print("[bold]5. Redact PII from transcripts[/bold]")
    console.print("   bristlenose ./interviews/ --redact-pii")
    console.print()
    console.print("[bold]6. Check your setup[/bold]")
    console.print("   bristlenose doctor")
    console.print()
    console.print("[bold]Input files[/bold]")
    console.print("  Audio: .wav .mp3 .m4a .flac .ogg .wma .aac .aiff .aif .caf")
    console.print("  Video: .mp4 .m4v .mov .avi .mkv .webm .wmv .asf .mts .m2ts")
    console.print("         .3gp .flv .mpg .mpeg")
    console.print("  Subtitles: .srt .vtt")
    console.print("  Transcripts: .docx (Teams exports)")
    console.print("  Files sharing a name stem are treated as one session.")
    console.print()


# `bristlenose pipeline` — read-only mixture-of-models view.
# The command body lives in bristlenose.pipeline.cli so the catalogue + render
# stay isolated from the 2k-line main CLI module.
from bristlenose.pipeline_view.cli import pipeline_command as _pipeline_command  # noqa: E402

app.command(name="pipeline")(_pipeline_command)
