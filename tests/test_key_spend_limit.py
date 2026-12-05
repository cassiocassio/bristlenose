"""A ChatGPT key at its own spend limit is told apart from an empty account.

OpenAI answers both with a 429 of ``type`` ``insufficient_quota``; only ``code`` differs
(``api_key_spend_limit_exceeded`` for the key's "Monthly spend limit", captured 5 Dec 2026
from a real key with a $0.10 hard limit while its account had credit). The remedy differs
too: adding credit does not lift a key's limit, so every surface that said "top up" now
says "raise the limit on this key" for this case (owner-approved wording, 5 Dec 2026).

Built from the captured reply, through the openai SDK's own exception factory, in both
the 3.26 shape (body words in ``str(exc)``) and the newer one (``"Error code: 429"`` alone).
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from bristlenose.events import Cause, CauseCategoryEnum
from bristlenose.llm.failure_classifier import LLMFailureKind, classify_exception

# The reply as captured, the key and account ids replaced.
KEY_LIMIT_BODY = {"error": {
    "message": "Your API key has reached its configured spend limit. Update your limit at "
               "https://platform.openai.com/goto/api-keys/key_X?target_org_id=org_X"
               "&target_project_id=proj_X",
    "type": "insufficient_quota", "param": None, "code": "api_key_spend_limit_exceeded",
}}
ACCOUNT_BODY = {"error": {
    "message": "You exceeded your current quota, please check your plan and billing details.",
    "type": "insufficient_quota", "param": None, "code": "insufficient_quota",
}}

SDK_SHAPES = pytest.mark.parametrize("bare_str", [False, True], ids=["sdk-3.26", "newer-sdk"])


def sdk_429(body: dict[str, Any], *, bare_str: bool = False) -> BaseException:
    import httpx
    import openai

    req = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    resp = httpx.Response(429, request=req, json=body)
    if bare_str:
        return openai.RateLimitError("Error code: 429", response=resp, body=body["error"])
    return openai.OpenAI(api_key="k")._make_status_error_from_response(resp)


# --- the classifier -------------------------------------------------------------------


@SDK_SHAPES
def test_the_key_limit_is_its_own_kind(bare_str: bool) -> None:
    assert classify_exception("openai", sdk_429(KEY_LIMIT_BODY, bare_str=bare_str)) is (
        LLMFailureKind.KEY_SPEND_LIMIT
    )


@SDK_SHAPES
def test_an_empty_account_is_still_out_of_credit(bare_str: bool) -> None:
    assert classify_exception("openai", sdk_429(ACCOUNT_BODY, bare_str=bare_str)) is (
        LLMFailureKind.OUT_OF_CREDIT
    )


def test_the_code_is_read_only_for_chatgpt() -> None:
    # Azure bills by subscription; its quota is a rate limit, whatever the code says.
    assert classify_exception("azure", sdk_429(KEY_LIMIT_BODY)) is not (
        LLMFailureKind.KEY_SPEND_LIMIT
    )


# --- the run's cause ------------------------------------------------------------------


@SDK_SHAPES
def test_a_run_records_out_of_credit_with_the_key_flag(bare_str: bool) -> None:
    from bristlenose.run_lifecycle import _build_cause, categorise_exception

    exc = sdk_429(KEY_LIMIT_BODY, bare_str=bare_str)
    cause = categorise_exception(exc, provider="openai")
    assert cause.category is CauseCategoryEnum.OUT_OF_CREDIT
    assert cause.key_spend_limit is True
    built = _build_cause(exc, stage="quote_extraction", provider="openai")
    assert built.category is CauseCategoryEnum.OUT_OF_CREDIT
    assert built.key_spend_limit is True
    # The flag reaches the events log under the name the Mac app decodes.
    assert json.loads(built.model_dump_json())["key_spend_limit"] is True


def test_an_empty_account_carries_no_key_flag() -> None:
    from bristlenose.run_lifecycle import _build_cause

    built = _build_cause(sdk_429(ACCOUNT_BODY), stage="quote_extraction", provider="openai")
    assert built.category is CauseCategoryEnum.OUT_OF_CREDIT
    assert built.key_spend_limit is None


def test_the_provider_less_path_reads_the_code_in_the_text() -> None:
    from bristlenose.run_lifecycle import categorise_exception

    exc = RuntimeError("Error code: 429 - {'error': {'code': 'api_key_spend_limit_exceeded'}}")
    cause = categorise_exception(exc)
    assert cause.category is CauseCategoryEnum.OUT_OF_CREDIT
    assert cause.key_spend_limit is True


def test_an_older_log_without_the_field_still_reads() -> None:
    cause = Cause.model_validate({"category": "out_of_credit", "message": "x"})
    assert cause.key_spend_limit is None


# --- the CLI banner ---------------------------------------------------------------------


def _banner(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *, key_limit: bool) -> list[str]:
    from bristlenose import cli

    lines: list[str] = []
    monkeypatch.setattr(cli.console, "print", lambda *a, **k: lines.append(" ".join(map(str, a))))
    monkeypatch.setattr(cli, "_say", lambda kind, text: lines.append(text))
    cause = Cause(category=CauseCategoryEnum.OUT_OF_CREDIT, message="x", provider="openai",
                  stage="quote_extraction", key_spend_limit=True if key_limit else None)
    settings = SimpleNamespace(llm_provider="openai", llm_model="gpt-6.1-terra")
    cli._print_pipeline_failure(cause, tmp_path / "interviews", settings)
    return [line for line in lines if line.strip()]


def test_the_banner_sends_a_key_at_its_limit_to_the_keys_page(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    lines = _banner(monkeypatch, tmp_path, key_limit=True)
    assert lines[0] == "Your ChatGPT key reached its spend limit."
    assert lines[1].strip() == (
        "The limit is on this key, so adding credit to your account won't lift it."
    )
    assert lines[2].strip() == "Raise it at https://platform.openai.com/api-keys"
    assert lines[3].strip().startswith("then run") and lines[3].strip().endswith("again.")
    assert not any("Top up" in line or "billing" in line for line in lines)


def test_the_banner_for_an_empty_account_is_unchanged(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    lines = _banner(monkeypatch, tmp_path, key_limit=False)
    assert lines[0] == "Your ChatGPT account ran out of credit."
    assert lines[1].strip().startswith("Top up at ")


# --- the key check ----------------------------------------------------------------------


@SDK_SHAPES
def test_the_key_check_names_the_key_limit(monkeypatch: pytest.MonkeyPatch, bare_str: bool) -> None:
    from unittest.mock import MagicMock

    import openai

    from bristlenose.preflight.api_key import _validate_openai

    client = MagicMock()
    client.chat.completions.create.side_effect = sdk_429(KEY_LIMIT_BODY, bare_str=bare_str)
    monkeypatch.setattr(openai, "OpenAI", lambda **kw: client)
    result = _validate_openai("sk-key", "gpt-4o-mini")
    assert not result.ok
    assert result.error_class == "key_spend_limit"


def test_the_key_check_sentence() -> None:
    from bristlenose.llm.billing_hints import recovery_message

    assert recovery_message("openai", "key_spend_limit") == (
        "Your ChatGPT key has reached its spend limit.\n"
        "Raise the limit at https://platform.openai.com/api-keys, or use another key, "
        "and re-run."
    )


# --- the sidecar's refusal line and AutoCode -------------------------------------------


def test_the_refusal_line_says_key_spend_limit() -> None:
    from bristlenose.llm.refusal_report import build_payload

    payload = build_payload("openai", sdk_429(KEY_LIMIT_BODY, bare_str=True))
    assert payload["kind"] == "key_spend_limit"
    assert "Your API key" not in json.dumps(payload)  # codes only, never the body


def test_autocode_stores_the_kind_and_holds_its_catch_up() -> None:
    from bristlenose.server.autocode import failure_text
    from bristlenose.server.autocode_catch_up import KEY_OR_CREDIT_KINDS

    _message, kind = failure_text("openai", sdk_429(KEY_LIMIT_BODY))
    assert kind == "key_spend_limit"
    assert kind in KEY_OR_CREDIT_KINDS  # a retry cannot mend it


# --- the strings ------------------------------------------------------------------------

_LOCALES = Path(__file__).resolve().parent.parent / "bristlenose" / "locales"
_TERMS = json.loads((_LOCALES / "vendor-terms.json").read_text(encoding="utf-8"))
_ROW = _TERMS["chatgpt_spend_limit"]

# The owner-approved English, 5 Dec 2026.
APPROVED = {
    "desktop.providerProblem.keySpendLimit.pill": "{{provider}} · spend limit reached",
    "desktop.providerProblem.keySpendLimit.title": "Your {{provider}} key reached its spend limit",
    "desktop.providerProblem.keySpendLimit.body":
        "Raise the limit on this key to run new analysis or coding.",
    "desktop.providerProblem.raiseLimit": "Raise limit…",
    "desktop.llmSettings.status.keySpendLimit": "Spend limit reached",
    "desktop.llmSettings.validation.keySpendLimit":
        "Your {{provider}} key reached the spend limit set on it. Raise the limit to use it again.",
    "desktop.pipeline.failure.keySpendLimit": "Your {{provider}} key reached its spend limit.",
    "desktop.pipeline.diagnostic.header.failedKeySpendLimitGeneric": "Spend limit reached",
    "desktop.pipeline.diagnostic.header.failedKeySpendLimit":
        "{{provider}} key at its spend limit",
    "common.codebook.autocodeFailure.keySpendLimit":
        "Your AI provider key reached its spend limit.",
}


def _value(locale: str, dotted: str) -> str:
    namespace, *path = dotted.split(".")
    data = json.loads((_LOCALES / locale / f"{namespace}.json").read_text(encoding="utf-8"))
    data = data.get(namespace, data)
    for part in path:
        data = data[part]
    assert isinstance(data, str)
    return data


def test_the_english_is_the_approved_wording() -> None:
    for key, english in APPROVED.items():
        assert _value("en", key) == english, key


def test_the_row_covers_every_full_locale() -> None:
    shipped = sorted(
        p.name for p in _LOCALES.iterdir()
        if p.is_dir() and p.name != "zh-Hant-HK" and (p / "desktop.json").exists()
    )
    assert sorted(_ROW["locales"]) == shipped
    assert set(_ROW["keys"]) <= set(APPROVED)


@pytest.mark.parametrize("locale", sorted(_ROW["locales"]))
def test_every_language_says_spend_limit_with_one_noun(locale: str) -> None:
    stem = _ROW["locales"][locale]["stem"]
    assert stem.strip() and stem == stem.lower()
    for key in _ROW["keys"]:
        assert stem in _value(locale, key).lower(), (locale, key)


@pytest.mark.parametrize("locale", sorted(_ROW["locales"]))
def test_every_language_keeps_the_provider_and_the_ellipsis(locale: str) -> None:
    for key, english in APPROVED.items():
        value = _value(locale, key)
        assert value.strip(), (locale, key)
        assert ("{{provider}}" in value) == ("{{provider}}" in english), (locale, key)
    assert _value(locale, "desktop.providerProblem.raiseLimit")[-1] in "…⋯", locale
