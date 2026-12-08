"""Normalise provider/model strings to a (family, major) cohort key.

Telemetry rows carry the raw response model string from the provider
(e.g. ``claude-sonnet-4-20250514``, ``gpt-4o-2024-08-06``). For cohort
lookup we need a stable key that survives minor model revisions —
``(family, major)`` like ``("claude-sonnet", "4")``.

Pure stdlib, no SDK imports. Table-driven per provider; unknown
providers raise ``ValueError``.
"""

from __future__ import annotations

import re
from typing import Any

_KNOWN_PROVIDERS = frozenset({"anthropic", "openai", "azure", "google", "local", "anyllm"})

# Anthropic: claude-<family>-<major>[-<date>]
# e.g. claude-sonnet-4-20250514 → ("claude-sonnet", "4")
#      claude-opus-4-7         → ("claude-opus", "4")
#      claude-haiku-4-5        → ("claude-haiku", "4")
_ANTHROPIC_RE = re.compile(
    r"^claude-(?P<family>opus|sonnet|haiku)-(?P<major>\d+)",
    re.IGNORECASE,
)

# OpenAI: gpt-<major>[suffix][-<date>]
# e.g. gpt-4o, gpt-4o-mini → ("gpt-4o", "4") / ("gpt-4o-mini", "4")
#      gpt-5, gpt-5-mini   → ("gpt-5", "5")
#      o1, o3-mini          → ("o1", "1") / ("o3-mini", "3")
_OPENAI_GPT_RE = re.compile(
    r"^(?P<family>gpt-\d+[a-z]*(?:-mini|-nano|-turbo)?)(?:-\d{4}-\d{2}-\d{2})?$",
    re.IGNORECASE,
)
_OPENAI_O_RE = re.compile(
    r"^(?P<family>o\d+(?:-mini|-pro)?)(?:-\d{4}-\d{2}-\d{2})?$",
    re.IGNORECASE,
)
_OPENAI_MAJOR_RE = re.compile(r"(\d+)")
# OpenAI's tiered names: gpt-<major>[.<minor>]-<tier>[-<date>]
# e.g. gpt-6.1-terra → ("gpt-terra", "6"), gpt-6-luna → ("gpt-luna", "6"),
#      gpt-5.6-sol → ("gpt-sol", "5"). Until 8 Dec 2026 these fell through to
#      (whole name, "0"), so a gpt-6.2-terra would have found none of
#      gpt-6.1-terra's rows (the minor revision the key exists to survive).
_OPENAI_TIER_RE = re.compile(
    r"^gpt-(?P<major>\d+)(?:\.\d+)?-(?P<tier>[a-z]+)(?:-\d{4}-\d{2}-\d{2})?$",
    re.IGNORECASE,
)

# Google: gemini-<major>.<minor>-<family>[-...]
# e.g. gemini-2.5-pro → ("gemini-pro", "2")
#      gemini-2.5-flash → ("gemini-flash", "2")
#      gemini-1.5-pro → ("gemini-pro", "1")
#      gemini-4-hydrogen → ("gemini-hydrogen", "4")  (Gemini 4 names have no minor)
_GEMINI_RE = re.compile(
    r"^gemini-(?P<major>\d+)(?:\.\d+)?-"
    r"(?P<family>pro|flash|ultra|nano|hydrogen|neon|carbon|argon)",
    re.IGNORECASE,
)

# Local (Ollama): <name>[:<tag>]
# e.g. llama3.2:3b → ("llama", "3")
#      mistral:7b → ("mistral", "0")
#      qwen2.5:7b → ("qwen", "2")
_LOCAL_RE = re.compile(
    r"^(?P<family>[a-z]+)(?P<major>\d+)?",
    re.IGNORECASE,
)


def normalise_model(provider: str, response_model: str) -> tuple[str, str]:
    """Return a stable ``(family, major)`` cohort key.

    Args:
        provider: Canonical provider name — one of
            ``anthropic``, ``openai``, ``azure``, ``google``, ``local``,
            ``anyllm``.
        response_model: The provider's response-side model string
            (post-aliasing, post-deployment-resolution).

    Returns:
        ``(family, major)`` — both strings, both lowercase.

    Raises:
        ValueError: If ``provider`` is not a known provider.
    """
    if provider not in _KNOWN_PROVIDERS:
        msg = f"unknown provider {provider!r}"
        raise ValueError(msg)

    model = response_model.strip()
    if not model:
        return ("unknown", "0")

    if provider == "anthropic":
        m = _ANTHROPIC_RE.match(model)
        if m:
            return (f"claude-{m.group('family').lower()}", m.group("major"))
        return (model.lower(), "0")

    if provider == "openai":
        tier = _OPENAI_TIER_RE.match(model)
        if tier and tier.group("tier").lower() not in ("mini", "nano", "turbo"):
            return (f"gpt-{tier.group('tier').lower()}", tier.group("major"))
        m = _OPENAI_GPT_RE.match(model) or _OPENAI_O_RE.match(model)
        if m:
            family = m.group("family").lower()
            major_match = _OPENAI_MAJOR_RE.search(family)
            major = major_match.group(1) if major_match else "0"
            return (family, major)
        return (model.lower(), "0")

    if provider == "azure":
        # Deployment names are user-defined opaque strings.
        # Treat the whole string as the family; major is "0".
        return (model.lower(), "0")

    if provider == "anyllm":
        # provider:model through any-llm — fifty providers' naming schemes, none
        # ours to parse. Opaque, like Azure; the inner provider stays in the key
        # so Mistral and OpenRouter rows never share a cohort.
        return (model.lower(), "0")

    if provider == "google":
        m = _GEMINI_RE.match(model)
        if m:
            return (f"gemini-{m.group('family').lower()}", m.group("major"))
        return (model.lower(), "0")

    # local (Ollama)
    # Quantisation/size tag (`:3b`, `:8b`) materially changes token throughput
    # and cost, so it is part of the cohort key — encoded into family.
    base, _, tag = model.partition(":")
    size_suffix = f"-{tag.lower()}" if tag else ""
    m = _LOCAL_RE.match(base)
    if m:
        family = m.group("family").lower() + size_suffix
        major = m.group("major") or "0"
        return (family, major)
    return (base.lower() + size_suffix, "0")


def cohort_key(row: dict[str, Any]) -> tuple[str, str]:
    """A telemetry row's ``(family, major)`` under today's normaliser.

    A row carries the key its run computed, and the normaliser learns new
    names over time (``gemini-4-hydrogen`` on 2 Dec 2026, the GPT-6 tier names
    on 8 Dec), so the stored key goes stale. Recompute it from the row's own
    provider and model, the way telemetry does (any-llm on the request model),
    and use the stored one only when the row names no model or an unknown
    provider. Shared by the forecast's project-log scan and
    ``scripts/regenerate-cohort-baselines.py``, so the two never disagree.
    """
    provider = str(row.get("gen_ai.system", ""))
    request = row.get("gen_ai.request.model")
    response = row.get("gen_ai.response.model")
    model = request if provider == "anyllm" else (response or request)
    if provider in _KNOWN_PROVIDERS and isinstance(model, str) and model:
        return normalise_model(provider, model)
    return str(row.get("model_family", "")), str(row.get("model_major", ""))

