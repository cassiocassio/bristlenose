"""Multi-provider LLM client with structured output support."""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import re
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, TypeVar, cast

from pydantic import BaseModel, ValidationError

if TYPE_CHECKING:
    # Type-only imports — keeps the lazy-import discipline (SDKs are imported
    # inside the methods that use them) while letting annotations name them.
    import anthropic
    import openai
    from anthropic.types import MessageParam, ToolChoiceParam, ToolParam
    from google import genai
    from openai.types.chat import ChatCompletionMessageParam
    from openai.types.chat.completion_create_params import ResponseFormat

from bristlenose.config import BristlenoseSettings
from bristlenose.llm import telemetry
from bristlenose.llm.pricing import PRICE_TABLE_VERSION
from bristlenose.llm.prompts import PromptTemplate
from bristlenose.llm.refusal_report import report_refusal
from bristlenose.llm.structured import (
    anthropic_strict_schema,
    drop_nulls,
    openai_strict_schema,
    repair_candidates,
    salvage_items,
)

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


def _repo_relative_prompt_path(template: PromptTemplate) -> str:
    """Return the prompt file path as a repo-relative string.

    Absolute paths leak the OS username (`/Users/<who>/...`) into the JSONL
    log; the prompts directory is fixed by the package layout, so emit the
    canonical repo-relative form instead.
    """
    return f"bristlenose/llm/prompts/{template.path.name}"


# ---------------------------------------------------------------------------
# Gemini schema helpers
# ---------------------------------------------------------------------------


def _flatten_schema_for_gemini(schema: dict[str, Any]) -> dict[str, Any]:
    """Flatten a Pydantic JSON schema for Gemini's native structured output.

    Gemini's ``response_schema`` may not support JSON Schema ``$ref`` pointers
    or ``anyOf`` unions with null.  This function:

    1. Inlines all ``$defs`` / ``$ref`` references.
    2. Converts ``anyOf``-with-null (``[{"type": "string"}, {"type": "null"}]``)
       to the non-null branch (Gemini returns "" instead of null).
    3. Removes the top-level ``$defs`` key after inlining.
    4. Strips ``title`` annotations (Gemini ignores them, but they bloat the schema),
       never a PROPERTY named ``title``: dropping that left it in ``required``
       and Gemini refused the whole schema (the guide parse, 28 Nov 2026).

    The returned schema is a deep copy — the original is not modified.
    """
    schema = copy.deepcopy(schema)
    defs = schema.pop("$defs", {})

    def _resolve(node: object, property_map: bool = False) -> object:
        """Recursively resolve $ref pointers and simplify anyOf-with-null.

        ``property_map`` is True for the value of a ``properties`` key, whose keys
        are field names, not schema keywords.
        """
        if isinstance(node, dict):
            # Resolve $ref
            if "$ref" in node:
                ref_path: str = node["$ref"]
                # Only handle local #/$defs/Name references
                if ref_path.startswith("#/$defs/"):
                    def_name = ref_path[len("#/$defs/"):]
                    if def_name in defs:
                        return _resolve(copy.deepcopy(defs[def_name]))
                return node  # unresolvable ref — leave as-is

            # Simplify anyOf with null
            if "anyOf" in node:
                variants = node["anyOf"]
                non_null = [v for v in variants if v != {"type": "null"}]
                if len(non_null) == 1 and len(variants) == 2:
                    # anyOf: [{"type": "string"}, {"type": "null"}] → {"type": "string"}
                    merged = {**node}
                    del merged["anyOf"]
                    resolved = _resolve(non_null[0])
                    # A schema variant is an object, and _resolve returns one for one.
                    assert isinstance(resolved, dict)
                    merged.update(resolved)
                    merged.pop("default", None)  # remove null default
                    return merged

            # Recurse into all dict values. In a properties map every key is a
            # field name and stays; elsewhere "title" is an annotation and goes.
            if property_map:
                return {k: _resolve(v) for k, v in node.items()}
            return {
                k: _resolve(v, property_map=(k == "properties"))
                for k, v in node.items()
                if k != "title"
            }

        if isinstance(node, list):
            return [_resolve(item) for item in node]

        return node

    return _resolve(schema)  # type: ignore[return-value]


# Per-model output-token ceilings. The default `llm_max_tokens` (64000) fits
# Claude (hard cap 64000) but exceeds what some models accept as `max_tokens` —
# gpt-4o / gpt-4o-mini cap completion at 16384 and 400 ("max_tokens is too
# large") if asked for more. Requests are clamped to this ceiling so a default
# tuned for one provider doesn't hard-fail another (the desktop injects no
# max_tokens override, so the config default reaches every provider verbatim).
# Models absent here are not clamped. Keep in sync with provider docs.
_MODEL_MAX_OUTPUT_TOKENS: dict[str, int] = {
    "gpt-4o": 16384,
    "gpt-4o-mini": 16384,
    # The dated snapshots `_OPENAI_LEGACY_PARAMS` sends `max_tokens` to: absent here,
    # they were asked for 64000 and refused, and the ChatGPT path has no ceiling learning.
    "gpt-4o-2024-08-06": 16384,
    "gpt-4o-mini-2024-07-18": 16384,
}


# The thinking level a Gemini model is asked for, where its own default costs
# too much. Gemini 4 Hydrogen thinks at "high" unless told otherwise, and its
# thinking shares the output cap: on all ten FOSSDA interviews (2 Dec 2026)
# high cost $6.86, cut two extraction replies off at 64k tokens and took 21½
# min; medium cost $3.25, cut none off and took 8½ min, with every quote
# verbatim. Low was cheaper still but its quotes were thinner and 13% stitched.
# Models absent here get no thinking setting, as before.
# docs/research/gemini-4-hydrogen-2026-12.md.
_GEMINI_THINKING_LEVEL: dict[str, str] = {
    "gemini-4-hydrogen": "MEDIUM",
}


def _clamp_max_tokens(model: str, requested: int) -> int:
    """Clamp requested output tokens to the model's known ceiling (if any)."""
    cap = _MODEL_MAX_OUTPUT_TOKENS.get(model)
    return min(requested, cap) if cap else requested


# An Azure request model is the customer's own DEPLOYMENT name ("prod-eastus"), so
# the table above cannot know its ceiling: a gpt-4.1-mini deployment was sent the
# 64000 default and Azure answered 400 (observed live 12 Nov 2026, both hosts):
#   code `invalid_value`: "max_tokens is too large: 64000. This model supports at
#   most 32768 completion tokens, whereas you provided 64000."
# The refusal names the ceiling, so it is read from there instead of kept in a table
# that would need a row per model and per deployment name. Only the wording seen
# live is matched; anything else is not a ceiling and is raised as before.
_AZURE_CEILING_RE = re.compile(
    r"max_tokens is too large: \d+\. This model supports at most (\d+) completion tokens"
)

# (endpoint, deployment) -> the ceiling Azure named. Process-local and never expires: the run
# does not re-learn what the preflight (a different client in the SAME process) learned, but
# `bristlenose doctor` is its own process, so what it learns does not reach a run.
_azure_ceilings: dict[tuple[str, str], int] = {}


def azure_error_message(exc: BaseException) -> str:
    """An SDK error's own message.

    The openai SDK unwraps the response's `error` envelope, so `exc.body` is normally the
    inner dict `{code, message, param, type}` (checked against openai 3.26); the wrapped
    form `{"error": {...}}` is read too. Otherwise `str(exc)`, which embeds the whole body.
    """
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        error = body.get("error")
        inner = error if isinstance(error, dict) else body
        message = inner.get("message")
        if isinstance(message, str):
            return message
    return str(exc)


def azure_output_ceiling(message: str | None, requested: int) -> int | None:
    """The completion-token ceiling Azure names in a "max_tokens is too large" refusal.

    None for any other message, and for a ceiling that is not below what was asked for
    (retrying at the same value would only repeat the refusal).
    """
    if not message or requested <= 0:
        return None
    match = _AZURE_CEILING_RE.search(message)
    if match is None:
        return None
    ceiling = int(match.group(1))
    return ceiling if 0 < ceiling < requested else None


def _azure_ceiling_key(endpoint: str, deployment: str) -> tuple[str, str]:
    return (endpoint.strip().rstrip("/").lower(), deployment)


def remember_azure_ceiling(endpoint: str, deployment: str, ceiling: int) -> None:
    """Keep a ceiling Azure named, for this process."""
    _azure_ceilings[_azure_ceiling_key(endpoint, deployment)] = ceiling


def learned_azure_ceiling(endpoint: str, deployment: str) -> int | None:
    """The ceiling already learned for this deployment in this process, if any."""
    return _azure_ceilings.get(_azure_ceiling_key(endpoint, deployment))


def forget_azure_ceilings() -> None:
    """Drop every learned ceiling (tests)."""
    _azure_ceilings.clear()


def _validate_repairing(
    data: Any,
    response_model: type[T],
    *,
    provider: str,
    model: str,
) -> T:
    """Validate, and on failure try the payload re-readings in ``repair_candidates``.

    ONLY FOR PROVIDERS THAT MAKE NO SHAPE GUARANTEE. Anthropic's tool-use and
    Gemini's ``response_schema`` both *describe* the shape and neither enforces
    it at decode time, so a well-formed request can still return a malformed
    object -- measured on ``claude-sonnet-5`` at quote-clustering (2/2 passes)
    and thematic-grouping (1/2), after transcription and every per-session quote
    call had already been paid for.

    Deliberately NOT used on OpenAI or Azure. Those go through strict Structured
    Outputs, where the API itself guarantees the shape, so a validation failure
    there is a real break in the contract and repairing it would hide exactly the
    regression we would need to see. Ollama is asked for the schema
    (``json_schema``, falling back to ``json_object``) and retries with a turn naming
    what was wrong, which is a different remedy; only its LAST attempt comes here, so
    a session loses one broken quote, not all of them (owner call 56).

    A repair is a WARNING, never silent. A provider quietly degrading its output
    shape is a thing to notice, not a thing to absorb -- the repair buys the
    researcher their run, and the log line is what says the run needed buying.

    Last resort, for a model that opts in (``salvage_items``): keep the list
    items that validate and leave out the rest. Decided 23 Oct 2026: a quote is
    evidence, and one quote missing a field must not cost the session the other
    twenty-nine. The count rides on the result for the stage to report.
    """
    try:
        return response_model.model_validate(data)
    except ValidationError as first_error:
        for what, candidate in repair_candidates(data, response_model):
            try:
                repaired = response_model.model_validate(candidate)
            except ValidationError:
                continue
            logger.warning(
                "llm_shape_repair | provider=%s | model=%s | schema=%s | repair=%s",
                provider, model, response_model.__name__, what,
            )
            return repaired
        salvaged = salvage_items(data, response_model)
        if salvaged is not None:
            logger.warning(
                "llm_shape_repair | provider=%s | model=%s | schema=%s | "
                "repair=dropped %d of %d items | fields=%s",
                provider, model, response_model.__name__,
                salvaged.dropped, salvaged.total, ",".join(salvaged.fields),
            )
            return cast("T", salvaged.result)
        # Nothing plausible parsed -- raise the ORIGINAL error, not the last
        # repair's. The first one describes the response we actually got.
        raise first_error


def failure_summary(exc: BaseException) -> str:
    """One log line for a failed call, carrying none of the model's reply.

    A ValidationError's ``str`` runs to several lines and quotes each bad
    ``input_value`` -- a fragment of the reply, so of the participant's words.
    Name the field paths and error types instead.

    A provider's error ``str`` is its whole response body, and a body can carry
    the request back: OpenRouter's moderation 403 puts up to 100 characters of
    the prompt (the transcript) in ``metadata.flagged_input``, and a gateway's
    ``metadata.raw`` is the host's own reply. So when the error (or, through
    any-llm, the provider's error it wraps) has a body, log its status and its
    ``message`` only. Anything else is collapsed to one line and capped, so an
    HTML error page can't flood the log.

    Key-shaped text is masked (``redact_keys``): a proxy or gateway that echoes
    the request's headers would otherwise put the key in the run log.
    """
    from bristlenose.utils.key_redaction import redact_keys

    if isinstance(exc, ValidationError):
        errors = exc.errors(include_input=False, include_url=False)
        fields = ", ".join(
            f"{'.'.join(str(p) for p in e['loc']) or '(root)'} ({e['type']})" for e in errors[:5]
        )
        more = f" +{len(errors) - 5} more" if len(errors) > 5 else ""
        return f"{len(errors)} validation error(s): {fields}{more}"
    found = _error_body(exc)
    if found is not None:
        status, body = found
        err = body["error"] if isinstance(body.get("error"), dict) else body
        message = redact_keys(" ".join(str(err.get("message") or "").split()))[:200]
        return f"status={status} | message={message}"
    return redact_keys(" ".join(str(exc).split()))[:500]


def _error_body(exc: BaseException) -> tuple[object, dict[str, Any]] | None:
    """The provider's response body behind an error, with its status, if any.

    ``body`` is the openai and anthropic SDKs' attribute, ``details`` Gemini's.
    Followed through any-llm's ``original_exception`` and ``__cause__``, never
    ``__context__``, which names whatever was being handled, not the cause.
    """
    seen: set[int] = set()
    todo: list[BaseException | None] = [exc]
    while todo:
        cur = todo.pop()
        if cur is None or id(cur) in seen:
            continue
        seen.add(id(cur))
        for attr in ("body", "details"):
            body = getattr(cur, attr, None)
            if isinstance(body, dict):
                status = getattr(cur, "status_code", None) or getattr(cur, "code", None)
                return status, body
        todo += [getattr(cur, "original_exception", None), cur.__cause__]
    return None


# Claude models that still accept sampling parameters. Anthropic removed
# `temperature` / `top_p` / `top_k` from Opus 4.7 and Sonnet 5 onward: a
# non-default value is a hard 400, NOT a silently-ignored field. We always send
# 0.1, which is never the API default, so an ungated call to a post-4.6 model
# fails every time — and it surfaces as the generic "The AI provider rejected
# the request.", which names nothing the researcher can act on.
#
# This set is a SUNSET LIST: it only ever shrinks. Every future Claude model
# belongs outside it, so unknown models deliberately fail CLOSED (parameter
# omitted, call succeeds at the API default) rather than open (400). When it
# empties, delete it and the kwarg with it.
#
# Deliberately not a version comparison — model ids don't sort, and a clever
# parse would be wrong in a way nothing catches. Exact strings only.
# OpenAI models that still take the LEGACY request shape. GPT-5 onward rejects
# both parameters we send: `max_tokens` is refused outright in favour of
# `max_completion_tokens`, and `temperature` accepts only its default of 1, so
# our 0.1 is a hard 400. Two rejections, where Claude had one.
#
# A SUNSET LIST like _ANTHROPIC_ACCEPTS_SAMPLING, failing closed the same way:
# an unknown model gets the modern shape, because every future model wants it.
# When it empties, delete it and the legacy branch with it.
#
# NOT usable for Azure — Azure addresses a *deployment* whose name the customer
# chooses ("prod-eastus"), so nothing here can say which model is behind it.
_OPENAI_LEGACY_PARAMS: frozenset[str] = frozenset(
    {
        "gpt-4o",
        "gpt-4o-mini",
        "gpt-4o-2024-08-06",
        "gpt-4o-mini-2024-07-18",
    }
)


_ANTHROPIC_ACCEPTS_SAMPLING: frozenset[str] = frozenset(
    {
        "claude-sonnet-4-6",
        "claude-opus-4-6",
        "claude-haiku-4-5",
        "claude-haiku-4-5-20251001",
        "claude-sonnet-4-5-20250929",
        "claude-sonnet-4-20250514",
        "claude-haiku-3-5-20241022",
    }
)

# Claude models still asked the way Bristlenose was built: our one tool forced
# with `tool_choice: {"type": "tool"}`. Sonnet 5.5, Opus 5.5 and Fable 5.1/5.2
# refuse a forced tool with a 400 ("tool_choice: type "tool" and "any" are not
# supported for this model", live 2 Dec 2026), so a model NOT here gets the
# shape every later Claude model wants: tool_choice auto, a strict tool
# (decode-time schema enforcement, as on the OpenAI path), and one system line
# naming the tool. Every model that existed before that refusal is listed, so
# a request that worked yesterday is byte-for-byte unchanged; some of these
# have no strict tool support at all. A sunset list like the sampling one: it
# only shrinks, and an unknown id gets the modern shape, because every model
# released since Fable 5.1 except Haiku refuses the forced tool. Deliberately
# its own set, not _ANTHROPIC_ACCEPTS_SAMPLING: the two retire separately.
_ANTHROPIC_FORCED_TOOL: frozenset[str] = _ANTHROPIC_ACCEPTS_SAMPLING | frozenset(
    {
        "claude-sonnet-4-5",
        "claude-opus-4-5",
        "claude-opus-4-5-20251101",
        "claude-opus-4-7",
        "claude-opus-4-8",
        "claude-sonnet-5",
        "claude-opus-5",
    }
)

# Appended to the system prompt on the modern shape, where nothing forces the
# call: Anthropic's guidance for tool_choice auto is to name the tool.
_ANTHROPIC_CALL_THE_TOOL = "\n\nGive your answer only by calling the `{tool}` tool, once."


# Explicit, so the Anthropic SDK does not refuse a non-streaming request whose
# output cap it guesses could run past ten minutes (above ~21K tokens).
_ANTHROPIC_TIMEOUT_S = 600.0

# google-genai sends with no timeout at all unless given one, so a connection
# that sleep or a network change killed quietly (no data, no FIN, no RST)
# held the call, and the run, for good: only s09 has a deadline of its own.
# 600 s per attempt, like the Anthropic and OpenAI clients (R30). The SDK also
# sends it to the server as X-Server-Timeout; a non-streaming answer that long
# was already past s09's 570 s pass deadline. The preflight reads this too.
_GEMINI_TIMEOUT_S = 600.0

# A local model has no network to lose, and the SDK's 600 s read timeout made a
# slow one look like a lost connection: the SDK re-sent the whole job twice and
# the run failed after 30 minutes as "Couldn't reach Ollama" (owner, 30 Nov
# 2026). So a local generation call has no read timeout, only this wall-clock
# backstop, after which it fails once, never re-sent, as LocalCallTimeoutError.
# The hour includes any time the request waited in Ollama's queue behind other
# sessions' calls. Connecting keeps a short timeout: a stopped Ollama refuses
# at once.
_LOCAL_CALL_BACKSTOP_S = 3600.0
_LOCAL_CONNECT_TIMEOUT_S = 5.0


def request_params(
    provider: str, model: str, max_tokens: int, temperature: float
) -> dict[str, Any]:
    """The parameters a call to ``model`` carries, besides its prompt and schema.

    The one builder of them: every ``_analyze_*`` below reads it, and so does
    the key preflight (``preflight/api_key.py``), which makes the run's request
    with an inert prompt. A model that refuses one of them, or an output cap
    above the model's ceiling, then fails at setup and not at the run's first
    stage (R104). Before 20 Oct 2026 the preflight built its own one-token
    request, said the key was fine, and the run failed on it.

    ``max_tokens`` is clamped to the model's known ceiling here. ``model`` is
    the request model: Azure's deployment, Ollama's local model.
    """
    if provider == "anyllm":
        # any-llm reaches fifty providers whose ceilings and sampling rules we
        # do not know, and a per-model table would be a new picker
        # (docs/design-pluggable-llm-routing.md §Interim model pickers). Our
        # 64000 / 0.1 are refused outright by small-output and reasoning models,
        # so neither is sent unless the user set it (still the field default
        # means unset); the provider's own default applies, and truncation goes
        # to the existing split-and-retry. docs/design-any-llm.md §4.
        fields = BristlenoseSettings.model_fields
        params: dict[str, Any] = {}
        if max_tokens != fields["llm_max_tokens"].default:
            params["max_tokens"] = max_tokens
        if temperature != fields["llm_temperature"].default:
            params["temperature"] = temperature
        # Ask every model to answer without thinking first, as Claude does on
        # the built-in route. Through a gateway a hybrid model thinks by
        # default, and the thinking is billed as output and takes the time:
        # Qwen 3.8 Flash on OpenRouter wrote 20–37k tokens per half session and
        # ran past s09's pass deadline; with "none", 1,839 → 91 tokens on the
        # same probe (23 Oct 2026). any-llm maps the word per provider (and
        # already defaults DeepSeek, Mistral and Claude to it). A model that
        # cannot switch thinking off refuses it, and _analyze_anyllm resends
        # without it. docs/design-any-llm.md §5.3d.
        params["reasoning_effort"] = "none"
        return params
    max_tokens = _clamp_max_tokens(model, max_tokens)
    if provider == "anthropic":
        return {
            "max_tokens": max_tokens,
            "timeout": _ANTHROPIC_TIMEOUT_S,
            # See _ANTHROPIC_ACCEPTS_SAMPLING, and `extra_body` in
            # _analyze_anthropic for why it is not a named kwarg.
            "extra_body": (
                {"temperature": temperature}
                if model in _ANTHROPIC_ACCEPTS_SAMPLING
                else None
            ),
            # Which tool shape: see _ANTHROPIC_FORCED_TOOL.
            "forced_tool": model in _ANTHROPIC_FORCED_TOOL,
        }
    if provider == "openai":
        # See _OPENAI_LEGACY_PARAMS. GPT-5 onward renames the output cap
        # and refuses a non-default temperature; older models refuse the
        # new name. No single shape satisfies both.
        if model in _OPENAI_LEGACY_PARAMS:
            return {"max_tokens": max_tokens, "temperature": temperature}
        return {"max_completion_tokens": max_tokens}
    if provider == "google":
        params = {"max_output_tokens": max_tokens, "temperature": temperature}
        level = _GEMINI_THINKING_LEVEL.get(model)
        if level:
            params["thinking_level"] = level
        return params
    if provider == "local":
        # The window and the thinking switch go only on Ollama's native
        # /api/chat (ollama_chat_body); a server that is not Ollama is asked on
        # /v1 with max_tokens and temperature alone, as before 27 Nov 2026.
        return {
            "max_tokens": max_tokens,
            "temperature": temperature,
            "num_ctx": _LOCAL_CONTEXT_TOKENS,
            "think": False,
        }
    # Azure: a deployment name cannot say which model is behind it, so the
    # legacy shape (see _analyze_azure).
    return {"max_tokens": max_tokens, "temperature": temperature}


# The context window every call to Ollama asks for, in tokens. Sent per request
# as options.num_ctx because Ollama otherwise picks one from the GPU memory it
# detects: 4,096 on Macs with 16 GB or less (and, probably, 24 GB), which a
# 60-minute transcript (9–14k tokens) overflows, and Ollama on its GGUF runner
# then keeps the prompt's last ~2,000 tokens and answers 200 (measured on
# 0.40.18, 27 Nov 2026). 32k holds a 13.6k-token transcript, the prompt and the
# answer; a reply that outgrows it ends "length", which s09 splits on. Fixed,
# not sized per call: a different num_ctx reloads the model, and three
# concurrent calls of different sizes would thrash. It overrides a larger
# OLLAMA_CONTEXT_LENGTH the user set. docs/research/local-models-2026-11.md
# § "Ways to set the context".
_LOCAL_CONTEXT_TOKENS = 32768


def ollama_chat_body(
    model: str,
    messages: list[Any],
    params: dict[str, Any],
    fmt: dict[str, Any] | None,
) -> dict[str, Any]:
    """The JSON body of one call to Ollama's native ``/api/chat``.

    The one builder of it: the run (``_analyze_local``) and the key preflight
    (``preflight/api_key.py``) both send it. ``params`` is ``request_params``'s
    local shape; ``fmt`` is the JSON schema, or None for a plain request.

    ``truncate`` and ``shift`` off make an overflow visible: a prompt longer
    than the window is refused (400) rather than cut to its tail, and an answer
    that fills the window stops with ``done_reason: "length"`` rather than
    shifting the prompt out. ``stream`` off, because the native API streams by
    default.
    """
    body: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": False,
        "options": {
            "num_ctx": params["num_ctx"],
            "num_predict": params["max_tokens"],
            "temperature": params["temperature"],
        },
        "truncate": False,
        "shift": False,
    }
    if "think" in params:
        body["think"] = params["think"]
    if fmt is not None:
        body["format"] = fmt
    return body


#: The statuses with which a server says it has no ``/api/version``: not Ollama.
_NOT_OLLAMA_STATUSES = frozenset({404, 405})


def is_ollama_version(payload: object) -> bool:
    """Whether a ``GET /api/version`` answer came from Ollama: ``{"version": "…"}``."""
    return isinstance(payload, dict) and isinstance(payload.get("version"), str)


# Cloud-provider client retry budget. The Anthropic / OpenAI / Azure SDKs all
# retry 429 / 408 / 409 / 5xx / connection errors with exponential backoff,
# honouring the server's `Retry-After` (and `retry-after-ms`) header — we don't
# hand-roll any of that. The SDK default of 2 is too few for the request bursts
# smart-split quote extraction can produce on a low-TPM tier (a Tier-1 gpt-4o
# account is 30k TPM). 6 rides out transient rate-limit windows. This is the
# reactive layer only; global adaptive concurrency (AIMD) is a measure-first
# follow-up if the logs ever show *sustained* (not transient) 429 pressure.
# Local (Ollama) talks to localhost — no provider rate limits — so it keeps the
# SDK default and its own JSON-parse retry loop. Gemini's SDK never retries
# unless asked; it is given the same budget as attempts (R30).
_CLOUD_MAX_RETRIES = 6


class LocalCallTimeoutError(RuntimeError):
    """One local model call ran past ``_LOCAL_CALL_BACKSTOP_S``.

    Bristlenose-authored text, no model output. Typed so ``_build_cause`` can
    tell a slow local model from a server that never answered: the word
    "timeout" alone would file it as a network failure. Not a ``TimeoutError``:
    on Python 3.11+ that is ``asyncio.TimeoutError``, which s09 reads as its own
    pass deadline, and it would split the session and re-ask (measured).
    """


class TruncatedResponseError(RuntimeError):
    """Raised when an LLM response was cut off at the model's output cap.

    Subclasses ``RuntimeError`` so existing broad ``except RuntimeError`` /
    ``except Exception`` handlers keep working, while letting callers that
    care (s09 smart-split) catch this case specifically and retry on smaller
    chunks.

    ``message`` MUST be a bristlenose-authored template built from the
    structured scalar fields below — never ``str(provider_response)``.
    Provider response bodies can echo prompt fragments (the re-identification
    rule in CLAUDE.md / ``pipeline-events.jsonl``).
    """

    def __init__(
        self,
        message: str,
        *,
        provider: str,
        model: str,
        requested_max_tokens: int,
        model_cap: int | None,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.model = model
        self.requested_max_tokens = requested_max_tokens
        self.model_cap = model_cap


class ContentBlockedError(RuntimeError):
    """The provider declined to answer for this text: a content filter, a refusal or a
    safety block (N168).

    Sensitive interviews (health, on Azure especially) hit these. Each provider said it
    differently ("No structured output found", "Empty response from OpenAI", a bare 400), so
    the failure read as "rejected" or "unknown". The message is bristlenose-authored and never
    carries the provider's words: a refusal can quote the prompt. The failed session is
    retried on the next Analyse as before.
    """


#: Finish and block reasons Gemini gives when it declined for the content. ``MODEL_ARMOR`` and
#: ``JAILBREAK`` are prompt filters (``BlockedReason``). ``RECITATION`` (it would have copied a
#: source) and ``OTHER`` are not a content decision, so they stay an ordinary empty reply.
_GEMINI_BLOCKS = frozenset({
    "SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "MODEL_ARMOR", "JAILBREAK",
})


def is_content_blocked(exc: BaseException) -> bool:
    """Whether this failure is a provider's content filter or refusal: our own
    :class:`ContentBlockedError`, or an SDK error whose structured code says so (Azure's
    400 ``content_filter`` / ``ResponsibleAIPolicyViolation``). Structured fields only, never
    the message text."""
    if isinstance(exc, ContentBlockedError):
        return True
    codes: list[str] = []
    for attr in ("code", "type"):
        val = getattr(exc, attr, None)
        if isinstance(val, str):
            codes.append(val)
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        # The openai SDK unwraps the response's `error` before it builds the exception
        # (`_make_status_error`), so `body` is usually the error dict itself; an SDK that
        # keeps the wrapper is read the same way.
        err = body.get("error")
        if not isinstance(err, dict):
            err = body
        for key in ("code", "type"):
            val = err.get(key)
            if isinstance(val, str):
                codes.append(val)
        inner = err.get("innererror")
        if isinstance(inner, dict) and isinstance(inner.get("code"), str):
            codes.append(inner["code"])
    return any(c in ("content_filter", "ResponsibleAIPolicyViolation") for c in codes)


def _raise_if_declined(choice: object, name: str) -> None:
    """An OpenAI-shaped choice the model declined: ``finish_reason == "content_filter"``, or a
    refusal in place of an answer (strict structured output returns ``refusal`` text and no
    content). An empty reply with neither stays an ordinary empty reply."""
    refusal = getattr(getattr(choice, "message", None), "refusal", None)
    if getattr(choice, "finish_reason", None) == "content_filter" or refusal:
        raise ContentBlockedError(f"{name} declined this text (content filter or refusal).")


def _count(value: object) -> int:
    """A token count the SDK may leave unset: an int, or 0 for anything else
    (None, or a MagicMock attribute in a test)."""
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _declined(choice: object, name: str) -> ContentBlockedError | None:
    """:func:`_raise_if_declined` as a value, so the call is recorded before it is raised."""
    try:
        _raise_if_declined(choice, name)
    except ContentBlockedError as exc:
        return exc
    return None


class UnreadableReplyError(RuntimeError):
    """A reply any-llm could not read as a chat completion.

    any-llm 1.27 validates the provider's reply against OpenAI's shape and
    raises pydantic's ``ValidationError`` before we see the content. Through a
    free OpenRouter model, 23 Oct 2026, every quote pass ended this way: the
    model, not the network or the key, so the remedy is another model. Stage 9
    words it as a reply that didn't fit, like its own schema failures.

    The message names field paths and error types, never pydantic's input,
    which is the reply, which quotes the transcript.
    """


class LLMUsageTracker:
    """Accumulates token usage across multiple LLM calls.

    Safe to share across concurrent asyncio tasks (single-threaded event loop).
    """

    def __init__(self) -> None:
        self.input_tokens: int = 0
        self.output_tokens: int = 0
        self.calls: int = 0
        # Calls cancelled before they answered: in a finished run, a quote pass cut
        # off at its deadline. They report no tokens, so the totals above leave
        # them out, though the provider may still bill them (8 Dec 2026, ChatGPT
        # at scale finding 5). Counted so a cost shown for the run can say so.
        self.cancelled_calls: int = 0

    def record(self, input_tokens: int, output_tokens: int) -> None:
        """Record token usage from a single API call."""
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        self.calls += 1

    def record_cancelled(self) -> None:
        """Record a call cancelled before it answered (no tokens reported)."""
        self.cancelled_calls += 1

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


class LLMClient:
    """Unified interface for LLM calls with Pydantic-validated structured output.

    Supports Claude (Anthropic), ChatGPT (OpenAI), Azure OpenAI, Gemini (Google),
    and Local (Ollama) as providers.
    """

    # Class-level: first telemetry failure per process is logged at WARNING,
    # subsequent failures at DEBUG. Avoids both silent degradation and spam.
    _telemetry_failure_warned: bool = False

    def __init__(self, settings: BristlenoseSettings) -> None:
        self.settings = settings
        self.provider = settings.llm_provider
        self._anthropic_client: anthropic.AsyncAnthropic | None = None
        self._openai_client: openai.AsyncOpenAI | None = None
        self._azure_client: openai.AsyncAzureOpenAI | None = None
        self._google_client: genai.Client | None = None
        self._local_client: openai.AsyncOpenAI | None = None
        # True once the local server has refused a json_schema response format.
        self._local_json_object = False
        # Ollama's native API, at the root of local_url (see _local_is_ollama).
        self._ollama_client: openai.AsyncOpenAI | None = None
        # None until asked: whether local_url is Ollama (native /api/chat) or
        # another OpenAI-compatible server (/v1, as before 27 Nov 2026).
        self._local_native: bool | None = None
        # True once Ollama has refused structured output (the MLX runner's 501):
        # later calls ask in plain text and validate the JSON themselves.
        self._local_plain = False
        self._anyllm_provider: Any = None
        self.tracker = LLMUsageTracker()

        # Log the resolved target BEFORE validation so we capture it even when
        # the key/endpoint check below raises. This is the single most useful
        # line for diagnosing provider≠model mismatches (e.g. anthropic + gpt-4o).
        self._log_resolved_target()

        # Validate API key is present for the selected provider
        self._validate_api_key()

    def _log_resolved_target(self) -> None:
        """Log exactly what this client will talk to: provider, model, key, URL."""
        from bristlenose.config import _key_fingerprint, log_resolution_trace

        # Replay the provider/model resolution ledger here — analyze/render
        # paths configure logging only at the pipeline stage, so this is the
        # first point the ledger reliably reaches the run log file.
        log_resolution_trace()

        endpoint = {
            "anthropic": "api.anthropic.com (SDK default)",
            "openai": "api.openai.com (SDK default)",
            "azure": self.settings.azure_endpoint or "(unset)",
            "google": "generativelanguage.googleapis.com (SDK default)",
            "local": self.settings.local_url,
        }.get(self.provider, "(unknown)")
        if self.provider == "anyllm":
            from bristlenose.llm import anyllm

            parts = anyllm.split_model(self.settings.anyllm_model)
            endpoint = (
                anyllm.destination(parts[0]) + " (via any-llm)" if parts else "(unset)"
            )
        key_value = {
            "anthropic": self.settings.anthropic_api_key,
            "openai": self.settings.openai_api_key,
            "azure": self.settings.azure_api_key,
            "google": self.settings.google_api_key,
            "local": "",
        }.get(self.provider, "")
        if self.provider == "anyllm":
            from bristlenose.llm import anyllm

            key_value = anyllm.active_key(self.settings)
        logger.info(
            "llm_client_target | provider=%s | request_model=%s | endpoint=%s | "
            "key=%s",
            self.provider,
            self._provider_request_model(),
            endpoint,
            _key_fingerprint(key_value),
        )

    def _validate_api_key(self) -> None:
        """Check that the required API key is configured (cloud providers only)."""
        if self.provider == "anthropic" and not self.settings.anthropic_api_key:
            raise ValueError(
                "Claude API key not set. "
                "Set BRISTLENOSE_ANTHROPIC_API_KEY in your .env file or environment. "
                "Get a key from platform.claude.com"
            )
        if self.provider == "openai" and not self.settings.openai_api_key:
            raise ValueError(
                "ChatGPT API key not set. "
                "Set BRISTLENOSE_OPENAI_API_KEY in your .env file or environment. "
                "Get a key from platform.openai.com"
            )
        if self.provider == "azure":
            if not self.settings.azure_endpoint:
                raise ValueError(
                    "Azure OpenAI endpoint not set. "
                    "Set BRISTLENOSE_AZURE_ENDPOINT to your resource URL "
                    "(e.g. https://my-resource.openai.azure.com/)."
                )
            if not self.settings.azure_api_key:
                raise ValueError(
                    "Azure OpenAI API key not set. "
                    "Set BRISTLENOSE_AZURE_API_KEY from your Azure portal."
                )
            if not self.settings.azure_deployment:
                raise ValueError(
                    "Azure OpenAI deployment name not set. "
                    "Set BRISTLENOSE_AZURE_DEPLOYMENT to your model deployment name."
                )
        if self.provider == "google" and not self.settings.google_api_key:
            raise ValueError(
                "Gemini API key not set. "
                "Set BRISTLENOSE_GOOGLE_API_KEY in your .env file or environment. "
                "Get a key from aistudio.google.com/apikey"
            )
        if self.provider == "anyllm":
            self._validate_anyllm()
        # Local provider doesn't need an API key

    def _validate_anyllm(self) -> None:
        """Refuse before any call when any-llm can't send one (offline check)."""
        from bristlenose.llm import anyllm

        ready = anyllm.readiness(self.settings)
        if not ready.ready:
            raise ValueError(" ".join(anyllm.explain(ready)) or f"any-llm: {ready.status}")

    async def analyze(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        max_tokens: int | None = None,
        prompt_template: PromptTemplate | None = None,
    ) -> T:
        """Send a prompt and parse the response into a Pydantic model.

        Args:
            system_prompt: System-level instructions.
            user_prompt: The user prompt with the actual task.
            response_model: Pydantic model class for structured output.
            max_tokens: Override max tokens (defaults to settings.llm_max_tokens).
            prompt_template: Optional template carrying id/version/sha for
                telemetry. When None, the JSONL row's prompt fields stay
                null — used by ad-hoc callers without registered prompts.

        Returns:
            An instance of response_model populated from the LLM response.
        """
        max_tokens = max_tokens or self.settings.llm_max_tokens
        requested_max_tokens = max_tokens
        max_tokens = _clamp_max_tokens(self._provider_request_model(), max_tokens)
        if max_tokens != requested_max_tokens:
            logger.info(
                "llm_max_tokens_clamped | model=%s | %d -> %d (model output ceiling)",
                self._provider_request_model(),
                requested_max_tokens,
                max_tokens,
            )
        input_chars = len(system_prompt) + len(user_prompt)

        logger.debug(
            "llm_call_start | provider=%s | request_model=%s | schema=%s | "
            "input_chars=%d | max_tokens=%d",
            self.provider,
            self._provider_request_model(),
            response_model.__name__,
            input_chars,
            max_tokens,
        )

        t0 = time.perf_counter()
        try:
            try:
                if self.provider == "anthropic":
                    result = await self._analyze_anthropic(
                        system_prompt, user_prompt, response_model, max_tokens,
                        prompt_template, input_chars, t0,
                    )
                elif self.provider == "openai":
                    result = await self._analyze_openai(
                        system_prompt, user_prompt, response_model, max_tokens,
                        prompt_template, input_chars, t0,
                    )
                elif self.provider == "azure":
                    result = await self._analyze_azure(
                        system_prompt, user_prompt, response_model, max_tokens,
                        prompt_template, input_chars, t0,
                    )
                elif self.provider == "google":
                    result = await self._analyze_google(
                        system_prompt, user_prompt, response_model, max_tokens,
                        prompt_template, input_chars, t0,
                    )
                elif self.provider == "local":
                    result = await self._analyze_local(
                        system_prompt, user_prompt, response_model, max_tokens,
                        prompt_template, input_chars, t0,
                    )
                elif self.provider == "anyllm":
                    result = await self._analyze_anyllm(
                        system_prompt, user_prompt, response_model, max_tokens,
                        prompt_template, input_chars, t0,
                    )
                else:
                    raise ValueError(f"Unsupported LLM provider: {self.provider}")
            except asyncio.CancelledError:
                self.tracker.record_cancelled()
                self._record_call(
                    request_model=self._provider_request_model(),
                    response_model=None,
                    input_chars=input_chars,
                    elapsed_ms=int((time.perf_counter() - t0) * 1000),
                    outcome="cancelled",
                    prompt_template=prompt_template,
                    usage_source="missing",
                )
                raise
            except Exception as exc:
                # Surface BOTH halves of the call on any failure — the recurring
                # bug is a provider/model mismatch (anthropic endpoint rejecting
                # gpt-4o with a 404), which is invisible if only the error string
                # is logged. errno/status come through in str(exc).
                logger.warning(
                    "llm_call_failed | provider=%s | request_model=%s | "
                    "schema=%s | error_type=%s | error=%s",
                    self.provider,
                    self._provider_request_model(),
                    response_model.__name__,
                    type(exc).__name__,
                    failure_summary(exc),
                )
                # Tell the macOS host, when this is the serve sidecar (no sink in a run).
                report_refusal(self.provider, exc)
                raise
        finally:
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            # Stable, greppable prefix for perf baselining — see
            # docs/design-perf-fossda-baseline.md step 5.
            logger.info(
                "llm_request | provider=%s | model=%s | elapsed_ms=%d | "
                "schema=%s",
                self.provider,
                self.settings.llm_model,
                elapsed_ms,
                response_model.__name__,
            )
        return result

    def _provider_request_model(self) -> str:
        """Return the per-provider 'request model' string used in telemetry."""
        if self.provider == "azure":
            return self.settings.azure_deployment or ""
        if self.provider == "local":
            return self.settings.local_model
        if self.provider == "anyllm":
            return self.settings.anyllm_model
        return self.settings.llm_model

    # Lazy, cached client constructors. Each carries `max_retries` so the SDK's
    # built-in Retry-After-honouring backoff actually gets enough attempts —
    # see `_CLOUD_MAX_RETRIES`. Kept as one-liners so the retry budget can't
    # silently drift between providers.
    def _ensure_anthropic_client(self) -> anthropic.AsyncAnthropic:
        import anthropic

        if self._anthropic_client is None:
            self._anthropic_client = anthropic.AsyncAnthropic(
                api_key=self.settings.anthropic_api_key,
                max_retries=_CLOUD_MAX_RETRIES,
            )
        return self._anthropic_client

    def _ensure_openai_client(self) -> openai.AsyncOpenAI:
        import openai

        if self._openai_client is None:
            self._openai_client = openai.AsyncOpenAI(
                api_key=self.settings.openai_api_key,
                max_retries=_CLOUD_MAX_RETRIES,
            )
        return self._openai_client

    def _ensure_azure_client(self) -> openai.AsyncAzureOpenAI:
        import openai

        if self._azure_client is None:
            # Redirects refused: the SDK's own client follows them, and the
            # ``api-key`` header (httpx strips only ``Authorization``) and the
            # transcript in the body would go wherever a 3xx points. The
            # endpoint is the researcher's own typed URL, so a redirect is
            # never part of a working setup; it surfaces as the 3xx it is.
            self._azure_client = openai.AsyncAzureOpenAI(
                api_key=self.settings.azure_api_key,
                azure_endpoint=self.settings.azure_endpoint,
                api_version=self.settings.azure_api_version,
                max_retries=_CLOUD_MAX_RETRIES,
                http_client=openai.DefaultAsyncHttpxClient(follow_redirects=False),
            )
        return self._azure_client

    def _record_call(
        self,
        *,
        request_model: str,
        response_model: str | None,
        input_chars: int,
        elapsed_ms: int,
        outcome: Literal["ok", "truncated", "error", "cancelled"],
        prompt_template: PromptTemplate | None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        cache_read_input_tokens: int | None = None,
        cache_creation_input_tokens: int | None = None,
        retry_count: int = 0,
        finish_reason: str | None = None,
        usage_source: Literal["reported", "missing"] = "reported",
    ) -> None:
        """Thin wrapper around ``telemetry.record_call`` — never raises."""
        try:
            telemetry.record_call(
                provider=self.provider,
                request_model=request_model,
                response_model=response_model,
                input_chars=input_chars,
                elapsed_ms=elapsed_ms,
                outcome=outcome,
                price_table_version=PRICE_TABLE_VERSION,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cache_read_input_tokens=cache_read_input_tokens,
                cache_creation_input_tokens=cache_creation_input_tokens,
                retry_count=retry_count,
                finish_reason=finish_reason,
                usage_source=usage_source,
                prompt_id=prompt_template.id if prompt_template else None,
                prompt_version=prompt_template.version if prompt_template else None,
                prompt_path=(
                    _repo_relative_prompt_path(prompt_template)
                    if prompt_template else None
                ),
                prompt_sha=prompt_template.sha if prompt_template else None,
            )
        except Exception:
            # Telemetry must never break a real LLM call. First failure per
            # process is logged at WARNING so disk-full / permission /
            # symlink-rejection problems are visible; subsequent failures
            # drop to DEBUG to avoid spamming a long-running session.
            if not LLMClient._telemetry_failure_warned:
                LLMClient._telemetry_failure_warned = True
                logger.warning(
                    "telemetry record_call failed; subsequent failures at DEBUG",
                    exc_info=True,
                )
            else:
                logger.debug("telemetry record_call failed", exc_info=True)

    async def _analyze_anthropic(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        max_tokens: int,
        prompt_template: PromptTemplate | None,
        input_chars: int,
        t0: float,
        *,
        retry_without_call: bool = True,
    ) -> T:
        """Call Anthropic API with tool use for structured output.

        Two request shapes, chosen per model by ``_ANTHROPIC_FORCED_TOOL``: the
        forced tool for the models listed there, and tool_choice auto with a
        strict tool for every other. On the second nothing forces the call, so
        a reply that answers without calling the tool is asked once more.
        """
        client = self._ensure_anthropic_client()

        request_model = self.settings.llm_model
        params = request_params(
            "anthropic", request_model, max_tokens, self.settings.llm_temperature
        )
        forced = params["forced_tool"]
        tool_name = "structured_output"

        tool: ToolParam = {
            "name": tool_name,
            "description": f"Return the analysis result as a {response_model.__name__} object.",
            "input_schema": (
                response_model.model_json_schema()
                if forced
                else anthropic_strict_schema(response_model)
            ),
        }
        original_system_prompt = system_prompt
        tool_choice: ToolChoiceParam
        if forced:
            tool_choice = {"type": "tool", "name": tool_name}
        else:
            tool["strict"] = True
            tool_choice = {"type": "auto", "disable_parallel_tool_use": True}
            system_prompt += _ANTHROPIC_CALL_THE_TOOL.format(tool=tool_name)

        logger.info("Calling Anthropic API: model=%s", self.settings.llm_model)

        # Sampling params only for models that accept them — see
        # _ANTHROPIC_ACCEPTS_SAMPLING. Sending one to a post-4.6 model is a 400.
        #
        # Carried in `extra_body`, not as a named kwarg. anthropic 1.0 removed
        # `temperature` from `messages.create` and the signature has no
        # `**kwargs`, so a named kwarg is a hard TypeError on 1.x — before any
        # HTTP call, on the default model, invisible to a mocked test. The API
        # still accepts the field for the models in the sunset list; only the
        # SDK stopped surfacing it. `extra_body` merges into the same top-level
        # request JSON, so the wire request is unchanged, which is what keeps
        # the promise in docs/design-decisions.md § "Temperature is not a
        # control we ship" — *"nobody's analysis changes"*.
        #
        # `extra_body` exists on 0.x and 1.x alike, so this is version-agnostic;
        # it is what let the `anthropic<1` ceiling go (5 Sep 2026) without a
        # second code change.
        messages: list[MessageParam] = [{"role": "user", "content": user_prompt}]

        if params["extra_body"] is None:
            logger.info(
                "llm_sampling_omitted | model=%s | temperature=%s not sent "
                "(model does not accept sampling parameters)",
                request_model,
                self.settings.llm_temperature,
            )

        try:
            response = await client.messages.create(
                model=request_model,
                max_tokens=params["max_tokens"],
                system=system_prompt,
                messages=messages,
                tools=[tool],
                tool_choice=tool_choice,
                # Explicit timeout bypasses the SDK's heuristic that rejects
                # non-streaming requests when max_tokens is high (>~21K).
                timeout=params["timeout"],
                extra_body=params["extra_body"],
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            self._record_call(
                request_model=request_model,
                response_model=None,
                input_chars=input_chars,
                elapsed_ms=int((time.perf_counter() - t0) * 1000),
                outcome="error",
                prompt_template=prompt_template,
                usage_source="missing",
            )
            raise

        # Track token usage
        input_tokens: int | None = None
        output_tokens: int | None = None
        cache_read: int | None = None
        cache_create: int | None = None
        usage_source: Literal["reported", "missing"] = "missing"
        if hasattr(response, "usage") and response.usage:
            input_tokens = response.usage.input_tokens
            output_tokens = response.usage.output_tokens
            cache_read = getattr(response.usage, "cache_read_input_tokens", None)
            cache_create = getattr(response.usage, "cache_creation_input_tokens", None)
            usage_source = "reported"
            self.tracker.record(input_tokens, output_tokens)
            logger.info(
                "LLM call: model=%s input_tokens=%d output_tokens=%d",
                self.settings.llm_model,
                input_tokens,
                output_tokens,
            )

        response_model_str = getattr(response, "model", None)
        elapsed_ms = int((time.perf_counter() - t0) * 1000)

        # Detect truncated response — the tool use JSON is incomplete
        if response.stop_reason == "max_tokens":
            self._record_call(
                request_model=request_model,
                response_model=response_model_str,
                input_chars=input_chars,
                elapsed_ms=elapsed_ms,
                outcome="truncated",
                prompt_template=prompt_template,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cache_read_input_tokens=cache_read,
                cache_creation_input_tokens=cache_create,
                finish_reason="max_tokens",
                usage_source=usage_source,
            )
            raise TruncatedResponseError(
                f"LLM response truncated at the model output cap "
                f"(provider={self.provider}, model={request_model}, "
                f"max_tokens={max_tokens}).",
                provider=self.provider,
                model=request_model,
                requested_max_tokens=max_tokens,
                model_cap=_MODEL_MAX_OUTPUT_TOKENS.get(request_model),
            )

        # A reply with no answer in it (a refusal, or on the modern shape a reply that
        # never called the tool) is not a successful call: record it as an error so the
        # cohort baselines (which keep only `ok` rows) do not take it for a typical one.
        answered = any(
            block.type == "tool_use" and block.name == tool_name for block in response.content
        )
        self._record_call(
            request_model=request_model,
            response_model=response_model_str,
            input_chars=input_chars,
            elapsed_ms=elapsed_ms,
            outcome="ok" if answered else "error",
            prompt_template=prompt_template,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_read_input_tokens=cache_read,
            cache_creation_input_tokens=cache_create,
            finish_reason=response.stop_reason,
            usage_source=usage_source,
        )

        # Extract the tool use result
        for block in response.content:
            if block.type == "tool_use" and block.name == tool_name:
                logger.debug(
                    "Anthropic tool input fields: %s",
                    {k: type(v).__name__ for k, v in block.input.items()},
                )
                return _validate_repairing(
                    # A strict tool says "nothing here" with null; drop them so
                    # Pydantic applies its defaults (see openai_strict_schema).
                    block.input if forced else drop_nulls(block.input),
                    response_model,
                    provider="anthropic", model=request_model,
                )

        if response.stop_reason == "refusal":
            raise ContentBlockedError("Claude declined this text (stop_reason=refusal).")
        if not forced and retry_without_call:
            # tool_choice auto does not guarantee a call; Anthropic's guidance is to
            # check and ask again. Once: a second miss is a failure, not a loop.
            logger.warning(
                "llm_tool_not_called | provider=anthropic | model=%s | schema=%s | "
                "stop_reason=%s | asking once more",
                request_model, response_model.__name__, response.stop_reason,
            )
            return await self._analyze_anthropic(
                system_prompt=original_system_prompt,
                user_prompt=user_prompt,
                response_model=response_model,
                max_tokens=max_tokens,
                prompt_template=prompt_template,
                input_chars=input_chars,
                t0=time.perf_counter(),
                retry_without_call=False,
            )
        raise RuntimeError("No structured output found in Anthropic response")

    async def _analyze_openai(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        max_tokens: int,
        prompt_template: PromptTemplate | None,
        input_chars: int,
        t0: float,
    ) -> T:
        """Call OpenAI API with JSON mode for structured output."""
        client = self._ensure_openai_client()

        # Add JSON schema instruction to the system prompt
        schema = response_model.model_json_schema()
        schema_instruction = (
            f"\n\nYou must respond with valid JSON matching this schema:\n"
            f"```json\n{json.dumps(schema, indent=2)}\n```"
        )

        logger.info("Calling OpenAI API: model=%s", self.settings.llm_model)

        request_model = self.settings.llm_model
        try:
            # See _OPENAI_LEGACY_PARAMS and request_params.
            params = request_params(
                "openai", request_model, max_tokens, self.settings.llm_temperature
            )
            if request_model not in _OPENAI_LEGACY_PARAMS:
                logger.info(
                    "llm_sampling_omitted | model=%s | temperature=%s not sent "
                    "(model accepts only the default)",
                    request_model,
                    self.settings.llm_temperature,
                )

            response = await client.chat.completions.create(
                model=request_model,
                **params,
                # Structured Outputs, not JSON mode. JSON mode guarantees only
                # that the text parses; the schema matches ~80% of the time, and
                # the other 20% surfaced here as a ValidationError that failed
                # the run — there is no repair step below, model_validate is the
                # first and only check, and that is DELIBERATE: the Anthropic and
                # Gemini paths gained `_validate_repairing` on 5 Sep 2026 because
                # neither API enforces the shape it is given, whereas strict
                # Structured Outputs does. Repairing here would hide a break in a
                # guarantee we are relying on. strict=True constrains decoding, so
                # the shape is guaranteed. See openai_strict_schema for the rewrites
                # Pydantic's schema needs before strict mode will accept it.
                #
                # _analyze_local sends Ollama a json_schema too, but the plain
                # schema and not strict: Ollama is a different implementation
                # with its own schema support, and takes Pydantic's schema as
                # it is (measured against real local models, RE#R105, 24 Oct 2026).
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": response_model.__name__,
                        "schema": openai_strict_schema(response_model),
                        "strict": True,
                    },
                },
                messages=[
                    {"role": "system", "content": system_prompt + schema_instruction},
                    {"role": "user", "content": user_prompt},
                ],
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            self._record_call(
                request_model=request_model, response_model=None,
                input_chars=input_chars,
                elapsed_ms=int((time.perf_counter() - t0) * 1000),
                outcome="error", prompt_template=prompt_template,
                usage_source="missing",
            )
            raise

        input_tokens: int | None = None
        output_tokens: int | None = None
        usage_source: Literal["reported", "missing"] = "missing"
        if hasattr(response, "usage") and response.usage:
            input_tokens = response.usage.prompt_tokens
            output_tokens = response.usage.completion_tokens
            usage_source = "reported"
            self.tracker.record(input_tokens, output_tokens)
            logger.info(
                "LLM call: model=%s input_tokens=%d output_tokens=%d",
                self.settings.llm_model,
                input_tokens,
                output_tokens,
            )

        finish_reason = response.choices[0].finish_reason
        response_model_str = getattr(response, "model", None)
        elapsed_ms = int((time.perf_counter() - t0) * 1000)

        # Detect truncated response — the JSON is incomplete
        if finish_reason == "length":
            self._record_call(
                request_model=request_model, response_model=response_model_str,
                input_chars=input_chars, elapsed_ms=elapsed_ms,
                outcome="truncated", prompt_template=prompt_template,
                input_tokens=input_tokens, output_tokens=output_tokens,
                finish_reason=finish_reason, usage_source=usage_source,
            )
            raise TruncatedResponseError(
                f"LLM response truncated at the model output cap "
                f"(provider={self.provider}, model={request_model}, "
                f"max_tokens={max_tokens}).",
                provider=self.provider,
                model=request_model,
                requested_max_tokens=max_tokens,
                model_cap=_MODEL_MAX_OUTPUT_TOKENS.get(request_model),
            )

        declined = _declined(response.choices[0], "ChatGPT")
        self._record_call(
            request_model=request_model, response_model=response_model_str,
            input_chars=input_chars, elapsed_ms=elapsed_ms,
            outcome="error" if declined is not None else "ok", prompt_template=prompt_template,
            input_tokens=input_tokens, output_tokens=output_tokens,
            finish_reason=finish_reason, usage_source=usage_source,
        )

        if declined is not None:
            raise declined
        content = response.choices[0].message.content
        if content is None:
            raise RuntimeError("Empty response from OpenAI")

        # Nulls are how a defaulted field says "nothing here" under strict
        # mode, which requires every property. Dropping them lets Pydantic
        # apply the default it already has.
        data = drop_nulls(json.loads(content))
        logger.debug(
            "LLM response fields: %s",
            {k: type(v).__name__ for k, v in data.items()}
            if isinstance(data, dict)
            else type(data).__name__,
        )
        return response_model.model_validate(data)

    async def _analyze_azure(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        max_tokens: int,
        prompt_template: PromptTemplate | None,
        input_chars: int,
        t0: float,
    ) -> T:
        """Call Azure OpenAI API with JSON mode for structured output."""
        import openai

        client = self._ensure_azure_client()

        # Add JSON schema instruction to the system prompt
        schema = response_model.model_json_schema()
        schema_instruction = (
            f"\n\nYou must respond with valid JSON matching this schema:\n"
            f"```json\n{json.dumps(schema, indent=2)}\n```"
        )

        logger.info(
            "Calling Azure OpenAI API: deployment=%s", self.settings.azure_deployment
        )

        request_model = self.settings.azure_deployment or ""
        try:
            # Deliberately NOT gated like _analyze_openai. `request_model`
            # here is an Azure *deployment* name the customer chose, so it
            # cannot tell us whether a GPT-5-class model sits behind it.
            # The legacy shape keeps existing deployments working; a GPT-5
            # deployment needs `max_completion_tokens`, and that pass is
            # bigger than a rename — `azure_api_version` is still pinned to
            # 2024-10-21, which predates those models entirely.
            params = request_params(
                "azure", request_model, max_tokens, self.settings.llm_temperature
            )
            endpoint = self.settings.azure_endpoint
            learned = learned_azure_ceiling(endpoint, request_model)
            cap = min(params["max_tokens"], learned) if learned else params["max_tokens"]
            if cap < params["max_tokens"]:
                logger.debug(
                    "azure_output_cap_applied | deployment=%s | cap=%d (learned from Azure)",
                    request_model, cap,
                )

            async def send(output_cap: int) -> Any:
                return await client.chat.completions.create(
                    model=request_model,
                    max_tokens=output_cap,
                    temperature=params["temperature"],
                    # Structured Outputs, not JSON mode. JSON mode guarantees only
                    # that the text parses; the schema matches ~80% of the time, and
                    # the other 20% surfaced here as a ValidationError that failed
                    # the run — there is no repair step below, model_validate is the
                    # first and only check, and that is DELIBERATE: the Anthropic and
                    # Gemini paths gained `_validate_repairing` on 5 Sep 2026 because
                    # neither API enforces the shape it is given, whereas strict
                    # Structured Outputs does. Repairing here would hide a break in a
                    # guarantee we are relying on. strict=True constrains decoding, so
                    # the shape is guaranteed. See openai_strict_schema for the rewrites
                    # Pydantic's schema needs before strict mode will accept it.
                    #
                    # _analyze_local sends Ollama a json_schema too, but the plain
                    # schema and not strict: Ollama is a different implementation
                    # with its own schema support, and takes Pydantic's schema as
                    # it is (measured against real local models, RE#R105, 24 Oct 2026).
                    response_format={
                        "type": "json_schema",
                        "json_schema": {
                            "name": response_model.__name__,
                            "schema": openai_strict_schema(response_model),
                            "strict": True,
                        },
                    },
                    messages=[
                        {"role": "system", "content": system_prompt + schema_instruction},
                        {"role": "user", "content": user_prompt},
                    ],
                )

            # An Azure deployment's output ceiling is not in `_MODEL_MAX_OUTPUT_TOKENS`
            # (its name is the customer's own word), so the 64000 default can be refused:
            # Azure answers 400 and names the ceiling. Read it, retry ONCE at it, and
            # remember it so the rest of the run (and the preflight's client) start there.
            try:
                response = await send(cap)
            except openai.BadRequestError as exc:
                ceiling = azure_output_ceiling(azure_error_message(exc), cap)
                if ceiling is None:
                    raise
                remember_azure_ceiling(endpoint, request_model, ceiling)
                logger.info(
                    "azure_output_cap_learned | deployment=%s | requested=%d | ceiling=%d",
                    request_model, cap, ceiling,
                )
                cap = ceiling
                response = await send(cap)
            max_tokens = cap
        except asyncio.CancelledError:
            raise
        except Exception:
            self._record_call(
                request_model=request_model, response_model=None,
                input_chars=input_chars,
                elapsed_ms=int((time.perf_counter() - t0) * 1000),
                outcome="error", prompt_template=prompt_template,
                usage_source="missing",
            )
            raise

        input_tokens: int | None = None
        output_tokens: int | None = None
        usage_source: Literal["reported", "missing"] = "missing"
        if hasattr(response, "usage") and response.usage:
            input_tokens = response.usage.prompt_tokens
            output_tokens = response.usage.completion_tokens
            usage_source = "reported"
            self.tracker.record(input_tokens, output_tokens)
            logger.info(
                "LLM call: deployment=%s input_tokens=%d output_tokens=%d",
                self.settings.azure_deployment,
                input_tokens,
                output_tokens,
            )

        finish_reason = response.choices[0].finish_reason
        response_model_str = getattr(response, "model", None)
        elapsed_ms = int((time.perf_counter() - t0) * 1000)

        if finish_reason == "length":
            self._record_call(
                request_model=request_model, response_model=response_model_str,
                input_chars=input_chars, elapsed_ms=elapsed_ms,
                outcome="truncated", prompt_template=prompt_template,
                input_tokens=input_tokens, output_tokens=output_tokens,
                finish_reason=finish_reason, usage_source=usage_source,
            )
            raise TruncatedResponseError(
                f"LLM response truncated at the model output cap "
                f"(provider={self.provider}, model={request_model}, "
                f"max_tokens={max_tokens}).",
                provider=self.provider,
                model=request_model,
                requested_max_tokens=max_tokens,
                model_cap=(
                    _MODEL_MAX_OUTPUT_TOKENS.get(request_model)
                    or learned_azure_ceiling(self.settings.azure_endpoint, request_model)
                ),
            )

        declined = _declined(response.choices[0], "Azure OpenAI")
        self._record_call(
            request_model=request_model, response_model=response_model_str,
            input_chars=input_chars, elapsed_ms=elapsed_ms,
            outcome="error" if declined is not None else "ok", prompt_template=prompt_template,
            input_tokens=input_tokens, output_tokens=output_tokens,
            finish_reason=finish_reason, usage_source=usage_source,
        )

        if declined is not None:
            raise declined
        content = response.choices[0].message.content
        if content is None:
            raise RuntimeError("Empty response from Azure OpenAI")

        # Nulls are how a defaulted field says "nothing here" under strict
        # mode, which requires every property. Dropping them lets Pydantic
        # apply the default it already has.
        data = drop_nulls(json.loads(content))
        logger.debug(
            "LLM response fields: %s",
            {k: type(v).__name__ for k, v in data.items()}
            if isinstance(data, dict)
            else type(data).__name__,
        )
        return response_model.model_validate(data)

    async def _analyze_google(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        max_tokens: int,
        prompt_template: PromptTemplate | None,
        input_chars: int,
        t0: float,
    ) -> T:
        """Call Google Gemini API with native JSON schema for structured output."""
        from google import genai
        from google.genai import types

        if self._google_client is None:
            self._google_client = genai.Client(
                api_key=self.settings.google_api_key,
                http_options=types.HttpOptions(
                    timeout=int(_GEMINI_TIMEOUT_S * 1000),
                    # The SDK's own backoff (1 s doubling, 60 s cap); Retry-After unread.
                    retry_options=types.HttpRetryOptions(attempts=_CLOUD_MAX_RETRIES + 1),
                ),
            )

        client = self._google_client.aio

        schema = _flatten_schema_for_gemini(response_model.model_json_schema())

        logger.info("Calling Gemini API: model=%s", self.settings.llm_model)

        request_model = self.settings.llm_model
        params = request_params(
            "google", request_model, max_tokens, self.settings.llm_temperature
        )
        try:
            response = await client.models.generate_content(
                model=request_model,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    response_mime_type="application/json",
                    response_schema=schema,
                    max_output_tokens=params["max_output_tokens"],
                    temperature=params["temperature"],
                    thinking_config=(
                        types.ThinkingConfig(thinking_level=params["thinking_level"])
                        if "thinking_level" in params else None
                    ),
                ),
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            self._record_call(
                request_model=request_model, response_model=None,
                input_chars=input_chars,
                elapsed_ms=int((time.perf_counter() - t0) * 1000),
                outcome="error", prompt_template=prompt_template,
                usage_source="missing",
            )
            raise

        input_tokens: int | None = None
        output_tokens: int | None = None
        usage_source: Literal["reported", "missing"] = "missing"
        if hasattr(response, "usage_metadata") and response.usage_metadata:
            meta = response.usage_metadata
            input_tokens = meta.prompt_token_count or 0
            # Thinking is billed as output, and `candidates_token_count` leaves
            # it out. Direct Gemini calls do not switch thinking off (2.5 and
            # 3.x Flash think by default), so every Gemini output count and the
            # cost figures built on it were short of the bill until 17 Nov 2026.
            # OpenAI's `completion_tokens` already includes reasoning; this
            # makes Gemini mean the same.
            output_tokens = (meta.candidates_token_count or 0) + _count(
                getattr(meta, "thoughts_token_count", None)
            )
            usage_source = "reported"
            self.tracker.record(input_tokens, output_tokens)
            logger.info(
                "LLM call: model=%s input_tokens=%d output_tokens=%d",
                self.settings.llm_model,
                input_tokens,
                output_tokens,
            )

        finish_reason_obj = (
            response.candidates[0].finish_reason
            if response.candidates and response.candidates[0].finish_reason
            else None
        )
        # The SDK returns a `FinishReason` enum whose str() is
        # "FinishReason.MAX_TOKENS", which never matched the check below — so
        # a cut-off answer failed as bad JSON and quote extraction's
        # split-and-retry never ran. Read the member's name.
        finish_reason = (
            getattr(finish_reason_obj, "name", None) or str(finish_reason_obj)
            if finish_reason_obj else None
        )
        response_model_str = getattr(response, "model_version", None) or request_model
        elapsed_ms = int((time.perf_counter() - t0) * 1000)

        # Detect truncated response — Gemini uses "MAX_TOKENS" finish reason
        if finish_reason in ("MAX_TOKENS", "2"):
            self._record_call(
                request_model=request_model, response_model=response_model_str,
                input_chars=input_chars, elapsed_ms=elapsed_ms,
                outcome="truncated", prompt_template=prompt_template,
                input_tokens=input_tokens, output_tokens=output_tokens,
                finish_reason=finish_reason, usage_source=usage_source,
            )
            raise TruncatedResponseError(
                f"LLM response truncated at the model output cap "
                f"(provider={self.provider}, model={request_model}, "
                f"max_tokens={max_tokens}).",
                provider=self.provider,
                model=request_model,
                requested_max_tokens=max_tokens,
                model_cap=_MODEL_MAX_OUTPUT_TOKENS.get(request_model),
            )

        blocked = False
        if not response.text:
            feedback = getattr(response, "prompt_feedback", None)
            block = getattr(getattr(feedback, "block_reason", None), "name", None)
            blocked = finish_reason in _GEMINI_BLOCKS or block in _GEMINI_BLOCKS
        self._record_call(
            request_model=request_model, response_model=response_model_str,
            input_chars=input_chars, elapsed_ms=elapsed_ms,
            outcome="error" if blocked else "ok", prompt_template=prompt_template,
            input_tokens=input_tokens, output_tokens=output_tokens,
            finish_reason=finish_reason, usage_source=usage_source,
        )

        if not response.text:
            if blocked:
                raise ContentBlockedError("Gemini declined this text (safety block).")
            raise RuntimeError("Empty response from Gemini")

        data = json.loads(response.text)
        logger.debug(
            "LLM response fields: %s",
            {k: type(v).__name__ for k, v in data.items()}
            if isinstance(data, dict)
            else type(data).__name__,
        )
        return _validate_repairing(
            data, response_model, provider="google", model=request_model,
        )

    async def _analyze_local(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        max_tokens: int,
        prompt_template: PromptTemplate | None,
        input_chars: int,
        t0: float,
    ) -> T:
        """Call a local Ollama (or other OpenAI-compatible) server for the schema.

        Ollama is called on its native ``/api/chat`` (``ollama_chat_body``): the
        only request that sets the context window, with thinking off and
        overflow made an error. The schema goes as ``format`` and in the system
        prompt. Ollama's MLX runner refuses any format (501 "structured output
        is unavailable"); the client then asks without one, for the rest of its
        life, and the JSON is validated here as any reply is.

        A server that is not Ollama (``_local_is_ollama``) gets the request it
        got before 27 Nov 2026, on ``/v1``: ``response_format`` ``json_schema``,
        and ``json_object`` once it refuses that (remembered, as
        ``_analyze_anyllm`` does).

        A reply that doesn't parse or validate is retried as a follow-up turn
        naming what was wrong (``failure_summary``: field paths and error types,
        never the reply). Measured 24 Oct 2026 (RE#R105): under plain JSON mode
        llama3.2:3b answered with the schema itself, and resending the identical
        request got the identical echo; schema mode and a corrective turn each
        fixed the replayed failures.
        """

        # Add JSON schema instruction to the system prompt
        schema = response_model.model_json_schema()
        schema_instruction = (
            f"\n\nYou must respond with valid JSON matching this schema:\n"
            f"```json\n{json.dumps(schema, indent=2)}\n```"
        )

        model = self.settings.local_model
        logger.info("Calling local API: url=%s model=%s", self.settings.local_url, model)
        params = request_params(
            "local", model, max_tokens, self.settings.llm_temperature
        )
        schema_format: ResponseFormat = {
            "type": "json_schema",
            "json_schema": {"name": response_model.__name__, "schema": schema},
        }
        base_messages: list[ChatCompletionMessageParam] = [
            {"role": "system", "content": system_prompt + schema_instruction},
            {"role": "user", "content": user_prompt},
        ]
        messages = base_messages
        # No read timeout: _LOCAL_CALL_BACKSTOP_S bounds the call instead.
        import openai

        local_timeout = openai.Timeout(None, connect=_LOCAL_CONNECT_TIMEOUT_S)

        async def call_native(plain: bool) -> _LocalReply:
            # Ollama's own API: the only one that takes the context window.
            # think: false has no refusal to catch: Ollama 0.40.18 refuses only
            # think: true on a model that cannot think (server/routes.go), and
            # an Ollama from before the field ignores it.
            body = ollama_chat_body(
                model, list(messages), params, None if plain else schema,
            )
            reply = await self._ensure_ollama_client().post(
                "/api/chat", cast_to=object, body=body,
                options={"timeout": local_timeout},
            )
            return _native_reply(reply)

        async def call_openai(fmt: ResponseFormat) -> _LocalReply:
            response = await self._ensure_local_client().chat.completions.create(
                model=model,
                max_tokens=params["max_tokens"],
                temperature=params["temperature"],
                response_format=fmt,
                messages=messages,
                timeout=local_timeout,
            )
            return _openai_reply(response)

        async def call() -> _LocalReply:
            if await self._local_is_ollama():
                # What THIS request sends, read before it goes: three sessions'
                # first calls go out together, and the second 501 arrives after
                # the first has set the flag.
                plain = self._local_plain
                try:
                    return await call_native(plain)
                except Exception as exc:
                    if plain or not _refuses_structured_output(exc):
                        raise
                    # Ollama's MLX runner (gemma4:e4b on a Mac, 0.40.18) has no
                    # grammar. Resent at once, within the same attempt (a refused
                    # request is not a bad reply), and remembered for the client:
                    # the schema is in the system prompt, and the JSON is
                    # validated here as any reply is.
                    logger.warning(
                        "local_structured_output_refused | model=%s | "
                        "asking without a format and validating the reply",
                        model,
                    )
                    self._local_plain = True
                    return await call_native(True)
            if self._local_json_object:
                return await call_openai({"type": "json_object"})
            try:
                return await call_openai(schema_format)
            except Exception as exc:
                if not _refuses_json_schema(exc):
                    raise
                # Within the same attempt, as _analyze_anyllm does: a
                # refused format is not a bad reply.
                logger.warning(
                    "local_json_schema_refused | model=%s | error=%s | "
                    "falling back to json_object",
                    model, failure_summary(exc),
                )
                self._local_json_object = True
                return await call_openai({"type": "json_object"})

        # Retry logic for JSON parsing failures.
        # Token / elapsed accumulators sum across retries; one terminal
        # record_call is emitted at end of method (success, truncation,
        # error, or exhausted retries).
        max_retries = 3
        last_error: Exception | None = None
        sum_input_tokens = 0
        sum_output_tokens = 0
        any_usage = False
        last_finish_reason: str | None = None
        last_response_model: str | None = None
        attempts_used = 0

        for attempt in range(max_retries):
            attempts_used = attempt + 1
            try:
                try:
                    try:
                        response = await asyncio.wait_for(
                            call(), timeout=_LOCAL_CALL_BACKSTOP_S,
                        )
                    except asyncio.TimeoutError:
                        raise LocalCallTimeoutError(
                            f"local model call timeout: ran past "
                            f"{_LOCAL_CALL_BACKSTOP_S:.0f} s"
                        ) from None
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    over = _prompt_exceeds_window(exc)
                    self._record_call(
                        request_model=model, response_model=None,
                        input_chars=input_chars,
                        elapsed_ms=int((time.perf_counter() - t0) * 1000),
                        outcome="truncated" if over else "error",
                        prompt_template=prompt_template,
                        input_tokens=sum_input_tokens if any_usage else None,
                        output_tokens=sum_output_tokens if any_usage else None,
                        retry_count=max(attempts_used - 1, 0),
                        usage_source="reported" if any_usage else "missing",
                    )
                    if over:
                        # The transcript does not fit the window (truncate: false
                        # made Ollama say so). A truncation, so quote extraction
                        # splits the session as it does on a full answer.
                        raise TruncatedResponseError(
                            f"The prompt is longer than the local model's context "
                            f"window (provider={self.provider}, model={model}, "
                            f"context={params['num_ctx']}).",
                            provider=self.provider,
                            model=model,
                            requested_max_tokens=max_tokens,
                            model_cap=None,
                        ) from None
                    raise

                # Track token usage (Ollama provides this)
                if response.input_tokens is not None or response.output_tokens is not None:
                    inp = response.input_tokens or 0
                    out = response.output_tokens or 0
                    sum_input_tokens += inp
                    sum_output_tokens += out
                    any_usage = True
                    self.tracker.record(inp, out)
                    logger.info(
                        "LLM call: model=%s input_tokens=%d output_tokens=%d",
                        model, inp, out,
                    )

                last_finish_reason = response.finish_reason
                last_response_model = response.model

                # Detect truncated response
                if last_finish_reason == "length":
                    self._record_call(
                        request_model=model,
                        response_model=last_response_model,
                        input_chars=input_chars,
                        elapsed_ms=int((time.perf_counter() - t0) * 1000),
                        outcome="truncated", prompt_template=prompt_template,
                        input_tokens=sum_input_tokens if any_usage else None,
                        output_tokens=sum_output_tokens if any_usage else None,
                        finish_reason=last_finish_reason,
                        retry_count=attempts_used - 1,
                        usage_source="reported" if any_usage else "missing",
                    )
                    # With shift: false Ollama also stops "length" when the answer
                    # fills the context window, which max_tokens cannot fix.
                    raise TruncatedResponseError(
                        (
                            f"LLM response truncated at the model output cap or the "
                            f"context window (provider={self.provider}, model={model}, "
                            f"max_tokens={max_tokens}, context={params['num_ctx']})."
                        )
                        if self._local_native
                        else (
                            f"LLM response truncated at the model output cap "
                            f"(provider={self.provider}, model={model}, "
                            f"max_tokens={max_tokens})."
                        ),
                        provider=self.provider,
                        model=model,
                        requested_max_tokens=max_tokens,
                        model_cap=_MODEL_MAX_OUTPUT_TOKENS.get(model),
                    )

                content = response.content
                if content is None:
                    raise RuntimeError("Empty response from local model")

                data = _local_json(content)
                logger.debug(
                    "LLM response fields: %s",
                    {k: type(v).__name__ for k, v in data.items()}
                    if isinstance(data, dict)
                    else type(data).__name__,
                )
                if attempt < max_retries - 1:
                    validated = response_model.model_validate(data)
                else:
                    # The last attempt gets what the cloud providers get: repair, and
                    # failing that keep the items that validate and leave out the rest
                    # (owner call 56, 3 Nov 2026). Earlier attempts do not, because
                    # asking again may return the whole reply, and asking is free here.
                    validated = _validate_repairing(
                        data, response_model, provider="local", model=model,
                    )
                self._record_call(
                    request_model=model,
                    response_model=last_response_model,
                    input_chars=input_chars,
                    elapsed_ms=int((time.perf_counter() - t0) * 1000),
                    outcome="ok", prompt_template=prompt_template,
                    input_tokens=sum_input_tokens if any_usage else None,
                    output_tokens=sum_output_tokens if any_usage else None,
                    finish_reason=last_finish_reason,
                    retry_count=attempts_used - 1,
                    usage_source="reported" if any_usage else "missing",
                )
                return validated

            except TruncatedResponseError:
                # Output-cap truncation is not a JSON/validation failure — let
                # it propagate so s09 smart-split can catch and re-chunk.
                # Without this it would reach the retry below as if it were a
                # bad reply.
                raise
            except json.JSONDecodeError as e:
                last_error = e
                logger.debug(
                    "JSON parse failed (attempt %d/%d): %s",
                    attempt + 1, max_retries, failure_summary(e),
                )
            except ValidationError as e:
                # The reply, not the request: a server that rejects the request
                # with "validation" in its message (pydantic-backed ones do) has
                # already been recorded above and propagates as itself.
                last_error = e
                logger.debug(
                    "Schema validation failed (attempt %d/%d): %s",
                    attempt + 1, max_retries, failure_summary(e),
                )
            if attempt < max_retries - 1 and last_error is not None:
                # Ask again with what was wrong, not the identical request: a
                # small model echoed the schema the same way every time. The
                # turn carries field paths and error types only, never the reply
                # (the participant's words), and is built from the first request
                # each time so a retry never grows the context.
                messages = [*base_messages, {
                    "role": "user",
                    "content": (
                        "Your previous reply did not match the schema: "
                        f"{failure_summary(last_error)}. Reply again with one JSON "
                        "object that fills in the schema with your answer. Do not "
                        "repeat the schema itself."
                    ),
                }]
                await asyncio.sleep(0.5 * (attempt + 1))  # Backoff

        # All retries exhausted on parse/validation failures.
        self._record_call(
            request_model=model,
            response_model=last_response_model,
            input_chars=input_chars,
            elapsed_ms=int((time.perf_counter() - t0) * 1000),
            outcome="error", prompt_template=prompt_template,
            input_tokens=sum_input_tokens if any_usage else None,
            output_tokens=sum_output_tokens if any_usage else None,
            finish_reason=last_finish_reason,
            retry_count=max_retries - 1,
            usage_source="reported" if any_usage else "missing",
        )
        raise RuntimeError(
            f"Local model failed to produce valid JSON after {max_retries} attempts. "
            f"Last error: {failure_summary(last_error) if last_error is not None else None}. "
            f"Try a larger model (BRISTLENOSE_LOCAL_MODEL=gemma4:26b, with 32 GB of memory) "
            f"or use a cloud API (--llm claude)."
        )

    def _ensure_local_client(self) -> openai.AsyncOpenAI:
        """The OpenAI SDK pointed at ``local_url`` (``/v1``), for a server that is not Ollama."""
        import openai

        if self._local_client is None:
            self._local_client = openai.AsyncOpenAI(
                base_url=self.settings.local_url,
                api_key="ollama",  # Required by SDK but ignored by Ollama
            )
        return self._local_client

    def _ensure_ollama_client(self) -> openai.AsyncOpenAI:
        """The OpenAI SDK pointed at Ollama's root, for its native API.

        Its generic ``get``/``post`` keep the SDK's timeout, retries and
        exception classes, so a server that is down is the same
        ``APIConnectionError`` the ``/v1`` call raised, and the same recovery copy.
        """
        import openai

        from bristlenose.ollama import ollama_root

        if self._ollama_client is None:
            self._ollama_client = openai.AsyncOpenAI(
                base_url=ollama_root(self.settings.local_url),
                api_key="ollama",  # Required by SDK but ignored by Ollama
            )
        return self._ollama_client

    async def _local_is_ollama(self) -> bool:
        """Whether ``local_url`` is Ollama, asked once per client at ``GET /api/version``.

        Exact, not a guess from the URL: Ollama answers ``{"version": …}``;
        llama.cpp's server, LM Studio and vLLM answer 404 (or 405), or a body of
        another shape, and keep the ``/v1`` request. Anything else is not an
        answer and is not remembered: a connection error, or another status (a
        5xx, a proxy's 401), propagates as the call's error, as the ``/v1``
        call's did, and the next call asks again. Remembering it would send the
        whole run to ``/v1`` at Ollama's own small window.
        """
        if self._local_native is not None:
            return self._local_native
        import openai

        try:
            payload = await self._ensure_ollama_client().get("/api/version", cast_to=object)
        except openai.APIStatusError as exc:
            if exc.status_code not in _NOT_OLLAMA_STATUSES:
                raise
            payload = None
        except ValueError:  # a 200 that is not JSON
            payload = None
        self._local_native = is_ollama_version(payload)
        if not self._local_native:
            logger.info(
                "local_server_not_ollama | url=%s | asking on /v1, where the "
                "context window cannot be set",
                self.settings.local_url,
            )
        return self._local_native

    def _ensure_anyllm_provider(self) -> Any:
        """One any-llm provider object per client, reused for every call.

        any-llm's module-level ``acompletion`` builds a new SDK client per call;
        its own docs point production code at ``AnyLLM.create`` instead. Typed
        errors are switched on first (``anyllm.enable_unified_exceptions``).
        """
        if self._anyllm_provider is None:
            from any_llm import AnyLLM

            from bristlenose.llm import anyllm

            anyllm.enable_unified_exceptions()
            ready = anyllm.readiness(self.settings)
            if not ready.ready:
                self._validate_anyllm()  # raises with the reason
            self._anyllm_provider = AnyLLM.create(ready.inner, api_key=ready.api_key)
        return self._anyllm_provider

    async def _analyze_anyllm(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        max_tokens: int,
        prompt_template: PromptTemplate | None,
        input_chars: int,
        t0: float,
    ) -> T:
        """Call a provider through any-llm (docs/design-any-llm.md §4, §5.3b).

        The schema goes as a ``json_schema`` dict, never the Pydantic class:
        given a class, any-llm parses the reply itself and raises on truncation
        or bad JSON, discarding the content and the usage, so our repair and
        s09's split-and-retry would never run. We read the raw reply, check the
        finish reason, refusal and emptiness ourselves, and validate with
        ``_validate_repairing`` — the long tail makes no shape guarantee. The
        schema also goes in the system prompt, because repair can't mend a 400;
        a provider that refuses ``json_schema`` is retried once with
        ``json_object`` (as Ollama is called) and remembered for the session.
        """
        from bristlenose.llm import anyllm

        provider = self._ensure_anyllm_provider()
        model = self.settings.anyllm_model
        parts = anyllm.split_model(model)
        inner, model_id = parts if parts else ("", model)
        name = anyllm.display_name(inner)

        schema = response_model.model_json_schema()
        system = (
            system_prompt
            + "\n\nYou must respond with valid JSON matching this schema:\n"
            + f"```json\n{json.dumps(schema, indent=2)}\n```"
        )
        params = request_params(
            "anyllm", model, max_tokens, self.settings.llm_temperature
        )
        sent_cap = params.get("max_tokens")
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user_prompt},
        ]

        # One telemetry row per attempt, each with its own duration and
        # retry_count, so a schema retry doesn't read as one long first call.
        attempt_n = [0]
        attempt_t0 = [t0]

        def record(outcome: Literal["ok", "truncated", "error"], response: Any = None) -> None:
            usage = getattr(response, "usage", None)
            self._record_call(
                request_model=model,
                response_model=getattr(response, "model", None),
                input_chars=input_chars,
                elapsed_ms=int((time.perf_counter() - attempt_t0[0]) * 1000),
                retry_count=attempt_n[0],
                outcome=outcome, prompt_template=prompt_template,
                input_tokens=getattr(usage, "prompt_tokens", None) if usage else None,
                output_tokens=getattr(usage, "completion_tokens", None) if usage else None,
                finish_reason=(
                    response.choices[0].finish_reason
                    if response is not None and getattr(response, "choices", None)
                    else None
                ),
                usage_source="reported" if usage else "missing",
            )

        def truncated() -> TruncatedResponseError:
            cap = f"max_tokens={sent_cap}" if sent_cap else "the provider's default output cap"
            return TruncatedResponseError(
                f"LLM response truncated at {cap} (provider=anyllm, model={model}). "
                "Raise it with BRISTLENOSE_LLM_MAX_TOKENS.",
                provider=self.provider,
                model=model,
                requested_max_tokens=sent_cap or 0,
                model_cap=None,
            )

        async def call(fmt: dict[str, Any]) -> Any:
            # Our own retry on a rate limit or a provider 5xx. The built-in
            # providers get _CLOUD_MAX_RETRIES from their SDK clients; through
            # any-llm 1.27 there is no uniform way to set it (Mistral's SDK tries
            # once, the OpenAI SDK three times), and a small-tier 429 would
            # otherwise drop that participant's results. Honours Retry-After.
            from bristlenose.llm.failure_classifier import LLMFailureKind

            # A while, not a range: the reasoning refusal below resends at once
            # and spends no transport attempt. On the last one it used to fall
            # out of the loop as AssertionError("unreachable"), printed as the
            # session's reason. It can fire once per call: the resend no longer
            # carries reasoning_effort.
            attempt = 0
            while True:
                sent = params
                if getattr(self, "_anyllm_keeps_reasoning", False):
                    sent = {k: v for k, v in params.items() if k != "reasoning_effort"}
                try:
                    return await provider.acompletion(
                        model=model_id, messages=messages, response_format=fmt, **sent,
                    )
                except (asyncio.CancelledError, ValidationError):
                    raise
                except Exception as exc:
                    if "reasoning_effort" in sent and _refuses_reasoning_off(exc):
                        # "Reasoning is mandatory for this endpoint" (OpenRouter,
                        # Gemini 2.5 Pro, GPT-5 mini): the model thinks whatever
                        # we ask, so ask with its own default, for the session.
                        logger.warning(
                            "anyllm_reasoning_off_refused | model=%s | sending the model's default",
                            model,
                        )
                        self._anyllm_keeps_reasoning = True
                        continue
                    kind = anyllm.classify(exc)
                    transient = kind in (LLMFailureKind.RATE_LIMITED, LLMFailureKind.SERVER_ERROR)
                    if not transient or attempt == _CLOUD_MAX_RETRIES - 1:
                        raise
                    delay = _retry_after_seconds(exc) or min(2.0**attempt, 30.0)
                    logger.info(
                        "anyllm_retry | model=%s | attempt=%d | kind=%s | wait=%.1fs",
                        model, attempt + 1, kind.value, delay,
                    )
                    await asyncio.sleep(min(delay, 60.0))
                    attempt += 1

        schema_format = {
            "type": "json_schema",
            "json_schema": {"name": response_model.__name__, "schema": schema},
        }
        for attempt in range(_ANYLLM_SCHEMA_ATTEMPTS):
            attempt_n[0] = attempt
            attempt_t0[0] = time.perf_counter() if attempt else t0
            try:
                if getattr(self, "_anyllm_json_object", False):
                    response = await call({"type": "json_object"})
                else:
                    try:
                        response = await call(schema_format)
                    except Exception as exc:
                        if not _refuses_json_schema(exc):
                            raise
                        logger.warning(
                            "anyllm_json_schema_refused | model=%s | falling back to json_object",
                            model,
                        )
                        self._anyllm_json_object = True
                        response = await call({"type": "json_object"})
            except asyncio.CancelledError:
                raise
            except ValidationError as exc:
                # any-llm 1.27 validates the provider's reply against OpenAI's shape
                # and rejects a finish reason outside OpenAI's five (fixed in 1.38).
                # The reply is gone before we see it. Mistral's "model_length" (the
                # context window, its only cap once we send no max_tokens) is a
                # truncation, so it goes to split-and-retry; the input there is a
                # short enum string, safe to read. Anything else: never pass the
                # pydantic text on, which quotes the reply, which quotes the transcript.
                if any(
                    tuple(err.get("loc", ()))[-1:] == ("finish_reason",)
                    and err.get("input") == "model_length"
                    for err in exc.errors()
                ):
                    record("truncated")
                    raise truncated() from None
                record("error")
                raise UnreadableReplyError(
                    f"{name} returned a response any-llm couldn't read "
                    f"(provider=anyllm, model={model}; {_unreadable_fields(exc)})."
                ) from None
            except Exception:
                record("error")
                raise

            usage = getattr(response, "usage", None)
            if usage is not None:
                self.tracker.record(usage.prompt_tokens or 0, usage.completion_tokens or 0)
            if not getattr(response, "choices", None):
                record("error", response)
                raise RuntimeError(f"Empty response from {name} (provider=anyllm, model={model}).")
            choice = response.choices[0]
            if choice.finish_reason == "length":
                record("truncated", response)
                raise truncated()
            if choice.finish_reason == "content_filter" or getattr(choice.message, "refusal", None):
                record("error", response)
                raise ContentBlockedError(
                    f"{name} declined the request (provider=anyllm, model={model}, "
                    f"finish_reason={choice.finish_reason})."
                )
            content = choice.message.content
            if not content:
                record("error", response)
                raise RuntimeError(f"Empty response from {name} (provider=anyllm, model={model}).")
            try:
                data = json.loads(_strip_code_fence(content))
                result = _validate_repairing(data, response_model, provider="anyllm", model=model)
            except (json.JSONDecodeError, ValidationError) as exc:
                record("error", response)
                if attempt == _ANYLLM_SCHEMA_ATTEMPTS - 1:
                    raise
                # A reply that doesn't fit the schema is asked for again once,
                # as the Ollama route retries; with no temperature sent, a second
                # reply usually differs. One bad quote doesn't get here: salvage
                # keeps the rest. A reply whose items mostly fail, or that isn't
                # the shape at all, does (Mistral Small, 23 Oct 2026).
                logger.warning(
                    "anyllm_schema_retry | model=%s | schema=%s | error=%s",
                    model, response_model.__name__, type(exc).__name__,
                )
                continue
            record("ok", response)
            return result
        raise AssertionError("unreachable")  # pragma: no cover


#: A reply that doesn't fit the schema is asked for again once (any-llm only;
#: the Ollama route has its own three-attempt loop).
_ANYLLM_SCHEMA_ATTEMPTS = 2


def _unreadable_fields(exc: ValidationError) -> str:
    """Which fields of any-llm's reply failed, for the log: ``failure_summary``,
    plus a rejected ``finish_reason``'s value, which is a short provider enum
    (OpenRouter sends "error" when the host fails mid-reply), never reply text."""
    reasons = sorted({
        err["input"] for err in exc.errors()
        if tuple(err.get("loc", ()))[-1:] == ("finish_reason",)
        and isinstance(err.get("input"), str) and len(err["input"]) <= 32
        and err["input"].isprintable()
    })
    said = "".join(f", finish_reason={r!r}" for r in reasons)
    return failure_summary(exc) + said


def _retry_after_seconds(exc: BaseException) -> float | None:
    """The provider's Retry-After, in seconds. any-llm keeps the header verbatim,
    a string ("7"); the HTTP-date form is not worth parsing here."""
    raw = getattr(exc, "retry_after", None)
    try:
        return float(raw) if raw not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _strip_code_fence(content: str) -> str:
    """Drop a Markdown code fence around a JSON reply (```json … ```)."""
    text = content.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        if text.rstrip().endswith("```"):
            text = text.rstrip()[:-3]
    return text.strip()


def _refuses_json_schema(exc: BaseException) -> bool:
    """True when a provider refused the ``json_schema`` response format itself.

    A 400 (or any-llm's unsupported-parameter error) that names the response
    format: DeepSeek, for one, takes only ``json_object``. Anything else is a
    real failure and propagates.
    """
    text = str(exc).lower()
    names_format = "json_schema" in text or "response_format" in text
    if type(exc).__name__ == "UnsupportedParameterError":
        return names_format
    status = getattr(exc, "status_code", None)
    return names_format and status == 400


def _local_json(content: str) -> Any:
    """A local reply's JSON, read past what a model writes around it.

    The whole reply first. Failing that, the first JSON object in it: a reply
    asked for without a format (the MLX fallback) may open with a sentence, an
    empty thought block (Gemma 4 12B and up emit one with thinking off, per its
    model card, and Ollama was not checked to strip it on every path) or a
    fenced block, and may close with more prose. Only the FIRST ``{`` is tried:
    trying each would, on a reply whose outer object is broken, return one quote
    from inside it as if it were the answer. A preamble that itself holds a
    ``{`` is not read past. Raises the first ``json.JSONDecodeError``, which the
    caller retries. Used on every local path: under a grammar the whole reply
    parses, so the second read never runs there.
    """
    try:
        return json.loads(content)
    except json.JSONDecodeError as whole:
        start = content.find("{")
        if start == -1:
            raise
        try:
            return json.JSONDecoder().raw_decode(content, start)[0]
        except json.JSONDecodeError:
            raise whole from None


def _prompt_exceeds_window(exc: BaseException) -> bool:
    """True when Ollama refused a prompt longer than the context window.

    A 400 in Ollama's words, which ``truncate: false`` turns the GGUF runner's
    silent cut into ("the prompt is longer than the context length…",
    ``llm/llama_server.go``, v0.40.18), or llama-server's own ("exceeds the
    available context size"). Never matched on a server that is not Ollama:
    ``/v1`` sends no ``truncate``.
    """
    if getattr(exc, "status_code", None) != 400:
        return False
    from bristlenose.llm.failure_classifier import sdk_error_text

    text = sdk_error_text(exc).lower()
    return (
        "prompt is longer than the context length" in text
        or "exceeds the available context size" in text
    )


def _refuses_structured_output(exc: BaseException) -> bool:
    """True when Ollama refused structured output outright: its MLX runner.

    HTTP 501 with Ollama's own words, "structured output is unavailable"
    (``mlxrunner/grammar.go``, v0.40.18), whatever the format asked for. Only
    that: any other 5xx is a server failure and propagates.
    """
    from bristlenose.llm.failure_classifier import sdk_error_text

    return (
        getattr(exc, "status_code", None) == 501
        and "structured output is unavailable" in sdk_error_text(exc).lower()
    )


@dataclass(frozen=True)
class _LocalReply:
    """One local server's answer, in the fields ``_analyze_local`` reads."""

    content: str | None
    finish_reason: str | None
    input_tokens: int | None
    output_tokens: int | None
    model: str | None


def _native_reply(data: object) -> _LocalReply:
    """An Ollama ``/api/chat`` answer (``stream: false``)."""
    if not isinstance(data, dict):
        raise RuntimeError("Unexpected response from Ollama's /api/chat")
    message = data.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return _LocalReply(
        content=content if isinstance(content, str) else None,
        finish_reason=data.get("done_reason"),
        input_tokens=data.get("prompt_eval_count"),
        output_tokens=data.get("eval_count"),
        model=data.get("model"),
    )


def _openai_reply(response: Any) -> _LocalReply:
    """An OpenAI-compatible ``/v1/chat/completions`` answer."""
    usage = getattr(response, "usage", None)
    return _LocalReply(
        content=response.choices[0].message.content,
        finish_reason=response.choices[0].finish_reason,
        input_tokens=(usage.prompt_tokens or 0) if usage else None,
        output_tokens=(usage.completion_tokens or 0) if usage else None,
        model=getattr(response, "model", None),
    )


def _refuses_reasoning_off(exc: BaseException) -> bool:
    """True when a provider refused ``reasoning_effort="none"`` itself.

    A 400 (or any-llm's unsupported-parameter error) in the refusal's own words:
    OpenRouter answers a model that always thinks with "Reasoning is mandatory
    for this endpoint and cannot be disabled", any-llm with "'reasoning_effort'
    is not supported". Not the bare word: ``str(exc)`` is the whole body, and a
    model id (``deepseek-reasoner``) or a host's message about reasoning tokens
    would turn thinking back on for the rest of the run. Anything else propagates.
    """
    text = str(exc).lower()
    refuses = "reasoning_effort" in text or (
        "reasoning" in text and ("mandatory" in text or "disabled" in text)
    )
    if type(exc).__name__ == "UnsupportedParameterError":
        return refuses
    return refuses and getattr(exc, "status_code", None) == 400

