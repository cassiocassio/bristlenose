"""Stage 7: PII detection and redaction using Presidio."""

from __future__ import annotations

import logging
import os
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path

from rich.console import Console
from rich.status import Status

from bristlenose.config import BristlenoseSettings
from bristlenose.i18n import t
from bristlenose.models import (
    FullTranscript,
    PiiCleanTranscript,
    TranscriptSegment,
    format_timecode,
)
from bristlenose.stages.s06_merge_transcript import _language_header
from bristlenose.utils.fs import open_private, write_owner_only_text
from bristlenose.utils.text import count_noun

logger = logging.getLogger(__name__)

# Presidio's bare ``AnalyzerEngine()`` defaults to ``en_core_web_lg``, so this
# constant was vestigial and named a model the analyzer never loaded — we
# fetched 12 MB of ``sm`` and then pulled 400 MB of ``lg`` implicitly
# (recorded in docs/design-redact-pii.md, 26 Jul 2026). It is now load-bearing:
# the engine below is bound to it explicitly, so fetched == used, always.
SPACY_MODEL = "en_core_web_lg"
SPACY_MODEL_SIZE_HUMAN = "~400 MB"

#: Points at the *loadable* model directory — the one holding ``config.cfg``.
#: Set by the macOS host once the weights are on disk, whoever fetched them:
#: Background Assets on TestFlight/App Store, a plain HTTPS download on the
#: Developer-ID ``.dmg``. Mirrors ``BRISTLENOSE_WHISPER_MODEL_DIR``; the CLI
#: leaves it unset and resolves by name.
PII_MODEL_DIR_ENV = "BRISTLENOSE_PII_MODEL_DIR"

# The snap and the RPM install into a read-only prefix, so `spacy download`
# cannot put the model there (it pulled all 400 MB, then died on EROFS or
# EACCES — reproduced on 0.36.0). On those channels the model is fetched as the
# same wheel `spacy download` would install, verified against this pin, and its
# inner model directory unpacked into the user's model cache. The pin must move
# with the spaCy minor: en_core_web_lg 3.8.x loads on spaCy 3.8. Gated by
# test_pinned_model_matches_the_installed_spacy_minor, since spaCy is unpinned.
SPACY_MODEL_VERSION = "3.8.0"
_SPACY_MODEL_WHEEL_URL = (
    "https://github.com/explosion/spacy-models/releases/download/"
    f"{SPACY_MODEL}-{SPACY_MODEL_VERSION}/{SPACY_MODEL}-{SPACY_MODEL_VERSION}-py3-none-any.whl"
)
_SPACY_MODEL_WHEEL_SHA256 = "293e9547a655b25499198ab15a525b05b9407a75f10255e405e8c3854329ab63"
_SPACY_MODEL_WHEEL_BYTES = 400_658_291
#: Installs whose prefix cannot take a `spacy download`.
_READ_ONLY_INSTALLS = frozenset({"snap", "rpm"})


def spacy_model_cache_path() -> Path:
    """Where a fetched model directory lives: the one holding ``config.cfg``."""
    from bristlenose.utils.model_cache import model_cache_dir

    return model_cache_dir() / f"{SPACY_MODEL}-{SPACY_MODEL_VERSION}"


def _is_model_dir(path: Path) -> bool:
    # Both files, in spaCy's own order — see resolve_spacy_model.
    return all((path / f).is_file() for f in ("meta.json", "config.cfg"))


def cached_spacy_model() -> Path | None:
    """The fetched model directory, or ``None``. Never raises.

    Only a fully unpacked directory is ever renamed into place, so presence is
    the whole check; the wheel's hash was verified before unpacking.
    """
    try:
        path = spacy_model_cache_path()
        return path if _is_model_dir(path) else None
    except OSError:
        return None


def spacy_model_needs_user_cache() -> bool:
    """True where the model must be fetched into the user cache, not installed.

    Two kinds of install cannot take a ``spacy download``: a read-only package
    (snap, RPM), and an environment with no pip in it, which is what
    ``uv tool install`` builds. There spaCy falls back to ``uv pip install``,
    and that targets whatever virtualenv the working folder sits in, not this
    one: it fails with "No virtual environment found", or puts 400 MB into an
    unrelated ``.venv`` above the project folder. The frozen builds keep their
    own answers (the Mac app ships the model; the winget build says PII isn't
    in it), so they are left out here.
    """
    from bristlenose.doctor_fixes import detect_install_method
    from bristlenose.utils.install_channel import pip_available
    from bristlenose.utils.package_install import _is_frozen_sidecar

    if detect_install_method() in _READ_ONLY_INSTALLS:
        return True
    return not _is_frozen_sidecar() and not pip_available()


def fetch_spacy_model(
    *,
    timeout: float = 60.0,
    deadline: float = 3600.0,
    on_progress: Callable[[int, int], None] | None = None,
) -> Path:
    """Download the model wheel, verify it, unpack its model directory, return it.

    Streams the wheel into a uniquely named part file beside the destination,
    hashing as it writes, and refuses on any size or hash mismatch. Only the
    inner ``<model>/<model>-<version>/`` directory is unpacked — pure data, no
    Python — into a temporary directory renamed into place at the end, so an
    interrupted fetch is never where :func:`cached_spacy_model` would find it.
    The wheel is deleted afterwards. ``timeout`` is per socket read;
    ``deadline`` bounds the download. Raises on any failure.
    """
    import hashlib
    import shutil
    import tempfile
    import urllib.request
    import zipfile

    from bristlenose.utils.tls import https_context

    dest = spacy_model_cache_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    # A killed fetch leaves its uniquely named leftovers; clear old ones, which
    # at 400 MB (wheel) and 445 MB (unpacked) must not pile up.
    for stale in dest.parent.glob(dest.name + ".*.part"):
        try:
            if time.time() - stale.stat().st_mtime > 3600:
                shutil.rmtree(stale) if stale.is_dir() else stale.unlink()
        except OSError:
            pass

    fd, wheel_name = tempfile.mkstemp(dir=dest.parent, prefix=dest.name + ".", suffix=".part")
    wheel = Path(wheel_name)
    unpack = Path(tempfile.mkdtemp(dir=dest.parent, prefix=dest.name + ".", suffix=".part"))
    try:
        h = hashlib.sha256()
        size = 0
        started = time.monotonic()
        with urllib.request.urlopen(
            _SPACY_MODEL_WHEEL_URL, timeout=timeout, context=https_context()
        ) as resp, os.fdopen(fd, "wb") as out:
            if not resp.geturl().startswith("https://"):
                raise ValueError(f"PII model download left https: {resp.geturl()}")
            while chunk := resp.read(1 << 20):
                size += len(chunk)
                if size > _SPACY_MODEL_WHEEL_BYTES:
                    raise ValueError("PII model download is larger than expected")
                if time.monotonic() - started > deadline:
                    raise TimeoutError(f"PII model download took over {deadline:.0f} s")
                h.update(chunk)
                out.write(chunk)
                if on_progress is not None:
                    on_progress(size, _SPACY_MODEL_WHEEL_BYTES)
        if size != _SPACY_MODEL_WHEEL_BYTES or h.hexdigest() != _SPACY_MODEL_WHEEL_SHA256:
            raise ValueError(
                f"PII model hash mismatch: expected {_SPACY_MODEL_WHEEL_SHA256[:12]}…, "
                f"got {h.hexdigest()[:12]}… ({size} bytes)"
            )

        prefix = f"{SPACY_MODEL}/{dest.name}/"
        with zipfile.ZipFile(wheel) as zf:
            members = [m for m in zf.infolist() if m.filename.startswith(prefix)]
            for m in members:
                rel = Path(m.filename[len(prefix):])
                if not rel.parts or rel.is_absolute() or ".." in rel.parts:
                    continue
                target = unpack / rel
                if m.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(m) as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
        if not _is_model_dir(unpack):
            raise ValueError(f"PII model wheel holds no {prefix} model directory")
        wheel.unlink()
        if _is_model_dir(dest):
            # A concurrent fetch finished first. Keep its copy (a run may be
            # loading it); ours is discarded below.
            return dest
        if dest.exists():  # a damaged copy in the way
            shutil.rmtree(dest)
        unpack.replace(dest)
    finally:
        if wheel.exists():
            wheel.unlink()
        if unpack.exists():
            shutil.rmtree(unpack, ignore_errors=True)
    logger.info("PII model fetched to %s", dest)
    return dest


def resolve_spacy_model() -> str:
    """The model identifier both spaCy and Presidio must load — name or path.

    **Why one function and not two literals.** Presidio's engine builder does
    ``if not (spacy.util.is_package(name) or Path(name).exists()): spacy.cli.download(name)``
    — so handing it a *name* it cannot resolve makes it shell out to
    ``pip install`` from GitHub. Inside a sandboxed App Store binary that is a
    §2.5.2 violation and an ugly failure; handing it an absolute **path** makes
    ``Path(...).exists()`` true and the download branch unreachable. Every call
    site therefore resolves through here, and there is exactly one of them.

    Order: the override, then a model fetched into the user cache (the snap's
    and the RPM's route, :func:`fetch_spacy_model`), then the package name.

    Raises:
        ValueError: when the override is set but does not name a loadable model
            directory. Deliberately fail-loud rather than falling back to the
            name — the fallback is the ``pip install`` above.
    """
    override = os.environ.get(PII_MODEL_DIR_ENV, "").strip()
    if not override:
        cached = cached_spacy_model()
        return str(cached.absolute()) if cached is not None else SPACY_MODEL

    path = Path(override).expanduser()
    # Both files, in spaCy's own order: `load_model_from_path` calls
    # `get_model_meta` (meta.json) *before* reading config.cfg, so checking
    # only config.cfg lets a directory through that then dies inside spaCy
    # with an opaque `E053: Could not read meta.json` — the exact failure this
    # message exists to replace.
    if not all((path / f).is_file() for f in ("meta.json", "config.cfg")):
        raise ValueError(
            f"{PII_MODEL_DIR_ENV} is set to {path} but that is not a loadable "
            "spaCy model directory (needs meta.json and config.cfg). Point it at "
            "the directory "
            "holding config.cfg — for en_core_web_lg that is the inner "
            "en_core_web_lg-<version>/ directory, which contains no Python at "
            "all and is what makes the downloaded pack pure data."
        )
    return str(path.absolute())
# Public: doctor probes and recommends this same model. It lived in five
# doctor sites and three doctor_fixes sites as the literal "en_core_web_sm"
# while the pipeline loaded lg, so `doctor` could call the stack healthy on
# a machine that would then pull 400 MB mid-run — and, after the model was
# reconciled, could fail preflight on a machine that was actually correct.


def _ensure_spacy_model(
    *, allow_fetch: bool = True, status: Status | None = None
) -> None:
    """Probe spaCy for :data:`SPACY_MODEL`; lazily download it on first run.

    The model is ~400 MB. This docstring used to reason about 12 MB and pick the
    one-line inline treatment on that basis — the wrong model and so the wrong
    UX tier, since the design doc's "fetch UX should scale with fetch size" rule
    puts anything over 50 MB behind the framed banner used for Whisper. The
    string now states the real size. The larger treatment landed the same day
    (8d6d9841, "pii: the first-run model fetch gets the terminal to itself"):
    the status steps aside and the fetch prints on its own lines, as Whisper's
    does; the snap/RPM user-cache fetch has its own progress bar.

    On success the function returns, and :func:`_build_engines` binds the
    analyzer to this same model — so what is fetched is what is used.

    Args:
        allow_fetch: ``False`` under ``--no-fetch``. The flag means "do not
            reach the network", and a silent 425 MB download is the largest
            possible way to disobey it. Refuse instead.
        status: the run's Rich spinner, stopped for the duration of the
            download so the downloader's own output is not fought over. See
            the comment at the call site.

    Raises:
        PackageInstallError: when the model is absent and ``allow_fetch`` is
            ``False``. Deliberately this type rather than a bespoke one: it is
            literally a refused install, ``categorise_exception`` already maps
            it to ``MISSING_DEP``, and stage 7's handler in ``pipeline.py``
            turns that into a clean abandon with a privacy-safe Cause.
        Whatever :func:`ensure_spacy_model` raises (network failure, frozen
            sidecar). Caller surfaces the error.
    """
    import spacy

    from bristlenose.utils.package_install import (
        _is_frozen_sidecar,
        ensure_spacy_model,
    )

    model = resolve_spacy_model()

    # A path means the weights are already on disk: placed by the host (BA, or
    # the .dmg's own download), or fetched earlier into the user cache on a
    # read-only package. There is nothing to fetch and nothing to ask the
    # network for — and on the frozen sidecar `ensure_spacy_model` would raise
    # anyway.
    if model != SPACY_MODEL:
        spacy.load(model)
        return

    try:
        spacy.load(model)
        return
    except OSError:
        pass

    if not allow_fetch:
        from bristlenose.utils.package_install import PackageInstallError

        raise PackageInstallError(t("preflight.pii.aborted_no_fetch", model=model))

    if spacy_model_needs_user_cache():
        _fetch_into_user_cache(status=status)
        return

    # Inside the desktop sidecar nothing will be downloaded: `ensure_spacy_model`
    # refuses at once with `FrozenSidecarError`. Announcing a 425 MB download
    # that never starts is worse than silence — and this line reaches the
    # host's diagnostic buffer, so it would arrive in "Copy error details" as
    # a claim about what the app was doing. Let the refusal speak for itself.
    if _is_frozen_sidecar():
        ensure_spacy_model(model)
        return

    from bristlenose.ui_kinds import MessageKind, cli_prefix

    # Per-call Console: terminal width is detected at call time so the desktop
    # sidecar's stdout piping isn't frozen at module-import time (avoiding the
    # gotcha where a sandboxed run inherits an 80-wide assumption made before
    # the host wired up its pipes).
    console = Console(width=min(80, Console().width))

    # Framed and stepped-aside rather than inline. Two reasons, and only the
    # first is the house ">50 MB gets the framed banner" rule.
    #
    # The second is a real output defect. `ensure_spacy_model` runs
    # `subprocess.run([... spacy download ...], check=True)` with **no
    # capture**, so pip writes its 425 MB of progress straight to this stdout —
    # while `Pipeline.run` holds a `console.status` spinner open across the
    # whole run, repainting the same lines. With `end=""` our own line was the
    # first casualty ("…one-off)...Collecting en-core-web-lg") and the ✓ was
    # orphaned after pip's last line. Whisper hit this first and answered it the
    # same way — `preflight/whisper.py`, "step aside, let HF Hub print
    # natively".
    console.print()
    console.print("  " + t("preflight.pii.downloading"))
    console.print()

    if status is not None:
        status.stop()
    t0 = time.perf_counter()
    try:
        ensure_spacy_model(model)
    except Exception:
        console.print(f"  {cli_prefix(MessageKind.ERROR)} {model}")
        raise
    finally:
        if status is not None:
            status.start()
    elapsed = time.perf_counter() - t0
    console.print(f"  {cli_prefix(MessageKind.SUCCESS)} {model} [{elapsed:.0f}s]")
    console.print()

    # Re-load to confirm Presidio's later spacy.load() will succeed (finding 23).
    spacy.load(model)

def _fetch_into_user_cache(*, status: Status | None) -> None:
    """The user-cache arm of :func:`_ensure_spacy_model` (read-only or pip-less), with a progress bar.

    ``fetch_spacy_model`` downloads in-process, so unlike pip it prints nothing
    of its own; 400 MB in silence reads as a hang.
    """
    from rich.progress import (
        BarColumn,
        DownloadColumn,
        Progress,
        TimeRemainingColumn,
        TransferSpeedColumn,
    )

    from bristlenose.ui_kinds import MessageKind, cli_prefix

    console = Console(width=min(80, Console().width))
    console.print()
    console.print("  " + t("preflight.pii.downloading"))
    console.print()
    if status is not None:
        status.stop()
    t0 = time.perf_counter()
    try:
        with Progress(
            BarColumn(), DownloadColumn(), TransferSpeedColumn(), TimeRemainingColumn(),
            console=console, transient=True,
        ) as progress:
            task = progress.add_task("", total=_SPACY_MODEL_WHEEL_BYTES)
            path = fetch_spacy_model(
                on_progress=lambda done, _total: progress.update(task, completed=done)
            )
    except Exception:
        console.print(f"  {cli_prefix(MessageKind.ERROR)} {SPACY_MODEL}")
        raise
    finally:
        if status is not None:
            status.start()
    elapsed = time.perf_counter() - t0
    console.print(f"  {cli_prefix(MessageKind.SUCCESS)} {SPACY_MODEL} [{elapsed:.0f}s]")
    console.print()

    import spacy

    spacy.load(str(path))  # confirm Presidio's later load will succeed


# Pattern-matched entities: high-precision by construction, so they take a
# lower score floor than the statistical PERSON recogniser. See `_redact_text`.
# DATE_TIME is deliberately NOT here — it is context-sensitive and firing on
# every "last Tuesday" would be exactly the data destruction the LOCATION note
# below describes.
_STRUCTURED_ENTITY_FLOOR = 0.40
_STRUCTURED_ENTITIES = frozenset({
    "PHONE_NUMBER",
    "EMAIL_ADDRESS",
    "CREDIT_CARD",
    "IBAN_CODE",
    "IP_ADDRESS",
    "UK_NHS",
    "US_SSN",
    "US_BANK_NUMBER",
    "US_PASSPORT",
    "US_DRIVER_LICENSE",
})

def analysis_floor(configured: float) -> float:
    """The lowest bar any entity could want — what `analyze()` is handed.

    Analysing at the floor and filtering afterwards keeps this to one Presidio
    call while letting the two entity classes have different bars.
    """
    return min(configured, _STRUCTURED_ENTITY_FLOOR)


def score_bar(entity_type: str, configured: float) -> float:
    """The score *this* entity must reach to be redacted.

    Public and pure so the policy is testable without loading a 425 MB model:
    what it encodes is a privacy decision, and a decision nothing can assert
    cheaply is one that drifts.

    A structured entity's bar may only ever be *relaxed*, never raised — hence
    `min()` inside `analysis_floor`. Setting `pii_score_threshold` below the
    floor therefore lowers everything, so the knob keeps working in the
    direction a reader expects rather than inverting below 0.4.
    """
    if entity_type in _STRUCTURED_ENTITIES:
        return analysis_floor(configured)
    return configured


# Mapping from Presidio entity types to our redaction labels
_ENTITY_MAP: dict[str, str] = {
    "PERSON": "[NAME]",
    "PHONE_NUMBER": "[PHONE]",
    "EMAIL_ADDRESS": "[EMAIL]",
    # NOTE: We intentionally omit LOCATION. Presidio's LOCATION fires on any
    # named place (cities, shops, landmarks) which is almost never PII in
    # user-research transcripts and destroys valuable data ("the shop on
    # Oxford Street" → "the shop on [ADDRESS]"). The ADDRESS entity below catches structured
    # postal addresses, which *are* PII.
    "ADDRESS": "[ADDRESS]",
    "CREDIT_CARD": "[CARD]",
    "US_SSN": "[SSN]",
    "UK_NHS": "[NHS]",
    "US_DRIVER_LICENSE": "[ID]",
    "US_PASSPORT": "[ID]",
    "US_BANK_NUMBER": "[ACCOUNT]",
    "IBAN_CODE": "[IBAN]",
    "IP_ADDRESS": "[IP]",
    "URL": "[URL]",
    "DATE_TIME": "[DATE]",  # Only redact if it looks like a birthdate
}

# Entity types we always want to detect.
# LOCATION is deliberately excluded — it matches public places (shop names,
# city names, landmarks) which are research data, not PII. ADDRESS catches
# actual postal addresses.
_DEFAULT_ENTITIES = [
    "PERSON",
    "PHONE_NUMBER",
    "EMAIL_ADDRESS",
    "CREDIT_CARD",
    "US_SSN",
    "UK_NHS",
    "IBAN_CODE",
    "IP_ADDRESS",
]


# ---------------------------------------------------------------------------
# PII redaction detail — one per redacted entity
# ---------------------------------------------------------------------------

class PiiRedaction:
    """Record of a single PII entity that was redacted."""

    def __init__(
        self,
        entity_type: str,
        original_text: str,
        replacement: str,
        score: float,
        timecode: float,
    ) -> None:
        self.entity_type = entity_type
        self.original_text = original_text
        self.replacement = replacement
        self.score = score
        self.timecode = timecode

    def __repr__(self) -> str:
        # Do not include original_text — it contains PII that would leak into
        # logs and tracebacks.  Show length instead.
        return (
            f"PiiRedaction({self.entity_type}: "
            f"<{len(self.original_text)} chars> -> {self.replacement}, "
            f"score={self.score:.2f})"
        )


def remove_pii(
    transcripts: list[FullTranscript],
    settings: BristlenoseSettings,
    *,
    status: Status | None = None,
    on_progress: Callable[[int, int], None] | None = None,
) -> tuple[list[PiiCleanTranscript], list[PiiRedaction]]:
    """Remove PII from transcripts using Presidio.

    Args:
        transcripts: Raw transcripts with PII.
        settings: Application settings.
        status: The run's spinner, so the model-fetch banner can step aside.
        on_progress: Optional ``callback(current, total)`` fired after each
            transcript is redacted — the same shape and the same after-the-unit
            timing as ``transcribe_sessions``' own ``on_progress``, so the
            caller's handler is the sibling of ``_on_transcribe_progress``
            rather than a second convention. ``current`` is 1-based and counts
            transcripts *finished*, which is what "3 of 8" means to a reader.

    Returns:
        Tuple of (cleaned transcripts, all redactions across all sessions).
    """
    # Refuse configured-but-unimplemented fields rather than warning past them.
    #
    # Both stay deliberately unimplemented (D7, docs/design-redact-pii.md).
    # `pii_llm_pass` was the reserved stub for a regex + LLM-NER engine that
    # would have replaced Presidio; that approach was REJECTED on 12 Sep 2026
    # ("I'd rather deal with this as a packaging challenge than a start-again
    # DIY problem"), so the field is a stub with nothing left to graduate into.
    # `pii_custom_names` is a different question and still live: the per-project
    # allow-list is post-beta, see the same doc. The
    # defect was never that they do nothing; it was that they did nothing
    # *quietly*. A `warnings.warn` is shown once per location and is trivially
    # lost in a long run, so a researcher who listed the names they most wanted
    # gone got a run that reported redaction succeeded while those exact names
    # sat in `transcripts-cooked/` — fake success in a privacy guarantee, which
    # is the one place it cannot be tolerated. Fail closed: for a redaction
    # control, refusing to run is the only safe direction.
    unimplemented: list[str] = []
    if settings.pii_llm_pass:
        unimplemented.append(
            "pii_llm_pass — there is no LLM second pass; detection is Presidio-only"
        )
    if settings.pii_custom_names:
        unimplemented.append(
            f"pii_custom_names — the {count_noun(len(settings.pii_custom_names), 'name')} "
            "listed here would NOT be redacted"
        )
    if unimplemented:
        raise ValueError(
            "PII redaction was asked for settings it cannot honour:\n  - "
            + "\n  - ".join(unimplemented)
            + "\n\nUnset them to run with Presidio-only redaction, which is what "
            "the CLI ships today — see docs/design-redact-pii.md."
        )

    logger.info("Initialising Presidio (loads spaCy NLP model on first run)...")
    analyzer, anonymizer = _init_presidio(settings, status=status)

    clean_transcripts: list[PiiCleanTranscript] = []
    all_redactions: list[PiiRedaction] = []

    for transcript in transcripts:
        total_entities = 0
        clean_segments: list[TranscriptSegment] = []

        for seg in transcript.segments:
            clean_text, redactions = _redact_text(
                seg.text, seg.start_time, analyzer, anonymizer, settings
            )
            total_entities += len(redactions)
            all_redactions.extend(redactions)

            clean_seg = seg.model_copy()
            clean_seg.text = clean_text
            # Clear word-level data — it contains the original unredacted text
            clean_seg.words = []
            clean_segments.append(clean_seg)

        clean_transcript = PiiCleanTranscript(
            session_id=transcript.session_id,
            participant_id=transcript.participant_id,
            source_file=transcript.source_file,
            session_date=transcript.session_date,
            duration_seconds=transcript.duration_seconds,
            segments=clean_segments,
            pii_entities_found=total_entities,
            # The language rides along: the importer reads it from the cooked
            # header (it prefers cooked transcripts), and without it a
            # redacted project's clips are tagged with the app's language.
            detected_language=transcript.detected_language,
            pinned_language=transcript.pinned_language,
        )
        clean_transcripts.append(clean_transcript)

        logger.info(
            "%s: Removed %d PII entities",
            transcript.session_id,
            total_entities,
        )

        if on_progress is not None:
            on_progress(len(clean_transcripts), len(transcripts))

    return clean_transcripts, all_redactions


def write_cooked_transcripts(
    transcripts: list[PiiCleanTranscript],
    output_dir: Path,
) -> list[Path]:
    """Write PII-cleaned ('cooked') transcript text files.

    Format uses the markdown style template from
    :mod:`bristlenose.utils.markdown`.

    Args:
        transcripts: Cleaned transcripts.
        output_dir: Directory to write to.

    Returns:
        List of written file paths.
    """
    from bristlenose.utils.markdown import (
        REDACTED_SOURCE,
        format_cooked_segment_txt,
        format_transcript_header_txt,
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []

    for transcript in transcripts:
        # New naming: s1.txt (was s1_cooked.txt — directory name now indicates raw/cooked)
        filename = f"{transcript.session_id}.txt"
        path = output_dir / filename

        # The recording's filename is a meeting title, and a meeting title
        # names people. The redacted file does not carry it; the raw one does.
        header = format_transcript_header_txt(
            participant_id=transcript.session_id,
            source_file=REDACTED_SOURCE,
            session_date=transcript.session_date.isoformat(),
            duration=format_timecode(transcript.duration_seconds),
            label="Transcript (cooked)",
            extra_headers={
                "PII entities redacted": str(transcript.pii_entities_found),
                **(_language_header(transcript) or {}),
            },
        )

        lines: list[str] = [header, ""]

        for seg in transcript.segments:
            tc = format_timecode(seg.start_time)
            code = seg.speaker_code or transcript.participant_id
            lines.append(format_cooked_segment_txt(tc, code, seg.line_text))
            lines.append("")

        write_owner_only_text(path, "\n".join(lines))
        paths.append(path)
        logger.info("Wrote cooked transcript: %s", path)

    return paths


def write_cooked_transcripts_md(
    transcripts: list[PiiCleanTranscript],
    output_dir: Path,
) -> list[Path]:
    """Write PII-cleaned transcript Markdown files alongside the .txt files.

    The ``.md`` version provides a more readable format with bold
    participant code labels and structured metadata.  Files are named
    ``{session_id}.md`` and placed in ``transcripts-cooked/``.

    Args:
        transcripts: Cleaned transcripts.
        output_dir: Directory to write to.

    Returns:
        List of written file paths.
    """
    from bristlenose.utils.markdown import (
        REDACTED_SOURCE,
        format_cooked_segment_md,
        format_transcript_header_md,
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []

    for transcript in transcripts:
        # New naming: s1.md (was s1_cooked.md)
        filename = f"{transcript.session_id}.md"
        path = output_dir / filename

        header = format_transcript_header_md(
            participant_id=transcript.session_id,
            source_file=REDACTED_SOURCE,
            session_date=transcript.session_date.isoformat(),
            duration=format_timecode(transcript.duration_seconds),
            label="Transcript (cooked)",
            extra_headers={
                "PII entities redacted": str(transcript.pii_entities_found),
                **(_language_header(transcript) or {}),
            },
        )

        lines: list[str] = [header, ""]

        for seg in transcript.segments:
            tc = format_timecode(seg.start_time)
            code = seg.speaker_code or transcript.participant_id
            lines.append(format_cooked_segment_md(tc, code, seg.line_text))
            lines.append("")

        write_owner_only_text(path, "\n".join(lines))
        paths.append(path)
        logger.info("Wrote cooked transcript (md): %s", path)

    return paths


def _write_owner_only(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` readable by its owner only.

    The summary holds original personal data (a re-identification key). The mode passed to
    ``open_private`` applies only when the file is created, so an existing looser file is
    tightened explicitly.
    """
    fd = open_private(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(path, 0o600)


def write_pii_summary(
    redactions: list[PiiRedaction],
    output_dir: Path,
) -> Path | None:
    """Write a PII redaction summary report.

    Shows what was found, what it was replaced with, and where.
    This lets the user audit whether Presidio did a good job.

    Args:
        redactions: All redactions from the pipeline run.
        output_dir: Directory to write to.

    Returns:
        Path to the summary file, or None if no redactions.
    """
    # Write to .bristlenose/ hidden directory — the summary contains original
    # PII values for audit purposes and must not be shared with the output.
    internal_dir = output_dir / ".bristlenose"
    internal_dir.mkdir(parents=True, exist_ok=True)
    path = internal_dir / "pii_summary.txt"

    lines: list[str] = []
    lines.append("# CONFIDENTIAL — this file contains original personal data.")
    lines.append("# Do not share this file outside your research team.")
    lines.append("#")
    lines.append("# PII Redaction Summary")
    lines.append(f"# Total entities redacted: {len(redactions)}")
    lines.append("")

    if not redactions:
        lines.append("No PII entities were detected in any transcript.")
        _write_owner_only(path, "\n".join(lines))
        logger.info("Wrote PII summary (no redactions): %s", path)
        return path

    # Summary by type
    type_counts: Counter[str] = Counter()
    for r in redactions:
        type_counts[r.entity_type] += 1

    lines.append("## By entity type")
    lines.append("")
    for entity_type, count in type_counts.most_common():
        label = _ENTITY_MAP.get(entity_type, "[PII]")
        lines.append(f"  {entity_type:24s} {label:12s} x{count}")
    lines.append("")

    # Detailed list
    lines.append("## Detailed redactions")
    lines.append("")
    lines.append(f"  {'Timecode':<12s} {'Type':<16s} {'Original':<30s} {'Replaced with':<14s} {'Score'}")
    lines.append(f"  {'--------':<12s} {'----':<16s} {'--------':<30s} {'-------------':<14s} {'-----'}")

    for r in sorted(redactions, key=lambda x: x.timecode):
        tc = format_timecode(r.timecode)
        orig = r.original_text[:28] + ".." if len(r.original_text) > 30 else r.original_text
        lines.append(
            f"  [{tc}]    {r.entity_type:<16s} {orig:<30s} {r.replacement:<14s} {r.score:.2f}"
        )

    lines.append("")
    lines.append("# Review this file to check for false positives (over-redaction)")
    lines.append("# or false negatives (PII that was missed).")

    _write_owner_only(path, "\n".join(lines))
    logger.info("Wrote PII summary: %s", path)
    return path


def _init_presidio(
    settings: BristlenoseSettings,
    *,
    status: Status | None = None,
) -> tuple[object, object]:
    """Initialise Presidio analyzer and anonymizer.

    Returns:
        (AnalyzerEngine, AnonymizerEngine) tuple.
    """
    _ensure_spacy_model(allow_fetch=not settings.no_fetch, status=status)

    from presidio_analyzer import AnalyzerEngine
    from presidio_analyzer.nlp_engine import NlpEngineProvider
    from presidio_anonymizer import AnonymizerEngine

    # Bind the analyzer to SPACY_MODEL explicitly. A bare AnalyzerEngine()
    # silently takes Presidio's own default, which is what let the fetched and
    # the used model diverge in the first place.
    provider = NlpEngineProvider(
        nlp_configuration={
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": "en", "model_name": resolve_spacy_model()}],
        }
    )
    analyzer = AnalyzerEngine(nlp_engine=provider.create_engine())
    # presidio-anonymizer ships py.typed but its __init__ lacks `-> None`.
    anonymizer = AnonymizerEngine()  # type: ignore[no-untyped-call]

    logger.info("Presidio engines initialised.")
    return analyzer, anonymizer


def _redact_text(
    text: str,
    timecode: float,
    analyzer: object,
    anonymizer: object,
    settings: BristlenoseSettings,
) -> tuple[str, list[PiiRedaction]]:
    """Redact PII from a text string.

    Returns:
        (redacted_text, list of PiiRedaction records)
    """
    from presidio_analyzer import AnalyzerEngine
    from presidio_anonymizer import AnonymizerEngine
    from presidio_anonymizer.entities import OperatorConfig

    assert isinstance(analyzer, AnalyzerEngine)
    assert isinstance(anonymizer, AnonymizerEngine)

    # Two bars, not one. `pii_score_threshold` (0.7) is the right bar for
    # PERSON, where the detector is a statistical NER model and over-firing
    # destroys research data. It is the wrong bar for the pattern-matched
    # entities: Presidio's `PhoneRecognizer` scores a bare match **0.4** and
    # only reaches 0.75 when a context word ("call", "mobile") happens to sit
    # nearby, so at a flat 0.7 a participant who simply reads their number out
    # is NOT redacted — measured on the planted-PII corpus, 2 of 8 planted
    # phone numbers removed. That is a false negative in a privacy control,
    # which is the failure direction that actually matters here.
    #
    # A pattern match is high-precision by construction — a string shaped like
    # a phone number, an NHS number or an IBAN rarely is not one — so these get
    # the lower floor while PERSON keeps the configured bar. `min()` rather
    # than a constant so that lowering `pii_score_threshold` still lowers
    # everything; the floor may only ever relax the bar, never raise it.
    # Analyse at the lowest bar any entity could want, then apply the real bar
    # per entity. One `analyze` call either way.
    results = analyzer.analyze(
        text=text,
        language="en",
        entities=_DEFAULT_ENTITIES,
        score_threshold=analysis_floor(settings.pii_score_threshold),
    )
    results = [
        r
        for r in results
        if r.score >= score_bar(r.entity_type, settings.pii_score_threshold)
    ]

    if not results:
        return text, []

    # Build operator config: replace each entity type with its label
    operators: dict[str, OperatorConfig] = {}
    for entity_type in {r.entity_type for r in results}:
        replacement = _ENTITY_MAP.get(entity_type, "[PII]")
        operators[entity_type] = OperatorConfig(
            "replace", {"new_value": replacement}
        )

    anonymized = anonymizer.anonymize(
        text=text,
        # presidio's two packages each define RecognizerResult; anonymize() copies
        # its input into its own class reading only start/end/entity_type/score.
        analyzer_results=results,  # type: ignore[arg-type]
        operators=operators,
    )

    # Build detailed redaction records
    redactions = [
        PiiRedaction(
            entity_type=r.entity_type,
            original_text=text[r.start : r.end],
            replacement=_ENTITY_MAP.get(r.entity_type, "[PII]"),
            score=r.score,
            timecode=timecode,
        )
        for r in results
    ]

    return anonymized.text, redactions
