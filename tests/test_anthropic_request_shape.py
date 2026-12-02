"""Claude gets one of two request shapes, chosen per model.

Bristlenose was built on a forced tool (``tool_choice: {"type": "tool"}``).
Sonnet 5.5, Opus 5.5 and Fable 5.1/5.2 refuse that with a 400 before doing any
work (live, 2 Dec 2026), so every model outside ``_ANTHROPIC_FORCED_TOOL`` is
asked with tool_choice auto and a strict tool instead. The SDK is mocked here
and a mock accepts any keyword, so these tests pin what reaches
``messages.create`` and what comes back out; whether Anthropic accepts it is
``scripts/check-providers-live.py``'s question.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import BaseModel, Field

from bristlenose.config import BristlenoseSettings
from bristlenose.discussion import models as discussion_models
from bristlenose.llm import structured as st
from bristlenose.llm.client import (
    _ANTHROPIC_ACCEPTS_SAMPLING,
    _ANTHROPIC_FORCED_TOOL,
    LLMClient,
    request_params,
)
from bristlenose.llm.structured import QuoteExtractionResult, anthropic_strict_schema

# Every model that existed before the forced tool was refused keeps it.
_FORCED = ("claude-sonnet-4-6", "claude-haiku-4-5-20251001", "claude-opus-4-8", "claude-opus-5")
# The models that refuse it, Haiku 5.5, and unknown (future) ids.
_MODERN = (
    "claude-sonnet-5-5", "claude-opus-5-5", "claude-fable-5-2", "claude-haiku-5-5",
    "claude-sonnet-9-9",
)

_QUOTE_WITH_NULLS = {
    "start_timecode": "00:00:01",
    "end_timecode": "00:00:09",
    "text": "a quote",
    "topic_label": "onboarding",
    "quote_type": "general_context",
    "verbatim_excerpt": None,
    "researcher_context": None,
}


def _reply(*blocks: Any, stop_reason: str = "tool_use") -> SimpleNamespace:
    return SimpleNamespace(
        stop_reason=stop_reason,
        content=list(blocks),
        usage=SimpleNamespace(input_tokens=100, output_tokens=5),
        model="m",
    )


def _tool(payload: dict[str, Any]) -> SimpleNamespace:
    return SimpleNamespace(type="tool_use", name="structured_output", input=payload)


def _text() -> SimpleNamespace:
    return SimpleNamespace(type="text", text="Here are the quotes: ...")


def _client(model: str, *replies: SimpleNamespace) -> tuple[LLMClient, AsyncMock]:
    client = LLMClient(
        BristlenoseSettings(  # type: ignore[arg-type]
            llm_provider="anthropic",
            anthropic_api_key="sk-ant-test-key",
            llm_model=model,
            llm_max_tokens=8192,
        )
    )
    sdk = AsyncMock()
    sdk.messages.create = AsyncMock(side_effect=list(replies))
    client._anthropic_client = sdk
    return client, sdk.messages.create


async def _run(client: LLMClient) -> QuoteExtractionResult:
    return await client.analyze(
        system_prompt="sys", user_prompt="usr", response_model=QuoteExtractionResult,
    )


def _keys(node: Any, *, names: bool = False) -> set[str]:
    """Every schema keyword in ``node``, skipping property and model names."""
    if isinstance(node, list):
        return set().union(*(_keys(v) for v in node)) if node else set()
    if not isinstance(node, dict):
        return set()
    if names:
        return set().union(*(_keys(v) for v in node.values())) if node else set()
    out = set(node)
    for k, v in node.items():
        out |= _keys(v, names=k in ("properties", "$defs"))
    return out


class TestShapeByModel:
    def test_the_fixture_models_are_on_the_side_they_claim(self) -> None:
        assert set(_FORCED) <= _ANTHROPIC_FORCED_TOOL
        assert not set(_MODERN) & _ANTHROPIC_FORCED_TOOL

    def test_the_gate_is_in_the_shared_request_builder(self) -> None:
        """Gated in ``request_params``, which the preflight also reads, not at
        the call site (gotchas.md § Testing LLM calls)."""
        for model in _FORCED:
            assert request_params("anthropic", model, 64000, 0.1)["forced_tool"] is True
        for model in _MODERN:
            assert request_params("anthropic", model, 64000, 0.1)["forced_tool"] is False

    def test_dropping_sampling_does_not_move_a_model_off_the_forced_tool(self) -> None:
        """The two sunset lists retire separately: a model leaving the sampling
        list must not silently change tool shape."""
        assert _ANTHROPIC_FORCED_TOOL is not _ANTHROPIC_ACCEPTS_SAMPLING
        assert _ANTHROPIC_ACCEPTS_SAMPLING <= _ANTHROPIC_FORCED_TOOL

    @pytest.mark.asyncio
    @pytest.mark.parametrize("model", _FORCED)
    async def test_listed_models_keep_the_forced_tool_unchanged(self, model: str) -> None:
        client, create = _client(model, _reply(_tool({"quotes": []})))
        await _run(client)
        kw = create.await_args.kwargs
        assert kw["tool_choice"] == {"type": "tool", "name": "structured_output"}
        assert kw["system"] == "sys"
        assert "strict" not in kw["tools"][0]
        assert kw["tools"][0]["input_schema"] == QuoteExtractionResult.model_json_schema()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("model", _MODERN)
    async def test_every_other_model_gets_auto_and_a_strict_tool(self, model: str) -> None:
        client, create = _client(model, _reply(_tool({"quotes": []})))
        await _run(client)
        kw = create.await_args.kwargs
        assert kw["tool_choice"] == {"type": "auto", "disable_parallel_tool_use": True}
        assert kw["tools"][0]["strict"] is True
        assert kw["tools"][0]["input_schema"] == anthropic_strict_schema(QuoteExtractionResult)
        assert kw["system"].startswith("sys")
        assert "`structured_output` tool" in kw["system"]


class TestModernReply:
    @pytest.mark.asyncio
    async def test_nulls_from_the_strict_tool_become_pydantic_defaults(self) -> None:
        client, _ = _client("claude-sonnet-5-5", _reply(_tool({"quotes": [_QUOTE_WITH_NULLS]})))
        result = await _run(client)
        assert result.quotes[0].verbatim_excerpt == ""
        assert result.quotes[0].researcher_context is None

    @pytest.mark.asyncio
    async def test_a_reply_without_the_tool_is_asked_once_more(self) -> None:
        client, create = _client(
            "claude-sonnet-5-5",
            _reply(_text(), stop_reason="end_turn"),
            _reply(_tool({"quotes": [_QUOTE_WITH_NULLS]})),
        )
        result = await _run(client)
        assert len(result.quotes) == 1
        assert create.await_count == 2
        first, second = (c.kwargs for c in create.await_args_list)
        # The second ask is the same request, not one with the tool line twice.
        assert second["system"] == first["system"]
        assert second["system"].count("`structured_output` tool") == 1

    @pytest.mark.asyncio
    async def test_a_second_miss_fails_rather_than_looping(self) -> None:
        client, create = _client(
            "claude-sonnet-5-5",
            _reply(_text(), stop_reason="end_turn"),
            _reply(_text(), stop_reason="end_turn"),
        )
        with pytest.raises(RuntimeError, match="No structured output"):
            await _run(client)
        assert create.await_count == 2

    @pytest.mark.asyncio
    async def test_the_forced_shape_is_never_asked_twice(self) -> None:
        client, create = _client("claude-sonnet-4-6", _reply(_text(), stop_reason="end_turn"))
        with pytest.raises(RuntimeError, match="No structured output"):
            await _run(client)
        assert create.await_count == 1

    @pytest.mark.asyncio
    async def test_an_unanswered_reply_is_not_recorded_as_ok(self) -> None:
        """The cohort baselines keep only `ok` rows; a reply with no answer in
        it would teach the forecast that a call costs what a miss cost."""
        client, _ = _client(
            "claude-sonnet-5-5",
            _reply(_text(), stop_reason="end_turn"),
            _reply(_tool({"quotes": []})),
        )
        client._record_call = MagicMock()  # type: ignore[method-assign]
        await _run(client)
        outcomes = [c.kwargs["outcome"] for c in client._record_call.call_args_list]
        assert outcomes == ["error", "ok"]


class TestStrictSchema:
    # Claude's strict tool use refuses these with a 400 ("For 'integer' type,
    # property 'minimum' is not supported", live 2 Dec 2026).
    REFUSED = {
        "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf",
        "minLength", "maxLength", "minItems", "maxItems",
    }

    def _models(self) -> list[type[BaseModel]]:
        # The pipeline's response models, and the discussion lens's, which go
        # through the same analyze() (discussion/stage.py).
        models = [
            getattr(mod, n) for mod in (st, discussion_models) for n in dir(mod)
            if isinstance(getattr(mod, n), type)
            and issubclass(getattr(mod, n), BaseModel)
            and getattr(mod, n).__module__ == mod.__name__
        ]
        assert len(models) > 15, "found suspiciously few response models"
        assert {"SpineOut", "RouteBatchOut"} <= {m.__name__ for m in models}
        return models

    def test_no_response_model_sends_a_refused_keyword(self) -> None:
        for model in self._models():
            assert not _keys(anthropic_strict_schema(model)) & self.REFUSED, model.__name__

    def test_the_fixture_reaches_a_constraint_we_do_send(self) -> None:
        """Guards the test above against vacuity: some model must carry a
        constraint in its plain schema for the strip to matter."""
        assert any(
            _keys(st.openai_strict_schema(m)) & self.REFUSED for m in self._models()
        )

    def test_strict_invariants_survive_the_strip(self) -> None:
        def objects(node: Any, *, names: bool = False) -> list[dict[str, Any]]:
            if isinstance(node, list):
                return [o for v in node for o in objects(v)]
            if not isinstance(node, dict):
                return []
            if names:
                return [o for v in node.values() for o in objects(v)]
            found = [node] if "properties" in node else []
            for k, v in node.items():
                found += objects(v, names=k in ("properties", "$defs"))
            return found

        for model in self._models():
            for obj in objects(anthropic_strict_schema(model)):
                assert obj["additionalProperties"] is False, model.__name__
                assert set(obj["required"]) == set(obj["properties"]), model.__name__

    def test_a_field_named_like_a_keyword_survives(self) -> None:
        class Range(BaseModel):
            minimum: int = Field(ge=0)
            maximum: int

        schema = anthropic_strict_schema(Range)
        assert set(schema["properties"]) == {"minimum", "maximum"}
        assert "minimum" not in schema["properties"]["minimum"]
