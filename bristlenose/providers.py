"""LLM provider registry and specifications.

Centralises provider metadata, aliases, and configuration requirements.
Used by config.py, llm/client.py, doctor.py, and cli.py.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ConfigField:
    """A configuration field required by a provider."""

    name: str  # e.g. "api_key", "endpoint"
    env_var: str  # e.g. "BRISTLENOSE_ANTHROPIC_API_KEY"
    prompt: str  # e.g. "Claude API key"
    secret: bool = True  # Mask input when prompting
    required: bool = True
    default: str = ""


@dataclass
class ProviderSpec:
    """Specification for an LLM provider."""

    name: str  # Internal name: "anthropic", "openai", "local"
    display_name: str  # User-facing: "Claude", "ChatGPT", "Local (Ollama)"
    aliases: list[str] = field(default_factory=list)  # CLI aliases: ["claude"], ["ollama"]
    config_fields: list[ConfigField] = field(default_factory=list)
    # Interim model picker: fix, don't grow (docs/design-pluggable-llm-routing.md §Interim model pickers).
    default_model: str = ""
    sdk_module: str = ""  # e.g. "anthropic", "openai"
    pricing_url: str = ""


# Provider registry — single source of truth for all provider metadata.
PROVIDERS: dict[str, ProviderSpec] = {
    "anthropic": ProviderSpec(
        name="anthropic",
        display_name="Claude",
        aliases=["claude"],
        config_fields=[
            ConfigField(
                "api_key",
                "BRISTLENOSE_ANTHROPIC_API_KEY",
                "Claude API key",
            ),
        ],
        # NOT claude-sonnet-5, and not by oversight — measured 4 Sep 2026. On a
        # realistic two-sentence transcript Sonnet 5 returns the tool input
        # with `quotes` as a JSON *string* (the whole result re-serialised
        # inside the first field), 5 runs out of 5; a terse prompt never
        # triggers it, and Opus 5 / Haiku 4.5 / Sonnet 4.6 are all clean on
        # the same input. "Sonnet class, current version" is the rule, and
        # the current Sonnet fails our tool schema on real input. Re-test
        # before promoting it; see tests/test_llm_sampling_params.py.
        default_model="claude-sonnet-4-6",
        sdk_module="anthropic",
        pricing_url="https://platform.claude.com/docs/en/about-claude/pricing",
    ),
    "openai": ProviderSpec(
        name="openai",
        display_name="ChatGPT",
        aliases=["chatgpt", "gpt"],
        config_fields=[
            ConfigField(
                "api_key",
                "BRISTLENOSE_OPENAI_API_KEY",
                "ChatGPT API key",
            ),
        ],
        # Moved to gpt-6.1-terra on 5 Dec 2026, at its own default reasoning
        # effort (medium; we send none). On all ten FOSSDA interviews 91% of
        # its quotes were word for word against 23% for gpt-5.6-terra, which
        # cut quotes without marking it, at $1.21 against $2.06 estimated.
        # It is ~4x slower and some s09 calls stall to the 570 s deadline.
        # docs/research/chatgpt-gpt-6-1-terra-2026-12.md.
        default_model="gpt-6.1-terra",
        sdk_module="openai",
        pricing_url="https://developers.openai.com/api/docs/pricing",
    ),
    "azure": ProviderSpec(
        name="azure",
        display_name="Azure OpenAI",
        aliases=["azure-openai"],
        config_fields=[
            ConfigField(
                "endpoint",
                "BRISTLENOSE_AZURE_ENDPOINT",
                "Azure OpenAI endpoint URL",
                secret=False,
            ),
            ConfigField(
                "api_key",
                "BRISTLENOSE_AZURE_API_KEY",
                "Azure OpenAI API key",
            ),
            ConfigField(
                "deployment",
                "BRISTLENOSE_AZURE_DEPLOYMENT",
                "Azure OpenAI deployment name",
                secret=False,
            ),
            ConfigField(
                "api_version",
                "BRISTLENOSE_AZURE_API_VERSION",
                "Azure OpenAI API version",
                secret=False,
                required=False,
                default="2024-10-21",
            ),
        ],
        default_model="",  # Azure uses deployment names, not model names
        sdk_module="openai",  # Same SDK, different client class
        pricing_url="https://azure.microsoft.com/en-us/pricing/details/azure-openai/",
    ),
    "google": ProviderSpec(
        name="google",
        display_name="Gemini",
        aliases=["gemini"],
        config_fields=[
            ConfigField(
                "api_key",
                "BRISTLENOSE_GOOGLE_API_KEY",
                "Gemini API key",
            ),
        ],
        # Moved 4 Sep 2026 because 2.5-flash is *gone for new users*: a live
        # call on a fresh account returns 404 "no longer available to new
        # users. Please update your code to use models/gemini-3.6-flash".
        # Google's deprecations page still shows no shutdown date, which is
        # true and useless — soft retirement is a separate status. 3.6/3.7/
        # 3.8-flash are one price ($0.75/$3.75, doubling 2027-01-01); 3.8 is
        # Google's own recommended default and the "current version" the
        # rule asks for. All three passed live on 4 Sep.
        # Moved to gemini-4-hydrogen on 2 Dec 2026: on all ten FOSSDA
        # interviews, at the medium thinking level client.py asks it for, it
        # cost $3.25 against 3.8 Flash's $4.25 at 3.8's 2027 price (one price
        # per token from 1 Jan), ran in 8½ min against 24½, and every quote was
        # verbatim (3.8: 160 of 183). docs/research/gemini-4-hydrogen-2026-12.md.
        default_model="gemini-4-hydrogen",
        sdk_module="google.genai",
        pricing_url="https://aistudio.google.com/docs/pricing",
    ),
    "local": ProviderSpec(
        name="local",
        display_name="Local (Ollama)",
        aliases=["ollama"],
        config_fields=[
            ConfigField(
                "url",
                "BRISTLENOSE_LOCAL_URL",
                "Ollama URL",
                secret=False,
                required=False,
                default="http://localhost:11434/v1",
            ),
            ConfigField(
                "model",
                "BRISTLENOSE_LOCAL_MODEL",
                "Model name",
                secret=False,
                required=False,
                default="gemma4:e4b",
            ),
        ],
        default_model="gemma4:e4b",
        sdk_module="openai",  # Ollama is OpenAI-compatible
        pricing_url="",  # Free
    ),
    # any-llm (mozilla-ai): one way in to the providers we don't build in —
    # Mistral, OpenRouter, DeepSeek and the rest. An optional extra
    # (`bristlenose[any-llm]`); everything specific to it is in
    # `bristlenose/llm/anyllm.py`. Canonical id hyphen-free like the others,
    # because preflight derives names from it. docs/design-any-llm.md.
    "anyllm": ProviderSpec(
        name="anyllm",
        display_name="any-llm",
        aliases=["any-llm", "any_llm"],
        config_fields=[
            ConfigField(
                "model",
                "BRISTLENOSE_ANYLLM_MODEL",
                "Model, as provider:model",
                secret=False,
            ),
        ],
        default_model="",  # No default: the user names provider and model
        sdk_module="any_llm",
        pricing_url="",  # Each inner provider prices its own models
    ),
}


def resolve_provider(name: str) -> str:
    """Resolve a provider alias to its canonical name.

    Args:
        name: Provider name or alias (case-insensitive).

    Returns:
        Canonical provider name.

    Raises:
        ValueError: If the provider is not recognised.
    """
    name = name.lower()
    if name in PROVIDERS:
        return name
    for provider_name, spec in PROVIDERS.items():
        if name in spec.aliases:
            return provider_name
    valid = sorted(PROVIDERS.keys())
    aliases = [a for spec in PROVIDERS.values() for a in spec.aliases]
    raise ValueError(
        f"Unknown LLM provider: {name}. "
        f"Valid providers: {', '.join(valid + aliases)}"
    )


def get_provider_aliases() -> dict[str, str]:
    """Return a dict mapping all aliases to canonical provider names.

    Used by config.py for normalisation.
    """
    aliases: dict[str, str] = {}
    for provider_name, spec in PROVIDERS.items():
        for alias in spec.aliases:
            aliases[alias] = provider_name
    return aliases


# ---------------------------------------------------------------------------
# Credentials — the five secrets the CLI stores, and the names they go by
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CredentialSpec:
    """One stored secret, and its name in every place that holds it.

    ``key`` is the store key everywhere: ``CredentialStore.get(key)``,
    ``MacOSCredentialStore.SERVICE_NAMES[key]``, and the Mac app's
    ``KeychainHelper.serviceNames[key]`` / ``sharedWithCLI``.

    ``env_var`` is the bare SDK-native variable (``ANTHROPIC_API_KEY``); the
    ``BRISTLENOSE_``-prefixed form is the pydantic alias in ``config.py``, the
    ``ConfigField.env_var`` above, and what ``FileCredentialStore`` writes.

    ``keychain_service`` is the human-readable name of the stored item — the
    macOS Keychain service *and* label, the Linux Secret Service label — and
    the string ``bristlenose configure`` prints, so what it says it stored is
    what Keychain Access shows.
    """

    key: str
    env_var: str
    keychain_service: str


# **Single source of truth for credential names on the Python side.** The
# stores derive their tables from this, so a change here reaches the macOS
# service names, the Linux labels, the env-var fallback and the `configure`
# output at once. The Swift host cannot import it: `KeychainHelper.swift`
# carries a hand-written mirror of `key → keychain_service`, and
# `tests/test_swift_python_contract.py` fails when the two disagree — so a
# change here is a two-file change, and CI says so rather than a user.
CREDENTIALS: dict[str, CredentialSpec] = {
    "anthropic": CredentialSpec("anthropic", "ANTHROPIC_API_KEY", "Bristlenose Anthropic API Key"),
    "openai": CredentialSpec("openai", "OPENAI_API_KEY", "Bristlenose OpenAI API Key"),
    "azure": CredentialSpec("azure", "AZURE_API_KEY", "Bristlenose Azure API Key"),
    "google": CredentialSpec("google", "GOOGLE_API_KEY", "Bristlenose Google Gemini API Key"),
    "miro": CredentialSpec("miro", "MIRO_ACCESS_TOKEN", "Bristlenose Miro Access Token"),
}


def credential_service_name(key: str) -> str:
    """The human-readable keychain name for ``key``.

    Unregistered keys (``miro_refresh``, a test's throwaway) get the same
    derived shape the stores have always used, so they still round-trip.
    """
    spec = CREDENTIALS.get(key)
    if spec:
        return spec.keychain_service
    if key.startswith("anyllm_"):
        # One entry per inner provider, named so Keychain Access says whose it
        # is: "Bristlenose Mistral API Key (any-llm)". Not in CREDENTIALS (and
        # so not in the Swift mirror): the CLI reads these, the app doesn't yet.
        from bristlenose.llm.anyllm import display_name

        return f"Bristlenose {display_name(key[len('anyllm_'):])} API Key (any-llm)"
    return f"Bristlenose {key.title()} API Key"
