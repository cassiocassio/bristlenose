"""A long, dense interview whose quote-extraction call outlasts the provider's wall.

R33: one 94-minute interview ran for about 70 minutes and then failed; split in
two it worked (FOSSDA s3, 73,747 chars: a whole-session call needs ~671 s against
a 600 s read timeout; the halves took 522 s and 293 s and gave 91 quotes). The SDK
re-sent the same timed-out job six more times (7 x 600 s), and smart-split was
reachable only from truncation, never from a timeout.

These tests run the REAL ``LLMClient`` and the REAL Anthropic / OpenAI SDKs, so
the SDK's own retry policy is what is under test. Only the network is fake: a
mock transport that behaves like a non-streaming endpoint — it answers after a
time proportional to the chunk it was sent, and when that time exceeds the
request's read timeout it raises ``ReadTimeout`` at the timeout, exactly as an
idle socket would. A virtual clock makes 70 simulated minutes cost milliseconds.
No network, no keys, no spend.
"""

from __future__ import annotations

import asyncio
import functools
import heapq
import importlib
import json
import re
from datetime import datetime, timezone

import httpx2
import pytest

from bristlenose.config import BristlenoseSettings
from bristlenose.events import CauseCategoryEnum
from bristlenose.llm.client import LLMClient
from bristlenose.models import (
    PiiCleanTranscript,
    SessionTopicMap,
    SpeakerRole,
    TranscriptSegment,
)
from bristlenose.stages import s09_quote_extraction as s09
from bristlenose.stages.s09_quote_extraction import extract_quotes

# FOSSDA s3: 94 min, 376 fifteen-second turns, ~671 s for the whole session at
# the measured 9.10 s per 1k chars. Generation time scales with what is sent.
_SEGMENT_SECONDS = 15.0
_SECONDS_PER_SEGMENT = 671.0 / 376
_QUOTE_EVERY = 4  # ~60 quotes an hour, FOSSDA s3's density after the split
_MARKER = re.compile(rb"seg-(\d{4})")


class _VirtualClockLoop(asyncio.SelectorEventLoop):
    """An event loop whose clock jumps to the next timer whenever nothing can run.

    Every timeout in the stack under test (``asyncio.wait_for``, the SDK's
    ``anyio.sleep`` backoff, the fake endpoint's latency) is a loop timer, so
    simulated minutes pass instantly and ``time()`` reports them exactly. The
    clock holds still while thread work is in flight (the SDKs read the
    platform in a thread), or a pending deadline would fire on a real wait.
    """

    def __init__(self) -> None:
        super().__init__()
        self._now = 0.0
        self._in_threads = 0

    def time(self) -> float:
        return self._now

    def run_in_executor(self, executor, func, *args):  # type: ignore[override]
        future = super().run_in_executor(executor, func, *args)
        self._in_threads += 1

        def _done(_: object) -> None:
            self._in_threads -= 1

        future.add_done_callback(_done)
        return future

    def _run_once(self) -> None:
        if not self._ready and not self._in_threads:
            while self._scheduled and self._scheduled[0]._cancelled:
                handle = heapq.heappop(self._scheduled)
                handle._scheduled = False
                self._timer_cancelled_count -= 1
            if self._scheduled:
                self._now = max(self._now, self._scheduled[0]._when)
        super()._run_once()


def _transcript(minutes: float, *, timed: bool = True) -> PiiCleanTranscript:
    n = int(minutes * 60 / _SEGMENT_SECONDS)
    filler = "and I kept going back to it because the thing never quite did what I expected " * 2
    segments = [
        TranscriptSegment(
            start_time=i * _SEGMENT_SECONDS if timed else 0.0,
            end_time=(i + 1) * _SEGMENT_SECONDS if timed else 0.0,
            text=f"seg-{i:04d} {filler}",
            speaker_role=SpeakerRole.PARTICIPANT,
            speaker_code="p1",
            source="whisper",
            segment_index=i,
        )
        for i in range(n)
    ]
    return PiiCleanTranscript(
        participant_id="p1", session_id="s1", source_file="s1.mp4",
        session_date=datetime(2026, 1, 10, tzinfo=timezone.utc),
        duration_seconds=n * _SEGMENT_SECONDS, segments=segments,
    )


def _quotes_for(markers: list[int], timed: bool) -> list[dict]:
    quotes = []
    for i in markers:
        if i % _QUOTE_EVERY:
            continue
        t = int(i * _SEGMENT_SECONDS) if timed else 0
        tc = f"{t // 3600:02d}:{t % 3600 // 60:02d}:{t % 60:02d}"
        quotes.append({
            "start_timecode": tc,
            "end_timecode": tc,
            "text": f"I think the seg-{i:04d} part of the flow worked for me",
            "verbatim_excerpt": f"seg-{i:04d} verbatim words from the participant",
            "topic_label": "Onboarding",
            "quote_type": "screen_specific",
        })
    return quotes


def _anthropic_body(quotes: list[dict]) -> dict:
    return {
        "id": "msg_fake", "type": "message", "role": "assistant",
        "model": "claude-sonnet-4-6", "stop_reason": "tool_use", "stop_sequence": None,
        "content": [{
            "type": "tool_use", "id": "toolu_fake", "name": "structured_output",
            "input": {"quotes": quotes},
        }],
        "usage": {"input_tokens": 1, "output_tokens": 1},
    }


def _openai_body(quotes: list[dict]) -> dict:
    return {
        "id": "chatcmpl-fake", "object": "chat.completion", "created": 0, "model": "fake",
        "choices": [{
            "index": 0, "finish_reason": "stop",
            "message": {"role": "assistant", "content": json.dumps({"quotes": quotes})},
        }],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
    }


class _Endpoint:
    """A non-streaming LLM endpoint: silent until the whole answer is ready."""

    def __init__(self, provider: str, *, timed: bool = True, black_hole: bool = False):
        self.provider = provider
        self.timed = timed
        self.black_hole = black_hole
        self.jobs: list[tuple[int, ...]] = []  # the segments each request carried

    async def __call__(self, request: httpx2.Request) -> httpx2.Response:
        markers = sorted({int(m) for m in _MARKER.findall(request.content)})
        self.jobs.append(tuple(markers))
        read_timeout = request.extensions["timeout"]["read"]
        needed = len(markers) * _SECONDS_PER_SEGMENT
        # A black hole swallows the jobs, not the local client's /api/version probe
        # (no transcript in it), so the probe is answered and the job is what hangs.
        if (self.black_hole and markers) or (
            read_timeout is not None and needed > read_timeout
        ):
            # With no read timeout (a local model), "never" is four hours: past the
            # client's one-hour backstop, and finite, so a run without one ends.
            await asyncio.sleep(read_timeout if read_timeout is not None else 4 * 3600)
            raise httpx2.ReadTimeout("no bytes before the read timeout", request=request)
        await asyncio.sleep(needed)
        quotes = _quotes_for(markers, self.timed)
        body = _anthropic_body(quotes) if self.provider == "anthropic" else _openai_body(quotes)
        return httpx2.Response(200, json=body)


def _settings(provider: str) -> BristlenoseSettings:
    if provider == "anthropic":
        return BristlenoseSettings(
            llm_provider="anthropic", anthropic_api_key="sk-ant-test-not-a-key",
            llm_model="claude-sonnet-4-6",
        )
    if provider == "openai":
        return BristlenoseSettings(
            llm_provider="openai", openai_api_key="sk-test-not-a-key", llm_model="gpt-5",
        )
    return BristlenoseSettings(
        llm_provider="local", local_model="llama3.2", local_url="http://localhost:11434/v1",
    )


def _run(
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
    transcript: PiiCleanTranscript,
    endpoint: _Endpoint,
):
    """Run s09 over one session through the production client; return (quotes, outcome, secs)."""
    # The production constructors run unchanged — retry budget and all — with
    # only the HTTP transport swapped for the fake endpoint.
    http_client = httpx2.AsyncClient(transport=httpx2.MockTransport(endpoint))
    # Patch the SDK module the client will import NOW, not the one this file
    # imported at collection: other tests swap SDK modules in sys.modules, and a
    # patch on a stale module object sends the request to the real API.
    sdk = importlib.import_module("anthropic" if provider == "anthropic" else "openai")
    name = "AsyncAnthropic" if provider == "anthropic" else "AsyncOpenAI"
    real = getattr(sdk, name)
    monkeypatch.setattr(sdk, name, functools.partial(real, http_client=http_client))
    llm = LLMClient(_settings(provider))
    endpoint.client = llm  # type: ignore[attr-defined]  # for the cancelled-calls count
    topic_map = SessionTopicMap(participant_id="p1", session_id="s1", boundaries=[])

    loop = _VirtualClockLoop()
    try:
        quotes, outcome = loop.run_until_complete(
            extract_quotes([transcript], [topic_map], llm, concurrency=1)
        )
        secs = loop.time()
        loop.run_until_complete(http_client.aclose())
        # Every request must have gone to the fake endpoint, never the network.
        assert endpoint.jobs, "no request reached the fake endpoint"
        return quotes, outcome, secs
    finally:
        loop.close()


def _covered(quotes) -> set[int]:
    return {int(m) for q in quotes for m in re.findall(r"seg-(\d{4})", q.verbatim_excerpt)}


def _expected(transcript: PiiCleanTranscript) -> set[int]:
    return {i for i in range(len(transcript.segments)) if i % _QUOTE_EVERY == 0}


@pytest.mark.parametrize("provider", ["anthropic", "openai", "local"])
def test_a_long_dense_session_is_split_not_failed(monkeypatch, provider) -> None:
    """94 min, dense: the whole-session call outlasts the read timeout.

    Before: the SDK re-sent the same job until its retries ran out (70 min on
    Claude / ChatGPT, 30 min on a local model), then the session failed with no
    quotes. After: the job is cut short once, the session splits, and every
    part of the interview is quoted.
    """
    transcript = _transcript(94)
    endpoint = _Endpoint(provider)

    quotes, outcome, secs = _run(monkeypatch, provider, transcript, endpoint)

    assert outcome.failed == []
    assert outcome.succeeded == 1
    # Start, middle and end all quoted: no silent loss of the second half.
    assert _covered(quotes) == _expected(transcript)
    assert len(quotes) == len(_expected(transcript))
    # The same job is never sent twice — a timeout is the size of the job, not
    # a transient, so re-sending it whole only repeats the wait.
    assert len(endpoint.jobs) == len(set(endpoint.jobs)), endpoint.jobs
    # One cut-short attempt plus two halves: well inside the old 70 minutes.
    assert secs < 30 * 60, secs
    if provider == "local":
        # No deadline for a local model (owner, 30 Nov 2026): the one call runs
        # to the end, unsplit. The empty job is the client's /api/version probe.
        assert [job for job in endpoint.jobs if job] == [tuple(range(len(transcript.segments)))]


def test_a_two_hour_dense_session_is_split_not_failed(monkeypatch) -> None:
    transcript = _transcript(120)
    endpoint = _Endpoint("anthropic")

    quotes, outcome, secs = _run(monkeypatch, "anthropic", transcript, endpoint)

    assert outcome.succeeded == 1
    assert _covered(quotes) == _expected(transcript)
    assert secs < 30 * 60, secs


@pytest.mark.parametrize("minutes", [180, 240])
def test_a_very_long_session_splits_again_where_halves_still_overrun(
    monkeypatch, minutes
) -> None:
    """3 hours: halves still outlast the wall, quarters fit. 4 hours: eighths."""
    transcript = _transcript(minutes)
    endpoint = _Endpoint("anthropic")

    quotes, outcome, secs = _run(monkeypatch, "anthropic", transcript, endpoint)

    assert outcome.succeeded == 1
    assert _covered(quotes) == _expected(transcript)
    assert len(endpoint.jobs) == len(set(endpoint.jobs))


def test_a_normal_hour_is_one_call_and_never_split(monkeypatch) -> None:
    """The fix must not touch the common case: a 60-minute session fits the wall."""
    transcript = _transcript(60)
    endpoint = _Endpoint("anthropic")

    quotes, outcome, secs = _run(monkeypatch, "anthropic", transcript, endpoint)

    assert outcome.succeeded == 1
    assert len(endpoint.jobs) == 1
    assert _covered(quotes) == _expected(transcript)


def test_a_long_untimed_transcript_splits_by_turns(monkeypatch) -> None:
    """A long transcript with no timecodes (a plain Word document) still splits.

    Halving by turn count needs no clock, so a missing timecode is no reason
    to refuse the split and fail the session.
    """
    transcript = _transcript(94, timed=False)
    endpoint = _Endpoint("anthropic", timed=False)

    quotes, outcome, secs = _run(monkeypatch, "anthropic", transcript, endpoint)

    assert outcome.failed == []
    assert outcome.succeeded == 1
    assert _covered(quotes) == _expected(transcript)


def test_a_provider_that_never_answers_fails_the_session_in_bounded_time(
    monkeypatch,
) -> None:
    """Splitting must not turn a hung provider into hours of waiting.

    Before: 7 x 600 s per session. After: one deadline per level down the
    first chunk at each depth — chunks run in order and the first failure ends
    the session — categorised as a network failure, as an SDK timeout was.
    """
    transcript = _transcript(94)
    endpoint = _Endpoint("anthropic", black_hole=True)

    quotes, outcome, secs = _run(monkeypatch, "anthropic", transcript, endpoint)

    assert quotes == []
    assert outcome.succeeded == 0
    assert len(outcome.failed) == 1
    assert outcome.failed[0].cause.category == CauseCategoryEnum.NETWORK
    levels = s09._SPLIT_MAX_DEPTH + 1
    assert len(endpoint.jobs) == levels
    assert secs <= levels * s09._PASS_DEADLINE_S + 60, secs


def test_an_overrun_that_cannot_be_split_is_still_a_timeout(monkeypatch) -> None:
    """One enormous turn can't be halved; the failure must still say it overran."""
    transcript = _transcript(94)
    transcript = transcript.model_copy(update={"segments": transcript.segments[:1]})
    endpoint = _Endpoint("anthropic", black_hole=True)

    quotes, outcome, secs = _run(monkeypatch, "anthropic", transcript, endpoint)

    assert outcome.succeeded == 0
    assert outcome.failed[0].cause.category == CauseCategoryEnum.NETWORK
    assert len(endpoint.jobs) == 1


def test_a_local_model_that_never_answers_stops_at_the_backstop_as_slow_not_network(
    monkeypatch, tmp_path,
) -> None:
    """Owner, 30 Nov 2026: lift the 570 s limit for local, keep a 1-hour backstop, and 1B.

    Before: the pass deadline cut a slow local model at 570 s, and the SDK's 600 s
    read timeout re-sent a whole job twice; either way the researcher read "Couldn't
    reach Local (Ollama). Check your network connection." Now the request carries no
    read timeout, the call is given an hour, then fails once (production retries,
    never re-sent, never split) as a slow model, and the CLI says so.
    """
    from bristlenose import cli
    from bristlenose.llm import client as llm_client_module

    transcript = _transcript(94)
    endpoint = _Endpoint("local", black_hole=True)

    quotes, outcome, secs = _run(monkeypatch, "local", transcript, endpoint)

    assert quotes == []
    assert outcome.succeeded == 0
    assert len(outcome.failed) == 1
    cause = outcome.failed[0].cause
    assert cause.category == CauseCategoryEnum.UNKNOWN
    assert "LocalCallTimeoutError" in cause.message
    assert [job for job in endpoint.jobs if job] == [tuple(range(len(transcript.segments)))]
    backstop = llm_client_module._LOCAL_CALL_BACKSTOP_S
    assert backstop <= secs <= backstop + 60, secs

    lines: list[str] = []
    monkeypatch.setattr(cli.console, "print", lambda *a, **k: lines.append(" ".join(map(str, a))))
    monkeypatch.setattr(cli, "_say", lambda kind, text: lines.append(text))
    cli._print_pipeline_failure(cause, tmp_path / "interviews", _settings("local"))
    banner = "\n".join(lines)
    assert "Ollama took over an hour on one request." in banner
    assert "The model was llama3.2." in banner
    assert "bristlenose use <provider>" in banner
    assert "Couldn't reach" not in banner
    assert "network" not in banner


def test_a_cloud_timeout_is_still_a_network_failure_with_the_local_class_unused(tmp_path) -> None:
    """1B moves only the local backstop: the same class on a cloud provider stays NETWORK."""
    from bristlenose.llm.client import LocalCallTimeoutError
    from bristlenose.run_lifecycle import _build_cause

    exc = LocalCallTimeoutError("local model call timeout: ran past 3600 s")
    assert _build_cause(exc, stage="quote_extraction", provider="anthropic").category == (
        CauseCategoryEnum.NETWORK
    )
    assert _build_cause(exc, stage="topic_segmentation", provider="local").category == (
        CauseCategoryEnum.UNKNOWN
    )
    # A plain timeout on local is not the backstop and keeps NETWORK.
    plain = TimeoutError("connection timeout")
    assert _build_cause(plain, stage="quote_extraction", provider="local").category == (
        CauseCategoryEnum.NETWORK
    )


# ---------------------------------------------------------------------------
# A lost interview stays visible and is retried (5 Dec 2026, ChatGPT at scale)
# ---------------------------------------------------------------------------


def _misdiarised(n: int = 25, participant_turns: int = 8) -> PiiCleanTranscript:
    """FOSSDA s9 as speech recognition filed it: 25 long turns, the participant's
    speech mostly under ``[m1]``, so every ``[p1]`` turn sits in the first half.

    Halving it leaves a second half with no participant speech. Until 8 Dec 2026
    ``_split_transcript`` refused that ("empty chunk"), so a pass that overran
    the deadline lost the whole interview; now it keeps the participant's half.
    """
    words = "so the licence question came up again and we had to think it through " * 10
    segments = [
        TranscriptSegment(
            start_time=i * 55.0, end_time=(i + 1) * 55.0,
            text=f"seg-{i:04d} {words}",
            speaker_role=(
                SpeakerRole.PARTICIPANT if i < participant_turns else SpeakerRole.RESEARCHER
            ),
            speaker_code="p1" if i < participant_turns else "m1",
            source="whisper", segment_index=i,
        )
        for i in range(n)
    ]
    return PiiCleanTranscript(
        participant_id="p1", session_id="s1", source_file="s1.mp4",
        session_date=datetime(2026, 1, 10, tzinfo=timezone.utc),
        duration_seconds=n * 55.0, segments=segments,
    )


class _OverrunsWhole(_Endpoint):
    """Never answers a job that carries the whole session; answers any part at once."""

    def __init__(self, provider: str, whole: int):
        super().__init__(provider)
        self.whole = whole

    async def __call__(self, request: httpx2.Request) -> httpx2.Response:
        markers = sorted({int(m) for m in _MARKER.findall(request.content)})
        if len(markers) < self.whole:
            return await super().__call__(request)
        self.jobs.append(tuple(markers))
        await asyncio.sleep(request.extensions["timeout"]["read"])
        raise httpx2.ReadTimeout("no bytes before the read timeout", request=request)


def test_a_misdiarised_overrun_keeps_the_participants_half(monkeypatch) -> None:
    """Set A, FOSSDA s9: the pass overran at depth 0, and the half with no
    participant speech used to block the split, so the interview was lost.

    The moderator-only half can never yield a quote, so it is dropped and the
    participant's half is extracted: the session succeeds, every participant
    turn the fake quotes is quoted, and the deadline is paid once. Through the
    real ChatGPT client and SDK; only the network is fake.
    """
    transcript = _misdiarised()
    chunks, _reason = s09._split_transcript(transcript, None, s09._SPLIT_OVERLAP_FRACTION)
    assert len(chunks) == 1
    assert len(chunks[0].segments) < len(transcript.segments)
    endpoint = _OverrunsWhole("openai", whole=len(transcript.segments))

    quotes, outcome, secs = _run(monkeypatch, "openai", transcript, endpoint)

    assert outcome.failed == []
    assert outcome.succeeded == 1
    participant = {
        i for i, seg in enumerate(transcript.segments)
        if seg.speaker_code == "p1" and i % _QUOTE_EVERY == 0
    }
    assert participant and participant <= _covered(quotes)
    jobs = [job for job in endpoint.jobs if job]
    assert jobs[0] == tuple(range(len(transcript.segments)))
    assert jobs[1:] == [tuple(range(len(chunks[0].segments)))]
    assert endpoint.client.tracker.cancelled_calls == 1
    assert endpoint.client.tracker.calls == 1
    assert secs < s09._PASS_DEADLINE_S + 120, secs


def test_a_misdiarised_session_that_never_answers_fails_by_name_and_is_retried(
    monkeypatch, tmp_path,
) -> None:
    """The same shape against a provider that never answers.

    The session must come out FAILED under its own id, recorded FAILED in the
    manifest (so the next run does it again and only it), and named in the line
    the run ends on. Through the real ChatGPT client and SDK; only the network
    is fake.
    """
    from bristlenose.manifest import (
        STAGE_QUOTE_EXTRACTION,
        StageStatus,
        create_manifest,
        get_completed_session_ids,
        mark_stage_complete,
        mark_stage_running,
    )
    from bristlenose.pipeline import _record_session_outcomes, _summary_warning

    transcript = _misdiarised()
    endpoint = _Endpoint("openai", black_hole=True)

    quotes, outcome, secs = _run(monkeypatch, "openai", transcript, endpoint)

    assert quotes == []
    assert outcome.succeeded == 0
    assert [f.session_id for f in outcome.failed] == ["s1"]
    cause = outcome.failed[0].cause
    assert cause.category == CauseCategoryEnum.NETWORK
    assert "PassDeadlineError" in cause.message
    # One deadline per level down the left-hand branch, never more.
    assert len([job for job in endpoint.jobs if job]) == s09._SPLIT_MAX_DEPTH + 1
    # Each one was cancelled with no tokens reported, so the run's token totals
    # leave them out; the tracker counts them so a cost can say so.
    assert endpoint.client.tracker.cancelled_calls == s09._SPLIT_MAX_DEPTH + 1
    assert endpoint.client.tracker.calls == 0
    assert secs <= (s09._SPLIT_MAX_DEPTH + 1) * (s09._PASS_DEADLINE_S + 60), secs

    # The manifest: FAILED, not absent and not complete, so a re-run retries it.
    manifest = create_manifest("t", "0")
    mark_stage_running(manifest, STAGE_QUOTE_EXTRACTION)
    _record_session_outcomes(manifest, STAGE_QUOTE_EXTRACTION, ["s1", "s2"], outcome)
    mark_stage_complete(manifest, STAGE_QUOTE_EXTRACTION)
    record = manifest.stages[STAGE_QUOTE_EXTRACTION]
    assert record.sessions is not None
    assert record.sessions["s1"].status == StageStatus.FAILED
    assert record.status == StageStatus.PARTIAL
    assert get_completed_session_ids(manifest, STAGE_QUOTE_EXTRACTION) == {"s2"}

    # The line the run ends on names it.
    assert _summary_warning(outcome, {}, [], "openai") == "no quotes from s1"


def _thin_long_session(n: int = 25) -> PiiCleanTranscript:
    """A ~3,500-word interview, all of it the participant's: s9's length."""
    words = "so the licence question came up again and we had to think it through " * 10
    segments = [
        TranscriptSegment(
            start_time=i * 55.0, end_time=(i + 1) * 55.0,
            text=f"seg-{i:04d} {words}", speaker_role=SpeakerRole.PARTICIPANT,
            speaker_code="p1", source="whisper", segment_index=i,
        )
        for i in range(n)
    ]
    return PiiCleanTranscript(
        participant_id="p1", session_id="s1", source_file="s1.mp4",
        session_date=datetime(2026, 1, 10, tzinfo=timezone.utc),
        duration_seconds=n * 55.0, segments=segments,
    )


class _OneQuoteEndpoint(_Endpoint):
    """Answers at once with a single quote, however long the session."""

    async def __call__(self, request: httpx2.Request) -> httpx2.Response:
        markers = sorted({int(m) for m in _MARKER.findall(request.content)})
        self.jobs.append(tuple(markers))
        quotes = _quotes_for(markers[:1], self.timed)
        return httpx2.Response(200, json=_openai_body(quotes))


def test_a_long_session_that_comes_back_nearly_empty_is_named(monkeypatch) -> None:
    """``__dec5-default-2`` pass 4: s9 came back with 1 quote where other passes
    found 22-29, with no deadline line, no failure and no warning.

    The stage still calls it a success (owner, 5 Dec 2026: a warning, not a
    failure); the run's last line names it against its study.
    """
    from bristlenose.pipeline import _summary_warning, _thin_sessions

    thin = _thin_long_session()
    quotes, outcome, _secs = _run(monkeypatch, "openai", thin, _OneQuoteEndpoint("openai"))
    assert len(quotes) == 1
    assert outcome.succeeded == 1 and outcome.failed == []

    study = [thin]
    for sid in ("s2", "s3"):
        healthy = _thin_long_session().model_copy(update={"session_id": sid})
        more, _o, _s = _run(monkeypatch, "openai", healthy, _Endpoint("openai"))
        assert len(more) == 7
        quotes += [q.model_copy(update={"session_id": sid}) for q in more]
        study.append(healthy)

    named = _thin_sessions(quotes, study)
    assert named == ["s1"]
    assert _summary_warning(outcome, {}, [], "openai", thin=named) == "few quotes from s1"


def _session(sid: str, text: str, turns: int = 20) -> PiiCleanTranscript:
    return PiiCleanTranscript(
        participant_id="p1", session_id=sid, source_file=f"{sid}.mp4",
        session_date=datetime(2026, 1, 10, tzinfo=timezone.utc), duration_seconds=0.0,
        segments=[
            TranscriptSegment(
                start_time=i * 30.0, end_time=(i + 1) * 30.0, text=text,
                speaker_role=SpeakerRole.PARTICIPANT, speaker_code="p1", segment_index=i,
            )
            for i in range(turns)
        ],
    )


def _n_quotes(sid: str, n: int) -> list:
    from bristlenose.models import ExtractedQuote, QuoteType

    return [
        ExtractedQuote(
            session_id=sid, participant_id="p1", start_timecode=0.0, end_timecode=5.0,
            text=f"quote {i}", verbatim_excerpt=f"quote {i}", topic_label="general",
            quote_type=QuoteType.GENERAL_CONTEXT,
        )
        for i in range(n)
    ]


_ENGLISH_TURN = "we kept the licence question open until the very last week of it " * 3
#: 75 characters, no spaces: one "word" to ``split()``, ~30 to ``reading_length``.
_JAPANESE_TURN = "地元の人が行ってる店を、ちゃんと上に出してほしいです。" * 3


def test_a_thin_session_is_judged_against_its_own_study() -> None:
    from bristlenose.pipeline import _thin_sessions

    study = [_session(s, _ENGLISH_TURN) for s in ("s1", "s2", "s3", "s4")]
    quotes = _n_quotes("s1", 12) + _n_quotes("s2", 10) + _n_quotes("s3", 1) + _n_quotes("s4", 2)
    # Median 6 a session, a quarter of it 1.5: s3 (1) is under it, s4 (2) is not.
    assert _thin_sessions(quotes, study) == ["s3"]
    # Two sessions are not a study to compare against.
    assert _thin_sessions(_n_quotes("s1", 12), study[:2]) == []
    # A failed session is not also "few quotes", and leaves the comparison: the
    # median of s1, s2, s4 is 10, so s4 (2) is now under a quarter of it.
    assert _thin_sessions(quotes, study, failed=["s3"]) == ["s4"]


def test_a_session_with_no_quotes_that_succeeded_is_thin() -> None:
    """Zero quotes and no failure: the quietest loss of all."""
    from bristlenose.pipeline import _thin_sessions

    study = [_session(s, _ENGLISH_TURN) for s in ("s1", "s2", "s3")]
    assert _thin_sessions(_n_quotes("s1", 9) + _n_quotes("s3", 8), study) == ["s2"]


def test_an_unspaced_japanese_session_is_measured_by_characters() -> None:
    """Counted by spaces, an unspaced Japanese turn is one word however long it is,
    so a session of long answers measures as short as one of short answers, and
    comes back with as many quotes "for its length"."""
    from bristlenose.pipeline import _thin_sessions

    study = [_session("s1", _JAPANESE_TURN * 10), _session("s2", _JAPANESE_TURN),
             _session("s3", _JAPANESE_TURN)]
    quotes = _n_quotes("s1", 3) + _n_quotes("s2", 3) + _n_quotes("s3", 3)
    # Ten times the speech for the same three quotes.
    assert _thin_sessions(quotes, study) == ["s1"]


def test_the_run_summary_says_how_to_retry_a_lost_session(monkeypatch, tmp_path) -> None:
    """``Run bristlenose run interviews/ again to retry s9.`` after Done with warnings,
    for ``run`` only (owner, 5 Dec 2026)."""
    from types import SimpleNamespace

    from bristlenose import cli
    from bristlenose.events import Cause, PipelineSummary, StageFailure, StageOutcome

    failed = StageFailure(session_id="s9", cause=Cause(
        category=CauseCategoryEnum.NETWORK, message="quote_extraction failed",
        stage="quote_extraction", session_id="s9",
    ))
    result = SimpleNamespace(
        summary=PipelineSummary(quotes=StageOutcome(attempted=10, succeeded=9, failed=[failed])),
        pipeline_warning="no quotes from s9", total_quotes=294, elapsed_seconds=0.0,
    )
    lines: list[str] = []
    monkeypatch.setattr(cli.console, "print", lambda *a, **k: lines.append(" ".join(map(str, a))))
    monkeypatch.setattr(cli, "_say", lambda kind, text, **k: lines.append(text))

    cli._print_pipeline_summary(result, retry_folder=tmp_path / "interviews")
    assert "Done with warnings — no quotes from s9" in lines
    assert lines[-1] == "  Run [bold]bristlenose run interviews/[/bold] again to retry s9."

    lines.clear()
    cli._print_pipeline_summary(result)  # analyze: re-running it redoes every session
    assert not any("again to retry" in line for line in lines)
