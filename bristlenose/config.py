"""Application settings loaded from environment variables or a .env file."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import NamedTuple

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from bristlenose.providers import PROVIDERS

logger = logging.getLogger(__name__)

# Set by the macOS desktop host (BristlenoseShared.childEnvironment) on every
# spawned sidecar. Its presence means "the GUI + Keychain are the single source
# of truth for this process" — see _find_env_files for why that disables disk
# `.env` discovery.
_HOSTED_BY_DESKTOP_ENV = "_BRISTLENOSE_HOSTED_BY_DESKTOP"

# Set by the macOS desktop host (BristlenoseShared.childEnvironment) on every
# spawned sidecar: a newline-joined block of `llm_resolve | step=host-defaults …`
# ledger lines describing the Swift-side decision that produced the provider/model
# env vars this process inherits (which provider is active, whether a model
# override and an API key are present). Unlike _PENDING_RESOLUTION_NOTES (an
# in-process queue drained once per invocation), this is a stable PROPERTY of the
# spawn — re-read on every load_settings() call and NEVER cleared, so every
# resolution in a long-lived serve process (run pipeline, autocode, analysis)
# carries the same cross-seam origin. Human-read-only (nothing parses it), so
# format drift degrades gracefully. Swift emits key=present/absent ONLY — these
# lines ride into bristlenose.log and are `ps -E`-visible, never the key value.
_HOST_RESOLUTION_TRACE_ENV = "_BRISTLENOSE_HOST_RESOLUTION_TRACE"


def hosted_by_desktop() -> bool:
    """True when this process was spawned by the macOS desktop app."""
    return bool(os.environ.get(_HOSTED_BY_DESKTOP_ENV))


def _drain_host_resolution_trace() -> list[str]:
    """Read the host-emitted resolution ledger lines (cross-seam, Swift origin).

    Returns the desktop host's `step=host-defaults` lines, or [] when not hosted
    (CLI/dev). Idempotent: reading an env var has no side effect, so unlike the
    CLI-note queue this is NOT cleared — every load_settings() in a long-lived
    serve process re-reads it and prepends the same origin to its ledger.
    """
    raw = os.environ.get(_HOST_RESOLUTION_TRACE_ENV)
    if not raw:
        return []
    return [line for line in raw.split("\n") if line.strip()]


def _find_env_files() -> list[Path]:
    """Find .env files to load, searching upward from CWD and in the package dir.

    Checks (in priority order, last wins in pydantic-settings):
    1. The bristlenose package directory (next to this file)
    2. The current working directory
    3. Parent directories up to the filesystem root

    This means ``bristlenose`` finds its .env whether you run it from the
    project root, a trial-runs subfolder, or anywhere on your system.

    **Desktop deployment carve-out:** when the process is spawned by the macOS
    app (``_BRISTLENOSE_HOSTED_BY_DESKTOP=1``), disk ``.env`` files are ignored
    entirely. A desktop user configures provider/model in GUI Settings and keys
    in Keychain; a stray ``.env`` on disk (e.g. the repo root during dev, or a
    file inside a dropped project folder) must never silently override those
    choices — that's a consent-integrity violation, not a convenience. Real env
    vars the host injects (Swift's transport for the GUI/Keychain values) are
    unaffected; only file discovery is disabled.
    """
    if hosted_by_desktop():
        return []

    candidates: list[Path] = []

    # Package directory (where bristlenose is installed / editable-linked)
    pkg_env = Path(__file__).resolve().parent.parent / ".env"
    if pkg_env.is_file():
        candidates.append(pkg_env)

    # Walk up from CWD to find .env files
    cwd = Path.cwd().resolve()
    for parent in [cwd, *cwd.parents]:
        env_path = parent / ".env"
        if env_path.is_file() and env_path not in candidates:
            candidates.append(env_path)
            break  # stop at first match going upward

    # User-level config .env — where `bristlenose configure` persists keys when no
    # system keyring is available. Lowest priority (prepended): a project-local or
    # package .env deliberately overrides the user default. pydantic-settings uses
    # last-wins across env_files, so front == lowest priority.
    from bristlenose.credentials import user_config_env_path

    cfg_env = user_config_env_path()
    if cfg_env.is_file() and cfg_env not in candidates:
        candidates.insert(0, cfg_env)

    return candidates


class BristlenoseSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="BRISTLENOSE_",
        env_file=_find_env_files(),
        env_file_encoding="utf-8",
        extra="ignore",
        # Keep the field name usable for direct construction / **overrides even
        # though the API-key fields carry a validation_alias (AliasChoices) so
        # the plain ANTHROPIC_API_KEY / OPENAI_API_KEY names also work.
        populate_by_name=True,
    )

    # Project
    project_name: str = "User Research"

    # LLM
    llm_provider: str = "anthropic"  # "anthropic", "openai", "azure", "google", "local", "anyllm"
    # API keys accept both the BRISTLENOSE_-prefixed name and the plain,
    # industry-standard name every other tool uses (ANTHROPIC_API_KEY, …). The
    # prefixed form wins when both are set (first alias wins in pydantic-settings).
    anthropic_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("BRISTLENOSE_ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY"),
    )
    openai_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("BRISTLENOSE_OPENAI_API_KEY", "OPENAI_API_KEY"),
    )
    # Derived, not restated. providers.py is the single source for "which
    # model does this provider default to"; this field is only the
    # desktop-contract backstop, so a literal here was a second
    # declaration that drifts silently the day the registry moves.
    llm_model: str = PROVIDERS["anthropic"].default_model
    llm_max_tokens: int = 64000
    llm_temperature: float = 0.1

    # Azure OpenAI. Also accept the names the openai SDK's AzureOpenAI client
    # reads natively (AZURE_OPENAI_API_KEY / AZURE_OPENAI_ENDPOINT) — an Azure
    # user reaches for those before the BRISTLENOSE_ ones.
    azure_api_key: str = Field(
        default="",
        validation_alias=AliasChoices(
            "BRISTLENOSE_AZURE_API_KEY", "AZURE_API_KEY", "AZURE_OPENAI_API_KEY"
        ),
    )
    azure_endpoint: str = Field(  # e.g. https://my-resource.openai.azure.com/
        default="",
        validation_alias=AliasChoices("BRISTLENOSE_AZURE_ENDPOINT", "AZURE_OPENAI_ENDPOINT"),
    )
    azure_deployment: str = Field(  # Deployment name from Azure portal
        default="",
        validation_alias=AliasChoices("BRISTLENOSE_AZURE_DEPLOYMENT", "AZURE_OPENAI_DEPLOYMENT"),
    )
    azure_api_version: str = "2024-10-21"

    # Google (Gemini). google-genai reads both GOOGLE_API_KEY and GEMINI_API_KEY.
    google_api_key: str = Field(
        default="",
        validation_alias=AliasChoices(
            "BRISTLENOSE_GOOGLE_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY"
        ),
    )

    # Local LLM (Ollama). `local_model` and the Whisper defaults below are
    # interim model pickers: fix, don't grow (docs/design-pluggable-llm-routing.md §Interim model pickers).
    local_url: str = "http://localhost:11434/v1"
    local_model: str = "gemma4:e4b"

    # any-llm: the model as provider:model (mistral:mistral-large-latest). No
    # default — like Azure's deployment, the user names it. The key is the
    # inner provider's own (MISTRAL_API_KEY, or the one `configure any-llm`
    # stored), so there is no key field here. bristlenose/llm/anyllm.py.
    anyllm_model: str = ""

    # Whisper
    whisper_backend: str = "auto"  # "auto", "mlx", "faster-whisper"
    whisper_model: str = "large-v3-turbo"
    #: What language to tell Whisper the audio is. ``"auto"`` lets the backend
    #: detect per file, which is the only setting that handles a mixed-language
    #: study. It was ``"en"`` until 22 Sep 2026 — a PIN, not a default, so every
    #: CLI user and every English-UI desktop user had non-English recordings
    #: decoded under an English assumption. Whisper speaks 100 languages; we
    #: render 22, and the 78 in between were the ones it hurt.
    whisper_language: str = "auto"
    whisper_device: str = "auto"  # "cpu", "cuda", "auto" (faster-whisper only)
    whisper_compute_type: str = "int8"  # faster-whisper only

    # Apple's on-device speech model as Whisper's first-run stopgap
    # (bristlenose/apple_speech.py, docs/design-apple-first-transcription.md).
    # On since 22 Oct 2026 (owner: unpark now); kept as a kill switch,
    # BRISTLENOSE_EXPERIMENTAL_APPLE_SPEECH=0. Inert without the Mac app's
    # bundled helper, so the CLI never takes the path either way.
    experimental_apple_speech: bool = True
    #: "until-whisper" (Apple until Whisper is on disk), "prefer" (Apple in its
    #: nine languages, Whisper for the rest) or "never" (Whisper only: the
    #: environment and the CLI only; Settings ▸ Transcription ▸ Transcription
    #: engine sends the first two), via BRISTLENOSE_APPLE_SPEECH.
    apple_speech: str = "until-whisper"

    # PII
    pii_enabled: bool = False
    # Both unimplemented, and setting either REFUSES the run — `s07_pii_removal`
    # raises rather than warning, because an unimplemented *privacy* control
    # must not warn-and-continue into a report the researcher believes is
    # redacted. (This comment said "see runtime warning below" until 12 Sep
    # 2026; the warning became a refusal in August and the comment did not.)
    pii_llm_pass: bool = False
    pii_custom_names: list[str] = Field(default_factory=list)

    # Confidence threshold for Presidio PII detection (0.0–1.0).
    # Lower = catch more PII but more false positives (over-redaction).
    # 0.5 = aggressive (sensitive data, accept over-redaction)
    # 0.7 = balanced (default)
    # 0.9 = conservative (minimise false positives, risk missing some PII)
    #
    # **This is the bar for PERSON, not for everything.** Pattern-matched
    # entities — phone, email, NHS, card, IBAN, IP, the US identifiers — take a
    # 0.40 floor instead (`score_bar` in `s07_pii_removal.py`). Presidio scores
    # a bare phone match 0.4, so at a flat 0.7 a participant reading their
    # number aloud was not redacted: measured 2 of 8 on the planted corpus,
    # 7 of 8 after. Raising this to 0.9 therefore does NOT make phones
    # conservative — it cannot, since they cap around 0.75 even with context,
    # so honouring it would disable them entirely. It makes PERSON
    # conservative, which is where the false positives actually come from
    # (measured: all 9 were product names that are also people's names).
    # The floor may only ever relax a bar, so lowering this still lowers
    # everything.
    # See: https://microsoft.github.io/presidio/analyzer/
    pii_score_threshold: float = Field(default=0.7, ge=0.0, le=1.0)

    # Codebook (AutoCode framework). Slug matches a YAML file under
    # bristlenose/server/codebook/ (e.g. "garrett", "norman", "uxr").
    # None = no preference; user picks in the report UI.
    codebook: str | None = None

    # Codebook lab — the dynamic-codebook-builder experiment surface. OFF by
    # default since 20 Sep 2026, honouring the graduation gate in
    # docs/design-dynamic-codebook-builder.md: the page ships English-only inline
    # CSS, which was tolerable for a TestFlight cohort and is not for a public
    # release. It had been default-on through 0.29.0 and 0.29.1 on PyPI,
    # Homebrew, Snap and Copr, which is the breach the gate existed to prevent.
    #
    # Opt in with BRISTLENOSE_EXPERIMENTAL_CODEBOOK_LAB=1. Note the switch has
    # inverted: the env var used to turn this OFF and now turns it ON. Gating is
    # still on the flag alone and NOT on --dev, so a developer wanting the lab
    # sets the env var too.
    #
    # Flip back to True only when the page is on theme/ + i18n, or the production
    # Build-panel React UI replaces it. Stays an "experiment" until validated
    # with real data by real researchers.
    experimental_codebook_lab: bool = False

    # Chat lens lab — the cited-question-box experiment (docs/design-chat-lens.md
    # §6). Same shipping shape as the codebook lab: on by default, escape hatch
    # BRISTLENOSE_EXPERIMENTAL_CHAT_LENS=0. What it is testing is whether the
    # citations are honest, not whether the model can answer.
    experimental_chat_lens: bool = True

    # In-app research agent ("Ask") — the spike's sidecar routes under
    # /api/dev/agent (ask-spike branch only; docs/design-agent-spike-brief.md).
    # OFF by default: claude-step spends the researcher's Claude key, so it is
    # mounted only for the DEBUG Mac app (`_BRISTLENOSE_DEV_ENDPOINTS=1`) or by
    # BRISTLENOSE_EXPERIMENTAL_AGENT=1 (the harness's own serve).
    experimental_agent: bool = False

    # Discussion lens — the guide merged with the questions actually asked, and
    # every quote placed under the question that drew it
    # (docs/design-discussion-lens-plan.md). ON by default since 3 Oct 2026, when
    # the lens shipped for beta: it costs about $0.06 a session per full run
    # (cached on later runs while quotes, guide and transcripts are unchanged).
    # The switch has inverted — BRISTLENOSE_DISCUSSION_LENS=0 now turns it OFF;
    # it was the opt-in while the stage was built.
    discussion_lens: bool = True

    # Miro
    miro_access_token: str = ""
    miro_client_id: str = ""  # OAuth app client id (PKCE, no secret); empty = paste-token only

    # Theme
    color_scheme: str = "auto"  # "auto", "light", or "dark"

    # Pipeline
    skip_transcription: bool = False
    write_intermediate: bool = True

    # Preflight model-fetch policy. When True, missing runtime-fetched models
    # (Whisper, spaCy, etc.) abort the pipeline with an instructive message
    # instead of fetching them. Escape hatch for offline / air-gapped runs.
    no_fetch: bool = False

    output_dir: Path = Path("output")
    input_dir: Path = Path("input")

    # Quote extraction
    min_quote_words: int = 5
    merge_speaker_gap_seconds: float = 2.0

    # Concurrency
    llm_concurrency: int = 3

    # Voice pass in speaker identification (stages/s05b_voice.py). Runs only
    # when the `voice` extra is installed; off switch BRISTLENOSE_VOICE_PASS=false.
    voice_pass: bool = True


# Provider/model resolution ledger. Each load_settings() call rebuilds this as
# an ordered list of human-readable steps: the value of provider+model at every
# moment it is set or changed, what event caused the change, and the source of
# the new value. Stored module-global (the sidecar runs one resolution per
# process) so it can be REPLAYED into the log file after the per-run log handler
# attaches — load_settings runs before pipeline._configure_logging, so a live
# emit at resolution time is lost from the run log. See log_resolution_trace.
_LAST_RESOLUTION_TRACE: list[str] = []


def get_resolution_trace() -> list[str]:
    """Return a copy of the last provider/model resolution ledger."""
    return list(_LAST_RESOLUTION_TRACE)


# Which settings field carries each cloud provider's key. `local` is absent by
# design: going local is always an explicit choice (--llm local / env /
# `bristlenose use local`), never derived from what happens to be installed.
_CLOUD_KEY_FIELDS = {
    "anthropic": "anthropic_api_key",
    "openai": "openai_api_key",
    "azure": "azure_api_key",
    "google": "google_api_key",
}


def configured_cloud_providers(settings: BristlenoseSettings) -> list[str]:
    """Cloud providers with a non-empty API key on these settings.

    Must be called on settings that have already been through
    ``_populate_keys_from_keychain`` so env vars, ``.env`` files, and the
    system keychain are all visible. Azure counts on key presence alone.
    Endpoint and deployment are checked later: the doctor reports them missing, the
    preflight returns silently until both are set, and a run raises from ``LLMClient``.

    The ``isinstance`` guard keeps this meaningful for duck-typed settings
    (test doubles): only a real non-empty string counts as a key.
    """
    return [
        p
        for p, field in _CLOUD_KEY_FIELDS.items()
        if isinstance(value := getattr(settings, field, ""), str) and value
    ]


def provider_not_ready(settings: BristlenoseSettings) -> str:
    """Why the chosen provider cannot be called yet, or ``""`` when it can.

    The one readiness answer for every in-app assistant (AutoCode, Signals
    elaboration, the chat lens, the catch-up). A key alone is not enough for
    Azure: without an endpoint and a deployment the call fails after the job has
    started, so those are refused up front too. Offline: nothing is called.

    ``local`` needs nothing and answers ``""``; a caller that refuses local
    models says so itself. Reasons are English for the log, never shown as-is.
    """
    provider = getattr(settings, "llm_provider", "")
    if provider == "local":
        return ""
    if provider == "anyllm":
        # The inner provider's key, the model and the add-on (docs/design-any-llm.md).
        from bristlenose.llm import anyllm

        ready = anyllm.readiness(settings)
        if ready.ready:
            return ""
        return " ".join(anyllm.explain(ready)[:1]) or "any-llm is not ready"
    field = _CLOUD_KEY_FIELDS.get(provider)
    if field is None:
        return f"Unknown provider {provider!r}"
    if not _non_empty(getattr(settings, field, "")):
        return f"No API key configured for provider {provider!r}"
    if provider == "azure":
        if not _non_empty(getattr(settings, "azure_endpoint", "")):
            return "No Azure OpenAI endpoint configured"
        if not _non_empty(getattr(settings, "azure_deployment", "")):
            return "No Azure OpenAI deployment configured"
    return ""


def _non_empty(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


class ProviderResolution(NamedTuple):
    """How the LLM provider was (or wasn't) resolved for this process.

    ``status``:
    - ``"hosted"``    — desktop-hosted; the Swift host owns provider choice.
    - ``"explicit"``  — chosen via ``--llm``, env var, or a ``.env`` file
      (including the user-level config .env that ``configure``/``use`` write).
    - ``"derived"``   — no explicit choice; exactly one cloud provider has a
      key, so it is used. No stored state involved.
    - ``"none"``      — no choice and no keys; the CLI prints setup guidance.
    - ``"ambiguous"`` — no choice but 2+ providers have keys; the CLI asks for
      one explicit pick (``bristlenose use <provider>``) and exits. Never
      resolved by falling back to a vendor default.
    """

    status: str
    provider: str
    configured: tuple[str, ...]
    source: str  # explicit: cli-override | env-var | dotenv; derived: sole-configured-key


_LAST_PROVIDER_RESOLUTION: ProviderResolution | None = None


def get_provider_resolution() -> ProviderResolution | None:
    """Return the provider resolution recorded by the last ``load_settings()``."""
    return _LAST_PROVIDER_RESOLUTION


def provider_resolution_for(settings: BristlenoseSettings) -> ProviderResolution:
    """Compute the provider resolution for already-built settings, statelessly.

    For long-lived processes (serve) where the module-global recorded by the
    last ``load_settings()`` may be stale or belong to a different context:
    evaluates the same ladder against the current environment. Never mutates
    the given settings.
    """
    raw_env_provider = os.environ.get("BRISTLENOSE_LLM_PROVIDER")
    dotenv = [str(p) for p in _find_env_files()]
    _, resolution = _derive_provider(settings, {}, raw_env_provider, dotenv)
    return resolution


def _dotenv_provider_value(dotenv_files: list[str]) -> str | None:
    """The ``BRISTLENOSE_LLM_PROVIDER`` value a ``.env`` file supplies, if any.

    Mirrors pydantic-settings semantics (last file wins). Needed because the
    built settings object can't distinguish "field default" from "explicitly
    set to the default's value in a file" — and the stored current-provider
    preference lives in the user-level config ``.env``, which must be honoured
    as an explicit choice, not overridden by derivation.
    """
    from dotenv import dotenv_values

    value: str | None = None
    for path in dotenv_files:
        raw = dotenv_values(path).get("BRISTLENOSE_LLM_PROVIDER")
        if raw:
            value = raw
    return value


def _derive_provider(
    settings: BristlenoseSettings,
    overrides: dict[str, object],
    raw_env_provider: str | None,
    dotenv_files: list[str],
) -> tuple[BristlenoseSettings, ProviderResolution]:
    """Resolve the provider without ever reaching a vendor default (CLI only).

    The ladder: explicit choice (``--llm`` → env var → ``.env``, which includes
    the current-provider preference written by ``configure``/``use``) → sole
    configured key → diagnose. The ``llm_provider`` field default stays
    ``"anthropic"`` as the desktop-contract backstop (see
    ``tests/test_swift_python_contract.py``) but a CLI run never *reaches* it:
    the ``none``/``ambiguous`` statuses make the CLI stop before running.
    """
    if hosted_by_desktop():
        return settings, ProviderResolution(
            "hosted", settings.llm_provider, (), ""
        )

    configured = tuple(configured_cloud_providers(settings))
    if "llm_provider" in overrides:
        return settings, ProviderResolution(
            "explicit", settings.llm_provider, configured, "cli-override"
        )
    if raw_env_provider is not None:
        return settings, ProviderResolution(
            "explicit", settings.llm_provider, configured, "env-var"
        )
    if _dotenv_provider_value(dotenv_files):
        return settings, ProviderResolution(
            "explicit", settings.llm_provider, configured, "dotenv"
        )

    if len(configured) == 1:
        sole = configured[0]
        if sole != settings.llm_provider:
            settings = settings.model_copy(update={"llm_provider": sole})
        return settings, ProviderResolution(
            "derived", sole, configured, "sole-configured-key"
        )
    if not configured:
        return settings, ProviderResolution(
            "none", settings.llm_provider, configured, ""
        )
    return settings, ProviderResolution(
        "ambiguous", settings.llm_provider, configured, ""
    )


# CLI-layer notes queued for the NEXT load_settings() trace. load_settings builds
# the ledger from step-0-inputs onward, but the value of provider/model is decided
# one layer up — in the `run`/`analyze` command, which chooses whether to forward
# `--llm` as a cli-override at all. That decision (the actor that spoke uninvited
# in the 8 Jun 404) is invisible to load_settings, which only sees the *result*
# (`llm_provider` present in overrides or not). The CLI records its own decision
# here; load_settings drains it to the FRONT of the trace so the ledger reads
# top-down: who spoke → what they said → how pydantic resolved it. Pure-Python and
# pytest-testable (the only CI-running suite), unlike the Swift spawn path.
_PENDING_RESOLUTION_NOTES: list[str] = []


def note_resolution_input(line: str) -> None:
    """Queue a CLI-layer ledger line for the next load_settings() trace.

    Drained (and cleared) at the top of load_settings — one resolution per
    process for the sidecar, so stale notes can't leak across runs.
    """
    _PENDING_RESOLUTION_NOTES.append(line)


def describe_cli_provider_decision(
    llm_provider: str | None, *, hosted: bool, command: str = "run"
) -> str:
    """Render the `<command> --llm` forwarding decision as a ledger line.

    Pure — no I/O, no globals. The 404 root cause was the CLI forwarding a
    non-None `--llm` default as a cli-override that silently beat the
    desktop-injected ``BRISTLENOSE_LLM_PROVIDER`` env var. This line makes the
    forward-or-not decision legible in the run log, attributed to the layer that
    actually made it (cli.py), above load_settings' own step-0-inputs.
    """
    if llm_provider is not None:
        decision = (
            f"--llm={llm_provider!r} provided -> forwarding as cli-override "
            "(beats env var)"
        )
    else:
        decision = "--llm absent -> not forwarding (env/config decides)"
    return (
        f"llm_resolve | step=cli-args | event={command} --llm [cli.py] | "
        f"{decision} | hosted_by_desktop={hosted}"
    )


def log_resolution_trace(target: logging.Logger | None = None) -> None:
    """Replay the provider/model resolution ledger into the (now-attached) log.

    Called from points that run AFTER logging is configured — LLMClient init
    (analysis stage) and the early-logging hook in the ``run`` command — so the
    full ledger lands in ``<output>/.bristlenose/bristlenose.log`` next to the
    LLM call. Cheap and short (a handful of lines); duplication across call
    sites is acceptable and even useful (confirms the value didn't drift).
    """
    lg = target or logger
    for line in _LAST_RESOLUTION_TRACE:
        lg.info(line)


def load_settings(**overrides: object) -> BristlenoseSettings:
    """Load settings with optional CLI overrides.

    Normalises LLM provider aliases (claude → anthropic, chatgpt/gpt → openai,
    ollama → local).

    Also populates API keys from the system keychain if not already set
    from environment variables or .env file.

    Builds the provider/model resolution ledger (``_LAST_RESOLUTION_TRACE``) as
    a side effect — every mutation of provider/model is recorded with its cause
    and source for later replay into the run log.
    """
    # Import here to avoid circular import at module load time
    from bristlenose.providers import get_provider_aliases

    trace: list[str] = []
    # Prepend the host-defaults block (Swift origin) to the very front — it
    # describes the cross-seam decision (which provider/model/key the desktop app
    # injected) that precedes everything Python sees. Re-read every call, never
    # cleared, so autocode/analysis resolutions in a long-lived serve process all
    # carry the same origin. Empty on CLI/dev.
    trace.extend(_drain_host_resolution_trace())
    # Drain any CLI-layer notes next — they describe the decision (forward
    # --llm or not) that produced the `overrides` this function is about to resolve.
    if _PENDING_RESOLUTION_NOTES:
        trace.extend(_PENDING_RESOLUTION_NOTES)
        _PENDING_RESOLUTION_NOTES.clear()
    raw_env_provider = os.environ.get("BRISTLENOSE_LLM_PROVIDER")
    raw_env_model = os.environ.get("BRISTLENOSE_LLM_MODEL")
    dotenv = [str(p) for p in _find_env_files()]
    trace.append(
        "llm_resolve | step=0-inputs | event=load_settings() [config.py] | "
        f"env.BRISTLENOSE_LLM_PROVIDER={raw_env_provider!r} | "
        f"env.BRISTLENOSE_LLM_MODEL={raw_env_model!r} | "
        f"dotenv_files={dotenv} | hosted_by_desktop={hosted_by_desktop()} | "
        f"overrides={sorted(overrides)}"
    )

    # Normalise LLM provider aliases (claude→anthropic, etc.)
    if "llm_provider" in overrides and isinstance(overrides["llm_provider"], str):
        before = overrides["llm_provider"]
        provider = before.lower()
        aliases = get_provider_aliases()
        overrides["llm_provider"] = aliases.get(provider, provider)
        if overrides["llm_provider"] != before:
            trace.append(
                "llm_resolve | step=1-alias | "
                "event=alias-normalise [config.py:load_settings] | "
                f"provider {before!r} -> {overrides['llm_provider']!r} | "
                "source=cli-override (get_provider_aliases)"
            )

    settings = BristlenoseSettings(**overrides)  # type: ignore[arg-type]

    # The same aliases from the environment or a .env file (BRISTLENOSE_LLM_PROVIDER
    # =any-llm, =ollama): until 23 Oct 2026 only --llm was normalised, and an
    # alias anywhere else reached LLMClient raw and failed "Unsupported".
    canonical = get_provider_aliases().get(
        settings.llm_provider.lower(), settings.llm_provider.lower()
    )
    if canonical != settings.llm_provider:
        trace.append(
            "llm_resolve | step=1b-alias | "
            "event=alias-normalise [config.py:load_settings] | "
            f"provider {settings.llm_provider!r} -> {canonical!r} | "
            "source=env-or-dotenv (get_provider_aliases)"
        )
        settings = settings.model_copy(update={"llm_provider": canonical})

    def _src(field: str, raw_env: str | None) -> str:
        if field in overrides:
            return "cli-override"
        if raw_env is not None:
            return "env-var"
        if dotenv and not hosted_by_desktop():
            return "dotenv-file"
        return "code-default"

    trace.append(
        "llm_resolve | step=2-pydantic | "
        "event=BristlenoseSettings(**overrides) [config.py] | "
        f"provider={settings.llm_provider} (source={_src('llm_provider', raw_env_provider)}) | "
        f"model={settings.llm_model} (source={_src('llm_model', raw_env_model)})"
    )

    # Populate API keys from keychain if not set from env/.env. Runs BEFORE
    # provider derivation and model-fill: derivation needs the complete key
    # picture, and model-fill needs the derived provider.
    settings = _populate_keys_from_keychain(settings)

    global _LAST_PROVIDER_RESOLUTION
    before_provider = settings.llm_provider
    settings, resolution = _derive_provider(settings, overrides, raw_env_provider, dotenv)
    _LAST_PROVIDER_RESOLUTION = resolution
    if resolution.status == "derived" and settings.llm_provider != before_provider:
        trace.append(
            "llm_resolve | step=2b-derive | event=_derive_provider [config.py] | "
            f"provider {before_provider!r} -> {settings.llm_provider!r} | "
            "cause=sole-configured-key | "
            f"configured={list(resolution.configured)}"
        )
    elif resolution.status in ("none", "ambiguous"):
        trace.append(
            "llm_resolve | step=2b-derive | event=_derive_provider [config.py] | "
            f"no explicit choice | configured={list(resolution.configured)} | "
            f"status={resolution.status} (CLI diagnoses before running)"
        )

    before_model = settings.llm_model
    settings = _fill_provider_default_model(settings, overrides, raw_env_model)
    if settings.llm_model != before_model:
        trace.append(
            "llm_resolve | step=3-provider-default | "
            "event=_fill_provider_default_model [config.py] | "
            f"model {before_model!r} -> {settings.llm_model!r} | "
            "cause=provider-selected-no-explicit-model | "
            f"source={settings.llm_provider}-provider-default"
        )

    before_model = settings.llm_model
    settings = _adopt_named_model(settings, overrides, raw_env_model)
    if settings.llm_model != before_model:
        trace.append(
            "llm_resolve | step=3-named-model | "
            "event=_adopt_named_model [config.py] | "
            f"model {before_model!r} -> {settings.llm_model!r} | "
            f"cause={settings.llm_provider}-names-its-own-model"
        )

    before_model = settings.llm_model
    settings = _guard_orphan_desktop_model(settings, overrides)
    if settings.llm_model != before_model:
        trace.append(
            "llm_resolve | step=3-orphan-guard | "
            "event=_guard_orphan_desktop_model [config.py] | "
            f"model {before_model!r} -> {settings.llm_model!r} | "
            "cause=model-injected-without-provider-under-desktop | "
            f"source={settings.llm_provider}-provider-default"
        )

    key_value = {
        "anthropic": settings.anthropic_api_key,
        "openai": settings.openai_api_key,
        "azure": settings.azure_api_key,
        "google": settings.google_api_key,
        "local": "",
        "anyllm": "",  # the inner provider's key; see llm/anyllm.readiness
    }.get(settings.llm_provider, "")
    trace.append(
        "llm_resolve | step=4-final | event=load_settings() return [config.py] | "
        f"provider={settings.llm_provider} | model={settings.llm_model} | "
        f"key={_key_fingerprint(key_value)}"
    )

    _LAST_RESOLUTION_TRACE[:] = trace
    # Live emit too — lands when logging is already configured (e.g. the run
    # command's early-logging hook); otherwise replayed later via
    # log_resolution_trace from LLMClient.
    for line in trace:
        logger.info(line)

    return settings


def _fill_provider_default_model(
    settings: BristlenoseSettings,
    overrides: dict[str, object],
    raw_env_model: str | None,
) -> BristlenoseSettings:
    """Snap a never-chosen model to the resolved provider's default model (CLI only).

    On the CLI, selecting a provider (``--llm chatgpt`` / ``BRISTLENOSE_LLM_PROVIDER``)
    without a model left ``llm_model`` at its Anthropic code-default
    (``config.py`` ``llm_model`` field). Sending that name to a non-Anthropic
    provider 404s (cross-provider ``model_not_found``), surfacing as
    ``PipelineAbandonedError`` at topic segmentation. When the user expressed no
    model preference, adopt the resolved provider's ``default_model`` so provider
    and model stay coherent.

    Gating, in order:

    - **Desktop is a no-op** — desktop model coherence is owned wholly by
      ``_guard_orphan_desktop_model``; this fix stays on the CLI.
    - **Rule 1: an explicit model always wins** — a ``--model`` override (none
      today) or ``BRISTLENOSE_LLM_MODEL`` env var is never overridden.
    - **Value gate** — fire only when ``llm_model`` is *still the field's
      code-default value*. This is deliberately a value comparison, not the
      ``_src`` ``"dotenv-file"`` source label: ``_src`` reports ``"dotenv-file"``
      whenever a ``.env`` merely exists (file presence, not field presence), so a
      user who sets provider+key in ``.env`` but omits the model would otherwise be
      mislabelled and 404. A ``.env`` that sets a *real* model leaves a non-default
      value and is honoured (rule 1); a ``.env`` that omits it leaves the
      code-default and is filled.

    Azure (``default_model == ""``) is skipped by the final ``if default`` guard.

    For ``local`` (Ollama) the snap is cosmetic: execution reads ``local_model`` /
    ``BRISTLENOSE_LOCAL_MODEL`` (a separate axis), not ``llm_model`` — so the
    ``step=3-provider-default`` line on a local run records a config decision that
    never reaches a request. Harmless, and not worth a fourth gate to suppress.
    """
    if hosted_by_desktop():
        return settings
    if "llm_model" in overrides or raw_env_model is not None:
        return settings
    if settings.llm_model != BristlenoseSettings.model_fields["llm_model"].default:
        return settings

    from bristlenose.providers import PROVIDERS

    spec = PROVIDERS.get(settings.llm_provider)
    default = spec.default_model if spec else ""
    if default and default != settings.llm_model:
        settings = settings.model_copy(update={"llm_model": default})
    return settings


#: Providers that read their model from a field of their own; the rest read
#: ``llm_model``. One map, so the preflight, the run and the CLI's failure
#: banner name the same model.
_MODEL_FIELD = {"azure": "azure_deployment", "local": "local_model", "anyllm": "anyllm_model"}


def wire_model(settings: object, provider: str | None = None) -> str:
    """The model id ``provider`` (default: the settings' own) is sent."""
    provider = provider or getattr(settings, "llm_provider", None)
    return str(getattr(settings, _MODEL_FIELD.get(provider or "", "llm_model"), "") or "")


def reported_model(settings: BristlenoseSettings) -> str:
    """The model a run reports: the run summary, its cost, the manifest.

    On a local run, the one Ollama is sent (``local_model``), not
    ``llm_model``, which a local run snaps to the provider default: every gemma
    run read as llama3.2:3b (RE#R105). Other providers keep ``llm_model``, which
    ``_adopt_named_model`` already points at theirs; Azure is left alone there
    on purpose. Nothing decides reuse from it: ``fresh_session_ids`` keys on
    input fingerprints, and ``bristlenose status -v`` only shows it.
    """
    if settings.llm_provider == "local":
        return wire_model(settings)
    return settings.llm_model


def _adopt_named_model(
    settings: BristlenoseSettings,
    overrides: dict[str, object],
    raw_env_model: str | None,
) -> BristlenoseSettings:
    """Show the model that actually runs, for providers that name their own.

    any-llm and Azure keep their model in a field of their own
    (``anyllm_model``, ``azure_deployment``), and execution reads that field.
    Everything that *reports* a model — the cost estimate, the run summary,
    ``llm_request`` log lines, the manifest, AutoCode's job record — reads
    ``llm_model``, which stayed at Claude's default: an Azure run printed
    "Estimated LLM cost: ~$0.42 (claude-sonnet-4-6)" (verified 23 Oct 2026).
    Copy the named model across so they report what runs.

    - **any-llm**: always, when ``anyllm_model`` is set. It is the provider's
      own field and the more specific one; a ``BRISTLENOSE_LLM_MODEL`` left
      over from a Claude setup must not be shown for a Mistral run.
    - **Azure**: CLI only and value-gated, like
      ``_fill_provider_default_model`` — desktop Azure runs keep today's
      behaviour, and an explicit ``BRISTLENOSE_LLM_MODEL`` still wins.
    """
    if settings.llm_provider == "anyllm":
        if settings.anyllm_model and settings.anyllm_model != settings.llm_model:
            settings = settings.model_copy(update={"llm_model": settings.anyllm_model})
        return settings
    if settings.llm_provider == "azure":
        if hosted_by_desktop():
            return settings
        if "llm_model" in overrides or raw_env_model is not None:
            return settings
        if settings.llm_model != BristlenoseSettings.model_fields["llm_model"].default:
            return settings
        if settings.azure_deployment:
            settings = settings.model_copy(update={"llm_model": settings.azure_deployment})
    return settings


def _guard_orphan_desktop_model(
    settings: BristlenoseSettings, overrides: dict[str, object]
) -> BristlenoseSettings:
    """Under desktop hosting, drop a model env var that has no matching provider.

    The desktop injects provider+model together or neither. A
    ``BRISTLENOSE_LLM_MODEL`` with no ``BRISTLENOSE_LLM_PROVIDER`` is therefore
    a malformed injection (the historical Swift ``else if`` bug: a stale global
    ``llmModel`` like ``gpt-4o`` rode in while the provider defaulted to
    anthropic → cross-provider 404). Rather than let that orphan model 404, snap
    the model back to the resolved provider's coherent default. Defense-in-depth
    so a buggy or stale host binary can't produce an impossible provider/model
    pair. CLI runs (not desktop-hosted) keep ``BRISTLENOSE_LLM_MODEL`` as a
    valid standalone override.
    """
    if not hosted_by_desktop():
        return settings
    if "llm_model" in overrides or "llm_provider" in overrides:
        return settings  # explicit CLI override wins
    model_set = os.environ.get("BRISTLENOSE_LLM_MODEL") is not None
    provider_set = os.environ.get("BRISTLENOSE_LLM_PROVIDER") is not None
    if not (model_set and not provider_set):
        return settings

    from bristlenose.providers import PROVIDERS

    spec = PROVIDERS.get(settings.llm_provider)
    coherent = spec.default_model if spec else settings.llm_model
    if coherent and coherent != settings.llm_model:
        logger.warning(
            "orphan_model_dropped | desktop injected model=%r with no provider; "
            "snapping to %s default %r to avoid a cross-provider mismatch",
            settings.llm_model,
            settings.llm_provider,
            coherent,
        )
        settings = settings.model_copy(update={"llm_model": coherent})
    return settings


def _key_fingerprint(value: str) -> str:
    """Non-reversible fingerprint for a secret: length + last 4 chars only.

    Mirrors what the preflight UI already shows ("sk-ant-...wAA"). Safe to log;
    never emit the full key.
    """
    if not value:
        return "absent"
    tail = value[-4:] if len(value) >= 4 else "?"
    return f"present(len={len(value)}, …{tail})"


def _populate_keys_from_keychain(settings: BristlenoseSettings) -> BristlenoseSettings:
    """Check keychain for API keys not already set from env vars.

    Returns a new settings object with keys populated from keychain.
    """
    from bristlenose.credentials import get_credential_store

    store = get_credential_store()
    updates: dict[str, str] = {}

    # Only check keychain if the key isn't already set
    if not settings.anthropic_api_key:
        key = store.get("anthropic")
        if key:
            updates["anthropic_api_key"] = key

    if not settings.openai_api_key:
        key = store.get("openai")
        if key:
            updates["openai_api_key"] = key

    if not settings.azure_api_key:
        key = store.get("azure")
        if key:
            updates["azure_api_key"] = key

    if not settings.google_api_key:
        key = store.get("google")
        if key:
            updates["google_api_key"] = key

    if not settings.miro_access_token:
        key = store.get("miro")
        if key:
            updates["miro_access_token"] = key

    if not updates:
        return settings

    # Create new settings with keychain values
    # We need to merge the original values with keychain values
    return settings.model_copy(update=updates)
