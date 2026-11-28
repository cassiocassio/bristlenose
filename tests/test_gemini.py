"""Tests for Gemini provider: schema flattener, client method, doctor checks."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from bristlenose.config import BristlenoseSettings, load_settings
from bristlenose.llm.client import LLMClient, _flatten_schema_for_gemini
from bristlenose.llm.pricing import PRICING, PRICING_URLS, estimate_cost
from bristlenose.providers import PROVIDERS, resolve_provider

# ---------------------------------------------------------------------------
# Schema flattener
# ---------------------------------------------------------------------------


class TestFlattenSchemaForGemini:
    def test_simple_schema_unchanged(self) -> None:
        """Schema with no $defs or anyOf passes through cleanly."""
        schema = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "count": {"type": "integer"},
            },
            "required": ["name", "count"],
        }
        result = _flatten_schema_for_gemini(schema)
        assert result["type"] == "object"
        assert result["properties"]["name"] == {"type": "string"}
        assert result["properties"]["count"] == {"type": "integer"}

    def test_resolves_defs_and_refs(self) -> None:
        """$defs + $ref pointers are inlined."""
        schema = {
            "$defs": {
                "Item": {
                    "type": "object",
                    "properties": {"label": {"type": "string"}},
                    "required": ["label"],
                }
            },
            "type": "object",
            "properties": {
                "items": {
                    "type": "array",
                    "items": {"$ref": "#/$defs/Item"},
                }
            },
            "required": ["items"],
        }
        result = _flatten_schema_for_gemini(schema)
        # $defs should be gone
        assert "$defs" not in result
        # items should be inlined
        inner = result["properties"]["items"]["items"]
        assert inner["type"] == "object"
        assert inner["properties"]["label"] == {"type": "string"}

    def test_simplifies_anyof_with_null(self) -> None:
        """anyOf [string, null] is simplified to string."""
        schema = {
            "type": "object",
            "properties": {
                "comment": {
                    "anyOf": [{"type": "string"}, {"type": "null"}],
                    "default": None,
                }
            },
        }
        result = _flatten_schema_for_gemini(schema)
        prop = result["properties"]["comment"]
        assert "anyOf" not in prop
        assert prop["type"] == "string"
        assert "default" not in prop

    def test_strips_title_keys(self) -> None:
        """title keys are removed throughout the schema."""
        schema = {
            "title": "MyModel",
            "type": "object",
            "properties": {
                "name": {"title": "Name", "type": "string"},
            },
        }
        result = _flatten_schema_for_gemini(schema)
        assert "title" not in result
        assert "title" not in result["properties"]["name"]

    def test_keeps_a_property_named_title(self) -> None:
        """A field called ``title`` is data, not an annotation: it stays, with its
        own title annotation stripped, and ``required`` still matches."""
        schema = {
            "title": "Section",
            "type": "object",
            "properties": {
                "title": {"title": "Title", "type": "string"},
                "kind": {"title": "Kind", "type": "string"},
            },
            "required": ["title"],
        }
        result = _flatten_schema_for_gemini(schema)
        assert "title" not in result
        assert result["properties"]["title"] == {"type": "string"}
        assert "title" not in result["properties"]["kind"]
        assert result["required"] == ["title"]

    def test_every_discussion_response_schema_defines_what_it_requires(self) -> None:
        """Gemini refuses a schema whose ``required`` names a property it lacks; the
        guide parse (``SpineOut``, sections with a ``title`` field) hit exactly that."""
        from bristlenose.discussion.models import (
            ConsolidateOut,
            RouteBatchOut,
            SessionLabelsOut,
            SpineOut,
        )

        def objects(node: object) -> list[dict]:
            found: list[dict] = []
            if isinstance(node, dict):
                if node.get("type") == "object":
                    found.append(node)
                for v in node.values():
                    found += objects(v)
            elif isinstance(node, list):
                for v in node:
                    found += objects(v)
            return found

        for model in (SpineOut, SessionLabelsOut, ConsolidateOut, RouteBatchOut):
            flat = _flatten_schema_for_gemini(model.model_json_schema())
            for obj in objects(flat):
                missing = set(obj.get("required", [])) - set(obj.get("properties", {}))
                assert not missing, (model.__name__, missing)

    def test_does_not_mutate_original(self) -> None:
        """Original schema is not modified."""
        schema = {
            "$defs": {"Item": {"type": "object", "properties": {"x": {"type": "integer"}}}},
            "type": "object",
            "properties": {"items": {"type": "array", "items": {"$ref": "#/$defs/Item"}}},
        }
        original_str = json.dumps(schema)
        _flatten_schema_for_gemini(schema)
        assert json.dumps(schema) == original_str

    def test_preserves_non_null_anyof(self) -> None:
        """anyOf with >1 non-null variant is preserved."""
        schema = {
            "type": "object",
            "properties": {
                "value": {
                    "anyOf": [{"type": "string"}, {"type": "integer"}],
                }
            },
        }
        result = _flatten_schema_for_gemini(schema)
        # Should still have anyOf since both are non-null
        assert "anyOf" in result["properties"]["value"]

    def test_real_quote_extraction_schema(self) -> None:
        """Flattens the actual QuoteExtractionResult schema without errors."""
        from bristlenose.llm.structured import QuoteExtractionResult

        schema = QuoteExtractionResult.model_json_schema()
        result = _flatten_schema_for_gemini(schema)

        # $defs resolved
        assert "$defs" not in result
        # anyOf fields simplified
        items_props = result["properties"]["quotes"]["items"]["properties"]
        assert "anyOf" not in items_props.get("researcher_context", {})
        assert "anyOf" not in items_props.get("sentiment", {})
        # Core fields intact
        assert items_props["text"]["type"] == "string"
        assert items_props["start_timecode"]["type"] == "string"

    def test_all_response_models(self) -> None:
        """Every LLM response model flattens without error."""
        from bristlenose.llm.structured import (
            QuoteExtractionResult,
            ScreenClusteringResult,
            SpeakerRoleAssignment,
            ThematicGroupingResult,
            TopicSegmentationResult,
        )

        for model_cls in [
            SpeakerRoleAssignment,
            TopicSegmentationResult,
            QuoteExtractionResult,
            ScreenClusteringResult,
            ThematicGroupingResult,
        ]:
            schema = model_cls.model_json_schema()
            result = _flatten_schema_for_gemini(schema)
            assert "$defs" not in result
            assert "title" not in result
            # Should still be a valid object schema
            assert result["type"] == "object"


# ---------------------------------------------------------------------------
# Provider registry
# ---------------------------------------------------------------------------


class TestGoogleProviderSpec:
    def test_google_spec(self) -> None:
        spec = PROVIDERS["google"]
        assert spec.name == "google"
        assert spec.display_name == "Gemini"
        assert "gemini" in spec.aliases
        # Not the literal — Gemini retires models for new users without a
        # shutdown date, so pinning a version here defended a 404. A default
        # must exist; which one is providers.py's to say.
        assert spec.default_model
        assert spec.sdk_module == "google.genai"
        assert len(spec.config_fields) == 1

    def test_resolve_gemini_alias(self) -> None:
        assert resolve_provider("gemini") == "google"
        assert resolve_provider("Gemini") == "google"
        assert resolve_provider("google") == "google"

    def test_load_settings_normalises_gemini(self) -> None:
        settings = load_settings(llm_provider="gemini")
        assert settings.llm_provider == "google"

    def test_load_settings_preserves_google(self) -> None:
        settings = load_settings(llm_provider="google")
        assert settings.llm_provider == "google"


# ---------------------------------------------------------------------------
# Pricing
# ---------------------------------------------------------------------------


class TestGeminiPricing:
    def test_gemini_flash_in_pricing_table(self) -> None:
        assert "gemini-2.5-flash" in PRICING

    def test_gemini_pro_in_pricing_table(self) -> None:
        assert "gemini-2.5-pro" in PRICING

    def test_gemini_flash_cost_estimate(self) -> None:
        """Asserts the ARITHMETIC, not the rates.

        This previously pinned ``0.15 + 3.50`` — a price that was wrong in
        both directions (Google charges $0.30 in / $2.50 out). So the suite was
        actively defending an incorrect figure, and the only way to correct the
        table was to "break" a passing test. Rates belong to the vendor and
        change without notice; what we can honestly test is that a million
        tokens each way costs input-rate plus output-rate.
        """
        rate_in, rate_out = PRICING["gemini-2.5-flash"]
        cost = estimate_cost("gemini-2.5-flash", 1_000_000, 1_000_000)
        assert cost is not None
        assert cost == rate_in + rate_out

    def test_google_in_pricing_urls(self) -> None:
        assert "google" in PRICING_URLS


# ---------------------------------------------------------------------------
# LLM client
# ---------------------------------------------------------------------------


def _google_settings(**overrides: object) -> BristlenoseSettings:
    """Create settings configured for Google provider."""
    defaults: dict[str, object] = {
        "llm_provider": "google",
        "google_api_key": "AIzaSyTest123456789",
        "llm_model": "gemini-2.5-flash",
        "output_dir": Path("/tmp/bristlenose-test-output"),
    }
    defaults.update(overrides)
    return BristlenoseSettings(**defaults)  # type: ignore[arg-type]


class TestLLMClientGoogleValidation:
    def test_missing_google_key_raises(self) -> None:
        settings = _google_settings(google_api_key="")
        with pytest.raises(ValueError, match="Gemini API key not set"):
            LLMClient(settings)

    def test_present_google_key_ok(self) -> None:
        settings = _google_settings()
        client = LLMClient(settings)
        assert client.provider == "google"


class TestLLMClientAnalyzeGoogle:
    @pytest.mark.asyncio
    async def test_analyze_google_structured_output(self) -> None:
        """Mock Gemini SDK and verify structured output parsing."""
        from pydantic import BaseModel, Field

        class SimpleResult(BaseModel):
            answer: str = Field(description="The answer")

        settings = _google_settings()
        client = LLMClient(settings)

        # Build a mock response
        mock_response = MagicMock()
        mock_response.text = '{"answer": "hello"}'
        mock_response.usage_metadata = MagicMock()
        mock_response.usage_metadata.prompt_token_count = 100
        mock_response.usage_metadata.candidates_token_count = 50

        # Mock the genai module
        mock_genai_client = MagicMock()
        mock_aio = MagicMock()
        mock_aio.models.generate_content = MagicMock(return_value=mock_response)
        mock_genai_client.aio = mock_aio

        client._google_client = mock_genai_client

        # Make the mock coroutine

        async def mock_generate(*args, **kwargs):
            return mock_response

        mock_aio.models.generate_content = mock_generate

        result = await client.analyze(
            system_prompt="You are helpful.",
            user_prompt="Say hello.",
            response_model=SimpleResult,
        )

        assert isinstance(result, SimpleResult)
        assert result.answer == "hello"
        assert client.tracker.input_tokens == 100
        assert client.tracker.output_tokens == 50
        assert client.tracker.calls == 1

    @pytest.mark.asyncio
    async def test_analyze_google_empty_response(self) -> None:
        """Empty response raises RuntimeError."""
        from pydantic import BaseModel, Field

        class SimpleResult(BaseModel):
            answer: str = Field(description="The answer")

        settings = _google_settings()
        client = LLMClient(settings)

        mock_response = MagicMock()
        mock_response.text = ""
        mock_response.usage_metadata = None

        mock_genai_client = MagicMock()
        mock_aio = MagicMock()
        mock_genai_client.aio = mock_aio

        client._google_client = mock_genai_client

        async def mock_generate(*args, **kwargs):
            return mock_response

        mock_aio.models.generate_content = mock_generate

        with pytest.raises(RuntimeError, match="Empty response from Gemini"):
            await client.analyze(
                system_prompt="test",
                user_prompt="test",
                response_model=SimpleResult,
            )


def _fast_gemini_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    """Shrink google-genai's own retry backoff (1 s doubling) to milliseconds,
    and clear the proxy variables its httpx client would otherwise follow."""
    from google.genai import _api_client

    monkeypatch.setattr(_api_client, "_RETRY_INITIAL_DELAY", 0.001)
    monkeypatch.setattr(_api_client, "_RETRY_JITTER", 0.001)
    for var in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy",
                "all_proxy"):
        monkeypatch.delenv(var, raising=False)


def _gemini_http_libs() -> list[ModuleType]:
    """The HTTP libraries google-genai may send through.

    Up to 2.x the SDK sends through ``httpx``; from 3.0.0 its default is
    ``httpx2`` (pydantic's fork, a separate package with its own, unrelated
    exception classes). A test that patches or expects only ``httpx`` reaches
    the real API under 3.0.0 (CI, 6 Nov 2026: ``400 API key not valid`` from
    Google). Patch both; whichever the installed SDK uses is the one that fires.
    """
    import httpx

    libs: list[ModuleType] = [httpx]
    try:
        import httpx2
    except ImportError:
        return libs
    libs.append(httpx2)
    return libs


class TestGeminiCallEnds:
    """A Gemini call to a peer that has gone quiet ends, it doesn't hang (R30).

    The google-genai SDK sends with no timeout unless asked: a connection
    killed by sleep or a network change (no data, no FIN, no RST) then
    blocks the call for good, and every stage but s09 waits on it with no
    deadline of its own. The other cloud clients carry 600 s.
    """

    @pytest.mark.asyncio
    async def test_silent_peer_raises_instead_of_hanging(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        import asyncio

        from pydantic import BaseModel

        from bristlenose.llm import client as client_mod

        class SimpleResult(BaseModel):
            answer: str

        reached: list[bool] = []

        async def silent(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            reached.append(True)
            await reader.read(65536)
            await asyncio.sleep(60)

        # genai's httpx client trusts the environment: a proxy variable would
        # send the request elsewhere and fail fast, passing for the wrong reason.
        _fast_gemini_backoff(monkeypatch)
        server = await asyncio.start_server(silent, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", f"http://127.0.0.1:{port}")
        monkeypatch.setattr(client_mod, "_GEMINI_TIMEOUT_S", 0.5)
        try:
            call = asyncio.ensure_future(
                LLMClient(_google_settings()).analyze("s", "u", SimpleResult)
            )
            done, _ = await asyncio.wait({call}, timeout=10)
            if not done:
                call.cancel()
            assert done, "the Gemini call was still waiting after 10 s"
            timeouts = tuple(lib.TimeoutException for lib in _gemini_http_libs())
            assert isinstance(call.exception(), timeouts), repr(call.exception())
            # Each timed-out attempt is retried, as a lost connection after wake is.
            assert len(reached) == client_mod._CLOUD_MAX_RETRIES + 1
        finally:
            server.close()

    @pytest.mark.asyncio
    async def test_retries_like_the_other_cloud_clients(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A 503 is retried, as Claude's and ChatGPT's SDKs retry it: seven
        attempts in all. Gemini's SDK never retries unless asked (R30)."""
        import asyncio

        from google.genai import errors as genai_errors
        from pydantic import BaseModel

        from bristlenose.llm.client import _CLOUD_MAX_RETRIES

        class SimpleResult(BaseModel):
            answer: str

        hits: list[int] = []
        body = b'{"error": {"code": 503, "message": "busy", "status": "UNAVAILABLE"}}'

        async def busy(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            await reader.read(65536)
            hits.append(1)
            writer.write(
                b"HTTP/1.1 503 Service Unavailable\r\nContent-Type: application/json\r\n"
                b"Content-Length: " + str(len(body)).encode() + b"\r\n"
                b"Connection: close\r\n\r\n" + body
            )
            await writer.drain()
            writer.close()

        _fast_gemini_backoff(monkeypatch)
        server = await asyncio.start_server(busy, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", f"http://127.0.0.1:{port}")
        try:
            with pytest.raises(genai_errors.ServerError):
                await asyncio.wait_for(
                    LLMClient(_google_settings()).analyze("s", "u", SimpleResult), 30
                )
            assert len(hits) == _CLOUD_MAX_RETRIES + 1
        finally:
            server.close()

    @pytest.mark.asyncio
    async def test_request_carries_ten_minutes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The SDK reads the timeout in milliseconds: pin the seconds on the wire.

        The spy sits on the client's ``send``, the last step before a socket, in
        every library the SDK may send through, and ends the call there: no
        network, no key.
        """
        from pydantic import BaseModel

        class SimpleResult(BaseModel):
            answer: str

        libs = _gemini_http_libs()
        seen: list[object] = []

        def spy_for(lib: ModuleType) -> Callable[..., Awaitable[None]]:
            async def spy_send(self: object, request: Any, **kw: object) -> None:
                seen.append(request.extensions.get("timeout"))
                raise lib.ConnectError("stop here", request=request)

            return spy_send

        _fast_gemini_backoff(monkeypatch)
        for lib in libs:
            monkeypatch.setattr(lib.AsyncClient, "send", spy_for(lib))
        with pytest.raises(tuple(lib.ConnectError for lib in libs)):
            await LLMClient(_google_settings()).analyze("s", "u", SimpleResult)
        assert seen and seen[0] == {"connect": 600.0, "read": 600.0, "write": 600.0, "pool": 600.0}


# ---------------------------------------------------------------------------
# Doctor checks
# ---------------------------------------------------------------------------


def _doctor_settings(**overrides: object) -> BristlenoseSettings:
    defaults: dict[str, object] = {
        "llm_provider": "google",
        "google_api_key": "AIzaSyTest123456789",
        "output_dir": Path("/tmp/bristlenose-test-output"),
    }
    defaults.update(overrides)
    return BristlenoseSettings(**defaults)  # type: ignore[arg-type]


class TestDoctorGoogleProvider:
    def test_google_key_present_and_valid(self) -> None:
        from bristlenose.doctor import CheckStatus, check_api_key

        settings = _doctor_settings()
        with patch("bristlenose.doctor._validate_google_key", return_value=(True, "")):
            result = check_api_key(settings)

        assert result.status == CheckStatus.OK
        assert "Gemini" in result.detail

    def test_google_key_missing(self) -> None:
        from bristlenose.doctor import CheckStatus, check_api_key

        settings = _doctor_settings(google_api_key="")
        result = check_api_key(settings)

        assert result.status == CheckStatus.FAIL
        assert result.fix_key == "api_key_missing_google"

    def test_google_key_invalid(self) -> None:
        from bristlenose.doctor import CheckStatus, check_api_key

        settings = _doctor_settings()
        with patch(
            "bristlenose.doctor._validate_google_key",
            return_value=(False, "403 Forbidden"),
        ):
            result = check_api_key(settings)

        assert result.status == CheckStatus.FAIL
        assert result.fix_key == "api_key_invalid_google"

    def test_google_key_network_error(self) -> None:
        """Network error during validation → still OK (key is present)."""
        from bristlenose.doctor import CheckStatus, check_api_key

        settings = _doctor_settings()
        with patch(
            "bristlenose.doctor._validate_google_key",
            return_value=(None, "Connection refused"),
        ):
            result = check_api_key(settings)

        assert result.status == CheckStatus.OK
        assert "could not validate" in result.detail

    def test_google_network_check(self) -> None:
        from bristlenose.doctor import CheckStatus, check_network

        settings = _doctor_settings()
        with patch("urllib.request.urlopen"):
            result = check_network(settings)

        assert result.status == CheckStatus.OK
        assert "generativelanguage.googleapis.com" in result.detail


class TestDoctorFixesGoogle:
    def test_fix_api_key_missing_google(self) -> None:
        from bristlenose.doctor_fixes import get_fix

        fix = get_fix("api_key_missing_google", "pip")
        assert "aistudio.google.com" in fix
        assert "bristlenose configure gemini" in fix
        assert "Claude" in fix or "claude" in fix

    def test_fix_api_key_invalid_google(self) -> None:
        from bristlenose.doctor_fixes import get_fix

        fix = get_fix("api_key_invalid_google", "pip")
        assert "aistudio.google.com" in fix
        assert "bristlenose configure gemini" in fix

    def test_cloud_fallback_includes_gemini(self) -> None:
        """When user has Google key, cloud fallback suggests --llm gemini."""
        from bristlenose.doctor_fixes import get_fix

        with patch(
            "bristlenose.config.load_settings",
            return_value=MagicMock(
                anthropic_api_key="",
                openai_api_key="",
                azure_api_key="",
                azure_endpoint="",
                google_api_key="AIzaSyXXX",
            ),
        ):
            fix = get_fix("ollama_not_running", "pip")
            assert "--llm gemini" in fix


class TestValidateGoogleKeyHttpBranches:
    """Google rejects bad keys with 400 INVALID_ARGUMENT, not 401.

    Regression for the fake-key-validates bug (31 Jul 2026): a garbage key
    passed `configure gemini` because every 400 was whitelisted as valid.
    """

    @staticmethod
    def _http_error(code: int, body: bytes = b"") -> Exception:
        import io
        import urllib.error

        return urllib.error.HTTPError(
            "https://generativelanguage.googleapis.com/v1beta/models",
            code,
            "err",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(body),
        )

    def _validate(self, exc: Exception) -> tuple:
        from bristlenose.doctor import _validate_google_key

        with patch("urllib.request.urlopen", side_effect=exc):
            return _validate_google_key("sk-demo-not-a-real-key")

    def test_400_api_key_invalid_is_rejected(self) -> None:
        body = b'{"error": {"status": "INVALID_ARGUMENT", "details": [{"reason": "API_KEY_INVALID"}]}}'
        is_valid, error = self._validate(self._http_error(400, body))
        assert is_valid is False
        assert "invalid" in error.lower()

    def test_400_unrecognised_body_is_could_not_check(self) -> None:
        is_valid, _ = self._validate(self._http_error(400, b'{"error": "something else"}'))
        assert is_valid is None  # store-anyway warning, never a false "Valid"

    def test_401_still_rejected(self) -> None:
        is_valid, error = self._validate(self._http_error(401))
        assert is_valid is False
        assert "401" in error


class TestGeminiThinkingIsBilledOutput:
    @pytest.mark.asyncio
    async def test_thoughts_count_as_output(self) -> None:
        """Gemini bills thinking as output and reports it apart from
        `candidates_token_count`; until 17 Nov 2026 it was left out of every
        Gemini output count and every cost built on it."""
        from types import SimpleNamespace

        from pydantic import BaseModel

        class R(BaseModel):
            answer: str

        meta = SimpleNamespace(prompt_token_count=1000, candidates_token_count=100,
                               thoughts_token_count=400)
        response = SimpleNamespace(text='{"answer": "x"}', usage_metadata=meta,
                                   candidates=[], model_version="gemini-2.5-flash",
                                   prompt_feedback=None)

        async def _generate(*a, **k):
            return response

        client = LLMClient(_google_settings())
        client._google_client = SimpleNamespace(
            aio=SimpleNamespace(models=SimpleNamespace(generate_content=_generate))
        )
        await client.analyze(system_prompt="s", user_prompt="u", response_model=R)
        assert (client.tracker.input_tokens, client.tracker.output_tokens) == (1000, 500)
