"""Per-provider URLs, minimums, and recovery copy for the API-key preflight.

Code-owned (English) per finding 31 design call: URLs, billing-minimum dollar
amounts, and the "auto-recharge vs. consume-credit" semantics are factual
provider properties — they shouldn't be translated. Translatable chrome
(intro line, "Bristlenose will wait here", per-step verbs) goes through
``i18n.t()`` in :mod:`bristlenose.preflight.api_key`.

Drift is policed by the quarterly-drift cron (`trig_01BtVXKG5hBnhPF4bGwR78CR`)
which walks these URLs and confirms the minimums + flow descriptions still
hold. The cron is already armed; it activates when this module exists.

Coverage scope: all five providers (anthropic, openai, azure, google,
local) get rich error-class translations. Azure / Google / Local don't
have credit-balance billing (subscription / GCP-billed / free) so their
``billing_url`` and ``minimum_note`` are honest about that rather than
faking a top-up flow.
"""

from __future__ import annotations

from dataclasses import dataclass

from rich.markup import escape as _rich_escape

from bristlenose.i18n import t


@dataclass(frozen=True)
class ProviderBilling:
    """Static per-provider billing facts referenced by recovery copy."""

    display_name: str
    console_url: str
    keys_url: str
    billing_url: str
    minimum_usd: float
    minimum_note: str  # e.g. "auto-recharge off by default; manual top-up funds the credit balance"


_BILLING: dict[str, ProviderBilling] = {
    "anthropic": ProviderBilling(
        display_name="Claude",
        console_url="https://platform.claude.com/",
        keys_url="https://platform.claude.com/settings/keys",
        billing_url="https://platform.claude.com/settings/billing",
        # Anthropic's billing help page (support.claude.com, "How do I pay for
        # my Claude API usage?", checked 21 Nov 2026) states no minimum purchase.
        minimum_usd=0.0,
        minimum_note=(
            "A Claude Pro subscription does not fund API usage. The API has "
            "its own credit balance, bought at Billing → Buy credits."
        ),
    ),
    "openai": ProviderBilling(
        display_name="ChatGPT",
        console_url="https://platform.openai.com/",
        keys_url="https://platform.openai.com/api-keys",
        billing_url="https://platform.openai.com/settings/organization/billing/overview",
        # help.openai.com "Setting up and managing prepaid API billing":
        # "The minimum purchase is $5" (checked 21 Nov 2026).
        minimum_usd=5.0,
        minimum_note=(
            "$5 minimum credit purchase. A ChatGPT Plus/Pro subscription "
            "does not fund API usage. The API has its own credit balance, "
            "bought at Billing → Buy credits."
        ),
    ),
    "azure": ProviderBilling(
        display_name="Azure OpenAI",
        console_url="https://portal.azure.com/",
        keys_url="https://portal.azure.com/",
        billing_url="https://portal.azure.com/",
        minimum_usd=0.0,
        minimum_note=(
            "Azure OpenAI is billed through your Azure subscription, not a "
            "credit balance. Check usage and quotas in the Azure portal."
        ),
    ),
    "google": ProviderBilling(
        display_name="Gemini",
        console_url="https://console.cloud.google.com/",
        keys_url="https://aistudio.google.com/apikey",
        billing_url="https://aistudio.google.com/billing",
        # aistudio.google.com/docs/billing: new paid accounts default to
        # prepaid credits, "The minimum purchase is $5" (checked 21 Nov 2026);
        # some older accounts are still on monthly billing.
        minimum_usd=5.0,
        minimum_note=(
            "Gemini API credits are bought in advance at Billing → Buy "
            "credits ($5 minimum). Some older accounts are billed monthly "
            "through Google Cloud instead."
        ),
    ),
    "local": ProviderBilling(
        display_name="Local",
        console_url="https://ollama.com/",
        keys_url="https://ollama.com/",
        billing_url="https://ollama.com/",
        minimum_usd=0.0,
        minimum_note="Local models run via Ollama on this machine — no billing.",
    ),
}


def billing_for(provider: str) -> ProviderBilling | None:
    """Return the billing facts for a provider, or None if no rich support."""
    return _BILLING.get(provider)


# Error-class catalogue — single source of truth for the recovery messages
# the preflight emits when an LLM provider call fails during validation.
#
# Keys are the four buckets finding 24 calls out:
#   - "invalid_key"       — auth failure (bad key, deleted key, wrong project)
#   - "billing_empty"     — key valid, balance zero (provider-specific status codes)
#   - "key_spend_limit"   — key valid, its own spend limit reached (ChatGPT)
#   - "model_unavailable" — key valid, requested model not enabled for this org
#   - "rate_limit"        — too many requests; retry later
#
# Generic message returned for unknown / fall-through cases.
GENERIC_RECOVERY = (
    "Provider says: {message}.\n"
    "If this looks like a credit-balance issue, top up at the provider's "
    "billing console and re-run."
)


def recovery_message(
    provider: str,
    error_class: str,
    raw_message: str = "",
    *,
    provider_display: str = "",
    host: str | None = None,
    in_configure: bool = False,
) -> str:
    """Return the recovery copy for a (provider, error_class) tuple.

    ``in_configure`` is True when the copy is shown inside ``configure`` itself,
    which then asks for the key: telling the user to run that command is noise.

    Translatable prose comes from ``preflight.api_key.*`` via :mod:`bristlenose.i18n`;
    URLs and the ``minimum_note`` are code-owned in :data:`_BILLING` and
    interpolated. Falls through to a generic key for unknown error classes.

    Per-provider override keys (Azure deployment-name copy, Local
    server-down / model-not-pulled, Google Cloud-console copy) take
    precedence over the four-bucket defaults when present.
    """
    facts = billing_for(provider)

    # raw_message is provider-controlled text (``str(exc)`` from an SDK
    # exception). Escape Rich markup before interpolating: a hostile or
    # MITM'd provider response can embed ``[link=…]`` OSC-8 hyperlinks
    # or other markup that Rich would render in the user's terminal.
    safe_message = _rich_escape(raw_message) if raw_message else "no message"

    # ``network`` errors are provider-agnostic except for local Ollama,
    # where "connect refused" is "ollama isn't running" with a specific fix.
    if provider == "anyllm":
        return _anyllm_message(
            error_class, raw_message, provider_display or "The provider", host=host,
            in_configure=in_configure,
        )

    if error_class == "network":
        if provider == "local":
            return t(
                "preflight.api_key.local_server_down",
                message=safe_message,
            )
        return t("preflight.api_key.network", message=safe_message)

    if facts is None or error_class not in {
        "invalid_key", "billing_empty", "key_spend_limit", "model_unavailable", "rate_limit",
    }:
        return t("preflight.api_key.generic", message=safe_message)

    # Per-provider overrides — Azure portal deployment-name, Google
    # Cloud-console for tier-gate / billing-disabled, Local pull copy.
    override_key: str | None = None
    if provider == "azure" and error_class == "model_unavailable":
        override_key = "preflight.api_key.azure_deployment_unavailable"
    elif provider == "google" and error_class == "model_unavailable":
        override_key = "preflight.api_key.google_model_unavailable"
    elif provider == "local" and error_class == "model_unavailable":
        override_key = "preflight.api_key.local_model_not_pulled"

    if override_key is not None:
        return t(
            override_key,
            provider_display=facts.display_name,
            keys_url=facts.keys_url,
            billing_url=facts.billing_url,
            console_url=facts.console_url,
            minimum_note=facts.minimum_note,
            message=safe_message,
        )

    # Note: Azure never produces ``billing_empty`` — Azure OpenAI is billed
    # through the Azure subscription, not a credit pool (the validator
    # routes 429s to ``rate_limit`` unconditionally). The mapping is kept
    # complete for symmetry; the Azure branch is unreachable in practice.
    key = {
        "invalid_key": "preflight.api_key.rejected_invalid_key",
        "billing_empty": "preflight.api_key.no_credit",
        # The key's own spend limit (ChatGPT): raise it on the keys page, since
        # topping up the account does not lift it.
        "key_spend_limit": "preflight.api_key.key_spend_limit",
        "model_unavailable": "preflight.api_key.model_unavailable",
        "rate_limit": "preflight.api_key.rate_limit",
    }[error_class]
    return t(
        key,
        provider_display=facts.display_name,
        keys_url=facts.keys_url,
        billing_url=facts.billing_url,
        console_url=facts.console_url,
        minimum_note=facts.minimum_note,
    )


def _anyllm_message(
    error_class: str, raw_message: str, name: str, *, host: str | None = None,
    in_configure: bool = False,
) -> str:
    """Recovery copy for a provider reached through any-llm.

    ``name`` is that provider ("Mistral"), never the library. ``host`` is the
    model's host behind a gateway when that host failed (``upstream_busy`` /
    ``upstream_failed``): its name, or "" when the gateway didn't give one. There is no
    billing or keys URL to give (we hold none for the long tail), and the
    provider's words are cut to a readable length: a gateway relays whatever its
    upstream sends, a whole HTML error page included.
    """
    # Printable characters only: a provider's SDK can append the raw response
    # body (mistralai's SDKError does), and an escape sequence in it would reach
    # the terminal. Markup is escaped below; this is the control-code half.
    said = "".join(ch for ch in " ".join(raw_message.split()) if ch.isprintable())
    if len(said) > 300:
        said = said[:300].rstrip() + "…"
    said = _rich_escape(said) if said else "no message"
    key = {
        "invalid_key": "preflight.api_key.anyllm_invalid_key",
        "billing_empty": "preflight.api_key.anyllm_no_credit",
        "model_unavailable": "preflight.api_key.anyllm_model_unavailable",
        "rate_limit": "preflight.api_key.anyllm_rate_limit",
        "network": "preflight.api_key.network",
        "upstream_busy": "preflight.api_key.anyllm_upstream_busy",
        "upstream_failed": "preflight.api_key.anyllm_upstream_failed",
    }.get(error_class, "preflight.api_key.anyllm_generic")
    host_name = (
        _rich_escape(host) if host else t("preflight.api_key.anyllm_unnamed_host")
    )
    copy = t(key, provider_display=name, message=said, host=host_name)
    if error_class == "invalid_key" and not in_configure:
        copy += "\n" + t("preflight.api_key.anyllm_store_new_key")
    return copy


# Legacy export kept for tests that asserted the literal default template.
# New code should call ``recovery_message`` which routes through i18n.
