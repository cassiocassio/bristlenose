"""Shared LLM-failure classifier — the single source of "what kind of failure?".

Maps a provider API error (an SDK exception, or its status + code + message)
to a semantic :class:`LLMFailureKind`. One vocabulary, one rule set, used by
every place that has to tell the user *why* an LLM call failed:

- the run-failure cause builder (:mod:`bristlenose.run_lifecycle`),
- the API-key preflight (:mod:`bristlenose.preflight.api_key`),
- the CLI failure banner (:mod:`bristlenose.cli`),
- and — mirrored in Swift — the desktop Settings probe (`LLMValidator`) and
  the failed-run row / out-of-credit pill.

Precedence (research-derived, 2025-2026 provider behaviour):

1. the provider's structured error field — OpenAI ``error.code``, Anthropic
   ``error.type``, Gemini ``error.status`` / ``details[].reason``,
2. then a distinguishing **message substring**,
3. then the HTTP status, as a last resort only.

**Never classify Anthropic or OpenAI billing on the HTTP status alone.**
Anthropic serves out-of-credit as a **400** (``invalid_request_error`` +
"credit balance is too low"), NOT the documented 402; OpenAI shares **429**
between billing exhaustion (``insufficient_quota``) and ordinary rate limiting
(``rate_limit_exceeded``). Status code alone conflates both.

Honesty about coverage: ``OUT_OF_CREDIT`` is only emitted where the wire
actually isolates billing death — **Anthropic and OpenAI**, and any provider
answering **402 Payment Required** (OpenRouter and DeepSeek, through any-llm). Azure has no
per-account credit (subscription quota only) and Gemini folds rate-limit,
quota, and free-tier-cap all into one ``RESOURCE_EXHAUSTED`` signal, so their
"you've hit a wall" case classifies as ``RATE_LIMITED`` — we don't fake a
top-up story the provider didn't tell us.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum


class LLMFailureKind(str, Enum):
    """Semantic classification of an LLM API failure."""

    OUT_OF_CREDIT = "out_of_credit"  # billing exhausted; terminal until top-up
    # The key's own spend limit was reached (ChatGPT's per-key "Monthly spend
    # limit"). Terminal like OUT_OF_CREDIT, but adding credit to the account does
    # not lift it: the remedy is raising the limit on that key. Everything that
    # treats OUT_OF_CREDIT as "the key cannot be used until someone acts" treats
    # this the same; only the words and the link differ.
    KEY_SPEND_LIMIT = "key_spend_limit"
    RATE_LIMITED = "rate_limited"  # transient; back off and retry
    INVALID_KEY = "invalid_key"  # auth failed; fix/replace the key
    SERVER_ERROR = "server_error"  # provider 5xx / overloaded; transient
    # The provider doesn't serve the model asked for: retired, deprecated,
    # unknown, or (Azure) no such deployment. Terminal until the model changes.
    MODEL_UNAVAILABLE = "model_unavailable"
    BAD_REQUEST = "bad_request"  # malformed request; NOT billing, NOT the model
    NETWORK = "network"  # couldn't reach the provider
    UNKNOWN = "unknown"


# Provider slugs as used internally (config values, not display names).
_ANTHROPIC = "anthropic"
_OPENAI = "openai"
_AZURE = "azure"
_GOOGLE = "google"
_LOCAL = "local"


@dataclass(frozen=True)
class _Rule:
    """One classification rule. All *specified* signals must match; a rule with
    a ``providers`` set applies only to those providers (or when the provider is
    unknown — best-effort for the generic, provider-less path)."""

    kind: LLMFailureKind
    providers: frozenset[str] | None = None
    code: str | None = None  # regex vs the structured code/type/reason field
    message: str | None = None  # regex vs the error message text
    status: int | None = None
    status_range: tuple[int, int] | None = None
    _code_re: re.Pattern[str] | None = field(default=None, init=False, repr=False)
    _msg_re: re.Pattern[str] | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        if self.code is not None:
            object.__setattr__(self, "_code_re", re.compile(self.code, re.IGNORECASE))
        if self.message is not None:
            object.__setattr__(self, "_msg_re", re.compile(self.message, re.IGNORECASE))

    def matches(
        self, provider: str | None, status: int | None, code: str | None, message: str | None
    ) -> bool:
        if self.providers is not None and provider is not None and provider not in self.providers:
            return False
        specified = False
        if self._code_re is not None:
            specified = True
            if code is None or not self._code_re.search(code):
                return False
        if self._msg_re is not None:
            specified = True
            if message is None or not self._msg_re.search(message):
                return False
        if self.status is not None:
            specified = True
            if status != self.status:
                return False
        if self.status_range is not None:
            specified = True
            lo, hi = self.status_range
            if status is None or not (lo <= status <= hi):
                return False
        return specified  # a rule with no signal never matches


# Ordered MOST-SPECIFIC-FIRST — first match wins. Structured-field rules precede
# message rules precede bare-status rules, per the precedence discipline above.
_RULES: tuple[_Rule, ...] = (
    # --- OUT_OF_CREDIT — Anthropic and OpenAI on their own wires, plus any
    #     provider answering 402 (the provider-agnostic rule below). ---
    # Anthropic: the REAL path is a 400 carrying this message (not the 402).
    _Rule(LLMFailureKind.OUT_OF_CREDIT, providers=frozenset({_ANTHROPIC}),
          message=r"credit balance is too low"),
    # Anthropic documented 402 billing_error (rarer than the 400 path).
    _Rule(LLMFailureKind.OUT_OF_CREDIT, providers=frozenset({_ANTHROPIC}),
          code=r"billing_error"),
    # OpenAI: a key past its own spend limit. Same 429 and same ``type``
    # (insufficient_quota) as an empty account, told apart only by ``code``, so it
    # comes first. Captured 5 Dec 2026 from a real key with a $0.10 hard limit:
    # "Your API key has reached its configured spend limit." The account had
    # money; the key did not.
    _Rule(LLMFailureKind.KEY_SPEND_LIMIT, providers=frozenset({_OPENAI}),
          code=r"\bapi_key_spend_limit_exceeded\b"),
    # OpenAI: 429 disambiguated by code — insufficient_quota is terminal billing.
    _Rule(LLMFailureKind.OUT_OF_CREDIT, providers=frozenset({_OPENAI}),
          code=r"insufficient_quota"),
    _Rule(LLMFailureKind.OUT_OF_CREDIT, providers=frozenset({_OPENAI}),
          message=r"exceeded your current quota"),

    # 402 Payment Required is billing by definition, whoever sends it. OpenRouter
    # and DeepSeek (reached through any-llm) use it for an empty balance; it is
    # the status rule the precedence note above allows, because 402 means
    # nothing else.
    _Rule(LLMFailureKind.OUT_OF_CREDIT, status=402),

    # --- INVALID_KEY ---
    _Rule(LLMFailureKind.INVALID_KEY, providers=frozenset({_ANTHROPIC}),
          code=r"authentication_error"),
    _Rule(LLMFailureKind.INVALID_KEY, providers=frozenset({_OPENAI}),
          code=r"invalid_api_key"),
    _Rule(LLMFailureKind.INVALID_KEY, providers=frozenset({_OPENAI}),
          message=r"incorrect api key provided"),
    # Gemini: malformed key (400) vs unauthorized/leaked key (403) — both "fix key".
    _Rule(LLMFailureKind.INVALID_KEY, providers=frozenset({_GOOGLE}),
          code=r"API_KEY_INVALID"),
    _Rule(LLMFailureKind.INVALID_KEY, providers=frozenset({_GOOGLE}),
          code=r"PERMISSION_DENIED"),
    _Rule(LLMFailureKind.INVALID_KEY, message=r"api key not valid"),
    _Rule(LLMFailureKind.INVALID_KEY, status=401),
    _Rule(LLMFailureKind.INVALID_KEY, status=403),

    # --- MODEL_UNAVAILABLE — the model is retired, deprecated or unknown (R102).
    #     Before the bare-status rules below, which read these 404s as a generic
    #     bad request. Each provider's structured field, with the message where
    #     the field alone also covers a 404 for something that isn't a model. ---
    # Claude: 404 not_found_error, message "model: <id>".
    _Rule(LLMFailureKind.MODEL_UNAVAILABLE, providers=frozenset({_ANTHROPIC}),
          code=r"not_found_error", message=r"\bmodel\b"),
    # ChatGPT: model_not_found, for an unknown model and a deprecated one alike.
    _Rule(LLMFailureKind.MODEL_UNAVAILABLE, providers=frozenset({_OPENAI, _AZURE}),
          code=r"model_not_found"),
    # Azure: the deployment name (the model, as Azure sees it) doesn't exist.
    _Rule(LLMFailureKind.MODEL_UNAVAILABLE, providers=frozenset({_AZURE}),
          code=r"DeploymentNotFound"),
    # Gemini: 404 NOT_FOUND, "models/<id> is not found for API version …". The
    # status word alone: generate_content has nothing else to not find.
    _Rule(LLMFailureKind.MODEL_UNAVAILABLE, providers=frozenset({_GOOGLE}),
          code=r"\bNOT_FOUND\b"),
    # Ollama: "model 'x' not found" / 'model "x" not found, try pulling it first'.
    _Rule(LLMFailureKind.MODEL_UNAVAILABLE, providers=frozenset({_LOCAL}),
          message=r"\bmodel ['\"][^'\"]+['\"] not found"),
    # Provider-less wording, for any-llm and the generic path: OpenAI-compatible
    # servers repeat OpenAI's sentence.
    _Rule(LLMFailureKind.MODEL_UNAVAILABLE,
          message=r"\bthe model `[^`]+` (does not exist|has been deprecated)"),
    # OpenRouter (through any-llm), for an id it has no endpoint for. Not its
    # "No endpoints found matching your data policy", which is a setting.
    _Rule(LLMFailureKind.MODEL_UNAVAILABLE, message=r"\bno endpoints found for \S"),

    # --- RATE_LIMITED — includes Azure quota + Gemini RESOURCE_EXHAUSTED, which
    #     the wire does not separate from billing; classified honestly as rate. ---
    _Rule(LLMFailureKind.RATE_LIMITED, providers=frozenset({_OPENAI}),
          code=r"rate_limit_exceeded"),
    _Rule(LLMFailureKind.RATE_LIMITED, providers=frozenset({_ANTHROPIC}),
          code=r"rate_limit_error"),
    _Rule(LLMFailureKind.RATE_LIMITED, providers=frozenset({_GOOGLE}),
          code=r"RESOURCE_EXHAUSTED"),
    _Rule(LLMFailureKind.RATE_LIMITED, message=r"rate limit|exceeded token rate limit"),
    _Rule(LLMFailureKind.RATE_LIMITED, status=429),

    # --- SERVER_ERROR — provider-side, transient. ---
    _Rule(LLMFailureKind.SERVER_ERROR, providers=frozenset({_ANTHROPIC}),
          code=r"overloaded_error"),
    _Rule(LLMFailureKind.SERVER_ERROR, status=529),
    _Rule(LLMFailureKind.SERVER_ERROR, status_range=(500, 599)),

    # --- BAD_REQUEST — a real client error (a malformed body, a refused
    #     parameter; a missing model is MODEL_UNAVAILABLE above). Last
    #     so a credit-400 / gemini-key-400 is caught above, not swallowed here. ---
    _Rule(LLMFailureKind.BAD_REQUEST, status_range=(400, 499)),
)


def classify_llm_failure(
    provider: str | None = None,
    *,
    status: int | None = None,
    error_code: str | None = None,
    message: str | None = None,
    provider_signature: bool | None = None,
) -> LLMFailureKind:
    """Classify an LLM failure from its structured signals.

    ``provider_signature`` says whether the reply was the provider's own: ``True``
    (its JSON error shape), ``False`` (positive evidence it was something else, such
    as an HTML block page from a proxy), or ``None`` (not known: today's behaviour,
    and the answer for any-llm, for an exception with no body, and for a log written
    before the field existed). When it is ``False`` the answer is ``UNKNOWN``: a proxy's
    403 is not "your key was rejected", its 502 is not "Claude is unavailable", and a page
    that quotes "rate limit" is not a rate limit.

    ``provider`` is the internal slug (``anthropic`` / ``openai`` / ``azure`` /
    ``google``); ``None`` runs the rules provider-agnostically (best-effort,
    used by the generic exception path that doesn't know the provider).
    ``error_code`` is the provider's structured discriminator (OpenAI
    ``error.code``, Anthropic ``error.type``, Gemini ``error.status`` or
    ``details[].reason``). Returns :attr:`LLMFailureKind.UNKNOWN` if nothing
    matches.
    """
    if provider_signature is False:
        # Positive evidence the reply was someone else's (a proxy's page): its status
        # and its words are the proxy's, so nothing here says anything about the provider.
        return LLMFailureKind.UNKNOWN
    for rule in _RULES:
        if rule.matches(provider, status, error_code, message):
            return rule.kind
    return LLMFailureKind.UNKNOWN


def classify_exception(provider: str | None, exc: BaseException) -> LLMFailureKind:
    """Classify from a (possibly SDK) exception by extracting status/code/message.

    Best-effort field extraction across the Anthropic / OpenAI / Google SDK
    exception shapes — they all expose an HTTP status and a structured body,
    just under different attribute names. Falls back to ``str(exc)`` for the
    message so the substring rules still fire on a wrapped/stringified error.

    any-llm (``provider="anyllm"``) wraps fifty providers' errors; it is read by
    :func:`bristlenose.llm.anyllm.classify`, which unwraps the provider's own
    exception first.
    """
    if provider == "anyllm":
        from bristlenose.llm.anyllm import classify

        return classify(exc)  # type: ignore[no-any-return]
    return classify_fields(provider, exc)


def sdk_error_text(exc: BaseException) -> str:
    """An SDK error's message, with the server's own words from its body.

    openai 3.26 built ``str(exc)`` as "Error code: 404 - {body}"; by 3.60 it is
    "Error code: 404" alone, and the words stay in ``exc.body``: a string when
    the envelope's ``error`` is one (Ollama's ``{"error": "model 'x' not
    found"}``), otherwise a dict. Every match on a provider's own words reads
    through here, or a fresh install, which gets the newer SDK, stops
    recognising them (CI, 28 Nov 2026: Ollama's model-not-found and the MLX
    runner's 501 went unrecognised).
    """
    import json

    text = str(exc) or exc.__class__.__name__
    body = getattr(exc, "body", None)
    detail = ""
    if isinstance(body, str):
        detail = body
    elif isinstance(body, dict):
        inner = body.get("error", body)
        message = inner.get("message") if isinstance(inner, dict) else inner
        detail = message if isinstance(message, str) else json.dumps(body, default=str)
    if detail and detail not in text:
        text = f"{text} - {detail}"
    return text


def classify_fields(provider: str | None, exc: BaseException) -> LLMFailureKind:
    """:func:`classify_exception`'s field extraction, without any routing."""
    status = _extract_status(exc)
    code = _extract_code(exc)
    message = sdk_error_text(exc)
    kind = classify_llm_failure(
        provider,
        status=status,
        error_code=code,
        message=message,
        provider_signature=extract_provider_signature(exc, status),
    )
    if kind is LLMFailureKind.UNKNOWN and status is None and provider != _LOCAL:
        # No reply at all: the call never reached the provider's server. Decided by the
        # transport class down the exception chain, never by the words (an SDK's text
        # for a dropped connection varies); a reply with a status is not this.
        from bristlenose.llm.anyllm import is_network_error

        if is_network_error(exc):
            return LLMFailureKind.NETWORK
    return kind


def extract_provider_signature(exc: BaseException, status: int | None = None) -> bool | None:
    """Whether the reply behind ``exc`` was the provider's own.

    ``True`` when the body is the provider's JSON error shape: the Anthropic
    ``{"type": "error"}`` envelope, a mapping with an ``error`` object, or the inner error
    object the OpenAI SDK hands over (a string ``type`` and a string ``message``). ``False``
    only on positive evidence of another sender: an HTML content type, or a body that is
    HTML. ``None`` otherwise, which keeps today's behaviour. A ``request-id`` header alone
    is deliberately not a signature (proxies and gateways add and forward it), and a body's
    Python type is not evidence either: the OpenAI SDK unwraps ``{"error": "text"}`` to a
    bare string, and that is the provider's reply.
    """
    if status is None:
        return None
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict) or body.get("type") == "error":
            return True
        if isinstance(body.get("type"), str) and isinstance(body.get("message"), str):
            return True
    resp = getattr(exc, "response", None)
    headers = getattr(resp, "headers", None)
    ctype = ""
    try:
        ctype = str(headers.get("content-type", "")).lower() if headers is not None else ""
    except Exception:
        ctype = ""
    if "html" in ctype:
        return False
    if isinstance(body, str) and body.lstrip()[:1] == "<":
        return False
    return None


def _extract_status(exc: BaseException) -> int | None:
    """Pull an HTTP status from common SDK exception attributes."""
    for attr in ("status_code", "code", "http_status"):
        val = getattr(exc, attr, None)
        if isinstance(val, int):
            return val
        if isinstance(val, str) and val.isdigit():
            return int(val)
    resp = getattr(exc, "response", None)
    status = getattr(resp, "status_code", None)
    return status if isinstance(status, int) else None


def _extract_code(exc: BaseException) -> str | None:
    """Pull the provider's structured error code/type/reason from an SDK exc.

    Anthropic exposes ``.body["error"]["type"]``; OpenAI exposes ``.code`` and
    ``.type``; Gemini surfaces ``status`` / ``details[].reason``. We concatenate
    whatever's present so the code-regex rules can match any of them.
    """
    parts: list[str] = []
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):
            for key in ("type", "code", "status", "reason"):
                val = err.get(key)
                if isinstance(val, str):
                    parts.append(val)
            details = err.get("details")
            if isinstance(details, list):
                for d in details:
                    if isinstance(d, dict) and isinstance(d.get("reason"), str):
                        parts.append(d["reason"])
    for attr in ("code", "type"):
        val = getattr(exc, attr, None)
        if isinstance(val, str):
            parts.append(val)
    # google-genai's ``APIError`` has no ``body``: the status word ("NOT_FOUND",
    # "RESOURCE_EXHAUSTED") is ``.status``, and ``.code`` is the HTTP status.
    status_word = getattr(exc, "status", None)
    if isinstance(status_word, str) and not status_word.isdigit():
        parts.append(status_word)
    return " ".join(parts) if parts else None
