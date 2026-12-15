"""Stage 9: LLM-based verbatim quote extraction with editorial cleanup."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable
from typing import Literal

from pydantic import ValidationError

from bristlenose.events import StageFailure, StageOutcome
from bristlenose.llm import telemetry
from bristlenose.llm.boundary import wrap_untrusted
from bristlenose.llm.client import (
    LLMClient,
    TruncatedResponseError,
    UnreadableReplyError,
    failure_summary,
)
from bristlenose.llm.output_language import quote_context_steer
from bristlenose.llm.prompts import get_prompt_template
from bristlenose.llm.structured import QuoteExtractionResult, dropped_items
from bristlenose.models import (
    EmotionalTone,
    ExtractedQuote,
    JourneyStage,
    PiiCleanTranscript,
    QuoteIntent,
    QuoteType,
    Sentiment,
    SessionTopicMap,
    SpeakerRole,
    TopicBoundary,
    TranscriptSegment,
    TransitionType,
)
from bristlenose.run_lifecycle import _build_cause
from bristlenose.stages.s06_merge_transcript import reading_length
from bristlenose.stages.timecode_guard import repair_timecode, timecode_ceiling
from bristlenose.utils.text import apply_smart_quotes
from bristlenose.utils.timecodes import format_timecode_prompt, parse_model_timecode

logger = logging.getLogger(__name__)


_FAIL_THRESHOLD = 3  # Stop stage after this many consecutive LLM failures

# What the CLI says when a reply fails validation with nothing salvageable.
_MALFORMED_REPLY = "the model's reply didn't fit the expected format"

# Smart-split (low-output-cap recovery). When a quote-extraction response is
# truncated at the model's output cap (gpt-4o → 16384, Local → ~2–4K), split
# the session and re-extract per chunk, then merge. See
# docs/private/handoffs/chunked-quote-extraction.md.
# Depth 3 ⇒ at most 8 leaf chunks. Rationale (8 Jun 2026 measurement: a dense
# 361-segment gpt-4o session truncated): depth-1 halves (~180 seg) can still
# truncate on the densest sessions; depth-2 quarters (~90 seg) almost always
# fit; depth-3 eighths are insurance. Worst-case sequential LLM calls if EVERY
# chunk at every level truncates is 1+2+4+8 = 15 (depth-first, all-or-nothing),
# each timeout-bounded — but index-based halving (see _split_transcript) halves
# the output each level, so a chunk that fits at depth N never truncates at
# N+1; the 15-call worst case is therefore nearly unreachable in practice.
_SPLIT_MAX_DEPTH = 3

# Smart-split on a call that runs too long (R33). A non-streaming call answers
# only when the whole response is written, so its time grows with the session:
# a dense 94-minute interview (FOSSDA s3) needs ~671 s against the providers'
# 600 s read timeout, and the SDKs then re-send the SAME job until their retries
# run out — 7 × 600 s = 70 minutes on Claude, ChatGPT and Azure (3 × 600 s on a
# local model), then the session fails with no quotes. Split in two it took
# 522 s + 293 s. So a pass that runs past this deadline is cut short and the
# session split, exactly as on truncation. The deadline sits BELOW the SDKs'
# 600 s so the SDK never sees a timeout and never re-sends the job whole; the
# 30 s gap keeps the two clocks from racing. A normal hour takes 230–300 s.
# A provider that never answers costs one deadline per level down the left-hand
# spine (chunks run in order and one failure ends the session): 4 × 570 s ≈ 38
# minutes, not 70.
_PASS_DEADLINE_S = 570.0
# Not for a local model (owner, 30 Nov 2026): it has no SDK timeout to stay
# under, and splitting a slow session only queues more calls behind Ollama's
# one slot. The client's own backstop bounds each local call
# (llm.client._LOCAL_CALL_BACKSTOP_S).
_NO_PASS_DEADLINE_PROVIDERS = frozenset({"local"})
_SPLIT_OVERLAP_FRACTION = 0.1  # 10% boundary overlap absorbs cross-seam quotes
_BOUNDARY_MIDDLE_FRACTION = 0.2  # eligible topic boundaries sit in middle 60%


def _resolve_segment_index(
    start_timecode: float,
    segments: list[TranscriptSegment],
) -> int:
    """Find the segment ordinal that best matches a quote's start timecode.

    For timecoded transcripts, returns the ``segment_index`` of the last
    segment whose ``start_time`` is at or before the quote start, provided
    the quote falls within the segment's time range (with a small tolerance).

    For non-timecoded transcripts (all ``start_time == 0.0``), returns -1
    because timecode matching is meaningless — sequence detection for these
    sources uses ordinal proximity via the ORM transcript segments.

    See ``docs/design-quote-sequences.md`` for rationale.
    """
    if not segments:
        return -1

    # Non-timecoded transcripts: all segments start at 0.0
    if all(s.start_time == 0.0 for s in segments):
        return -1

    # Binary-ish scan: find last segment whose start_time <= start_timecode
    best_idx = -1
    for i, seg in enumerate(segments):
        if seg.start_time <= start_timecode:
            best_idx = i
        else:
            break

    if best_idx < 0:
        return -1

    # Verify the quote falls within or very close to the segment
    seg = segments[best_idx]
    if start_timecode <= seg.end_time + 5.0:
        return seg.segment_index

    return -1


_PARTICIPANT_CODE = re.compile(r"p\d+$")


def _credited_participant(
    transcript: PiiCleanTranscript, start: float, end: float,
) -> str:
    """Whose quote this is, in a session with more than one participant (N166).

    Every quote used to be credited to the session's first participant code, so in a pair or a
    carer with their own code the second showed no quotes and Signals counted one voice. The
    rule, as the owner set it (1 Nov 2026): the participant turn the quote overlaps; when it
    overlaps two, the later one, since in an exchange the first turn is usually the question
    and the second the answer (a quote that starts in a moderator's question therefore goes to
    whoever answers it). A turn that merely ends as the quote begins, or begins as it ends, is
    not overlapped. A session with one participant, a transcript with no timecodes, or a quote
    over no participant turn keeps the session's primary code, as before.

    ``transcript`` may be a chunk of the session (``_split_transcript``): a subset of its
    turns under the session's primary code. So one participant code here is not one
    participant in the session, and the overlap is read whenever any code is present: a
    chunk holding only the second participant's turns still credits them. With one code
    the answer is that code or the primary, which for a whole session is the same thing.
    """
    codes = {seg.speaker_code for seg in transcript.segments
             if _PARTICIPANT_CODE.match(seg.speaker_code)}
    if not codes:
        return transcript.participant_id
    if all(seg.start_time == 0.0 for seg in transcript.segments):
        return transcript.participant_id  # no timecodes to say who spoke when
    hi = max(end, start)
    credited = ""
    for seg in transcript.segments:
        if seg.speaker_code not in codes:
            continue
        overlaps = (
            seg.start_time <= start < seg.end_time if hi == start
            else seg.end_time > start and seg.start_time < hi
        )
        if overlaps:
            credited = seg.speaker_code  # the last one overlapped is the answer
    return credited or transcript.participant_id


async def extract_quotes(
    transcripts: list[PiiCleanTranscript],
    topic_maps: list[SessionTopicMap],
    llm_client: LLMClient,
    min_quote_words: int = 5,
    concurrency: int = 1,
    errors: list[str] | None = None,
    *,
    on_progress: Callable[[int, int], None] | None = None,
    on_session_done: Callable[[str, list[ExtractedQuote]], None] | None = None,
    dropped: dict[str, int] | None = None,
) -> tuple[list[ExtractedQuote], StageOutcome]:
    """Extract verbatim quotes from all transcripts.

    Args:
        transcripts: PII-cleaned transcripts.
        topic_maps: Topic boundaries for each transcript.
        llm_client: LLM client for analysis.
        min_quote_words: Minimum word count for a quote to be included.
        concurrency: Max concurrent LLM calls (default 1 = sequential).
        errors: Optional list to append error messages to (legacy short-form).
        on_progress: Optional ``callback(completed, total)`` fired as each
            session finishes — the same shape ``transcribe_sessions`` and
            ``remove_pii`` use. **Completions, not position:** this stage runs
            ``concurrency`` sessions at once and they finish out of order, so
            ``completed`` counts how many are done and never identifies which.
        on_session_done: Optional ``callback(session_id, quotes)`` fired when a
            session's extraction **succeeds** (zero quotes included), before
            the stage ends — so a caller can deliver each session's quotes as
            they come (docs/design-progressive-lenses.md, Phase 2). Not fired
            for a failed or early-stopped session.
        dropped: Optional ``{session_id: n}`` filled for each session that
            succeeded with ``n`` quotes left out because the model's reply had
            them incomplete (``salvage_items``). Absent means none left out.

    Returns:
        Tuple of (quotes, outcome). ``outcome`` records per-session
        attempts/successes/failures so the orchestrator can decide whether
        to abandon the run.
    """
    # Build a lookup from session_id to topic map
    topic_map_lookup: dict[str, SessionTopicMap] = {
        tm.session_id: tm for tm in topic_maps
    }

    semaphore = asyncio.Semaphore(concurrency)
    stop = asyncio.Event()
    consecutive_failures = 0
    outcome = StageOutcome(attempted=len(transcripts))
    # Sentiment strings outside the enum, kept as None: said once, after the run.
    unrecognised_sentiments: list[str] = []

    async def _process(
        transcript: PiiCleanTranscript,
    ) -> list[ExtractedQuote]:
        nonlocal consecutive_failures

        async with semaphore:
            if stop.is_set():
                # Early-stop sessions: not attempted at the LLM layer; record
                # as failures with a synthetic cause so abandon arithmetic
                # (succeeded == 0) reflects the user-visible reality.
                outcome.failed.append(StageFailure(
                    session_id=transcript.session_id,
                    cause=_build_cause(
                        RuntimeError("Skipped after consecutive upstream failures"),
                        stage="quote_extraction",
                        provider=llm_client.provider,
                        session_id=transcript.session_id,
                    ),
                ))
                return []

            logger.info(
                "%s: Extracting quotes",
                transcript.session_id,
            )
            topic_map = topic_map_lookup.get(transcript.session_id)
            try:
                with telemetry.session(transcript.participant_id):
                    quotes = await _extract_with_split(
                        transcript, topic_map, llm_client, min_quote_words,
                        dropped=dropped, unrecognised_sentiments=unrecognised_sentiments,
                    )
                consecutive_failures = 0
                outcome.succeeded += 1
                logger.info(
                    "%s: Extracted %d quotes",
                    transcript.session_id,
                    len(quotes),
                )
                if on_session_done is not None:
                    try:
                        on_session_done(transcript.session_id, quotes)
                    except Exception:  # noqa: BLE001 — delivery must not un-succeed extraction
                        # The quotes are still returned and written with the
                        # stage; only their early delivery is lost.
                        logger.warning(
                            "%s: quotes extracted but not delivered early",
                            transcript.session_id, exc_info=True,
                        )
                return quotes
            except Exception as exc:
                logger.debug(
                    "%s: Quote extraction failed: %s",
                    transcript.session_id,
                    failure_summary(exc),
                )
                if dropped is not None:
                    # A chunk that was salvaged before another failed: the
                    # session has no quotes, so none were "left out" of it.
                    dropped.pop(transcript.session_id, None)
                if errors is not None:
                    # The CLI prints this. Pydantic's own text is multi-line
                    # and names schema paths, which says nothing to a researcher.
                    errors.append(
                        _MALFORMED_REPLY
                        if isinstance(exc, (ValidationError, UnreadableReplyError))
                        else str(exc)
                    )
                outcome.failed.append(StageFailure(
                    session_id=transcript.session_id,
                    cause=_build_cause(
                        exc,
                        stage="quote_extraction",
                        provider=llm_client.provider,
                        session_id=transcript.session_id,
                    ),
                ))
                consecutive_failures += 1
                if consecutive_failures >= _FAIL_THRESHOLD:
                    logger.warning(
                        "Stopping quote extraction early — %d consecutive failures",
                        consecutive_failures,
                    )
                    stop.set()
                return []

    _completed = 0

    async def _process_counted(
        transcript: PiiCleanTranscript,
    ) -> list[ExtractedQuote]:
        # `finally`, so the count advances on a handled failure too.
        nonlocal _completed
        try:
            return await _process(transcript)
        finally:
            _completed += 1
            if on_progress is not None:
                on_progress(_completed, len(transcripts))

    results = await asyncio.gather(*(_process_counted(t) for t in transcripts))
    if unrecognised_sentiments:
        # One line per run, not per quote: a model that drifts off the enum
        # does it for every quote, and Signals counts none of them.
        logger.warning(
            "quote_sentiment_unrecognised | quotes=%d | examples=%s",
            len(unrecognised_sentiments),
            ", ".join(repr(v) for v in list(dict.fromkeys(unrecognised_sentiments))[:2]),
        )
    # Flatten per-participant quote lists into a single list
    all_quotes: list[ExtractedQuote] = []
    for quotes in results:
        all_quotes.extend(quotes)
    return all_quotes, outcome


async def _extract_one_pass(
    transcript: PiiCleanTranscript,
    topic_map: SessionTopicMap | None,
    llm_client: LLMClient,
    min_quote_words: int,
    dropped: dict[str, int] | None = None,
    unrecognised_sentiments: list[str] | None = None,
) -> list[ExtractedQuote]:
    """Extract quotes from a single transcript (or one chunk of one).

    Topic boundaries are scoped to the transcript's own time range: the one in
    force where it opens (moved to its start) and those inside it. On a chunk
    this drops out-of-window boundaries so the prompt's ``boundaries_text`` never
    references topics outside the chunk (Finding 5). This is where the
    filtering lives — sub-transcripts don't carry their own topic map, so the
    recursion passes the full map down and each pass scopes it locally.
    """
    # Format topic boundaries for the prompt, scoped to this transcript's span
    relevant_boundaries = _boundaries_in_range(topic_map, transcript.segments)
    if relevant_boundaries:
        boundaries_text = "\n".join(
            # Padded to match the transcript in the same prompt — one timecode
            # format per prompt, or the model has a mismatch to resolve again.
            f"- [{format_timecode_prompt(b.timecode_seconds)}] "
            # The transition type is deliberately NOT shown: a weak model copied
            # the parenthesised word into topic_label (BR-04, owner ruling A).
            + b.topic_label
            for b in relevant_boundaries
        )
    else:
        boundaries_text = "(No topic boundaries identified)"

    # Use the full transcript text (both researcher and participant visible
    # so the LLM understands context, but it must only extract participant quotes)
    transcript_text = transcript.full_text()

    _tmpl = get_prompt_template("quote-extraction")

    result = await llm_client.analyze(
        # Only the lead-ins follow the interface language; the quotes never do.
        system_prompt=_tmpl.system + quote_context_steer(),
        user_prompt=_tmpl.user.format(
            topic_boundaries=boundaries_text,
            transcript_text=wrap_untrusted("transcript", transcript_text),
        ),
        response_model=QuoteExtractionResult,
        prompt_template=_tmpl,
    )
    if dropped is not None and dropped_items(result):
        sid = transcript.session_id
        dropped[sid] = dropped.get(sid, 0) + dropped_items(result)

    # Convert LLM output to our domain models
    ceiling = timecode_ceiling(transcript)
    repairs = {"scaled": 0, "clamped": 0, "unparseable": 0}
    quotes: list[ExtractedQuote] = []
    for item in result.quotes:
        # Parse timecodes, then range-check them against the session's own
        # duration (see the timecode range guard above).
        try:
            start_tc = parse_model_timecode(item.start_timecode)
        except ValueError:
            logger.warning(
                "quote_timecode_unparseable | session=%s | field=start | raw=%r",
                transcript.session_id, item.start_timecode,
            )
            repairs["unparseable"] += 1
            start_tc = 0.0
        try:
            end_tc = parse_model_timecode(item.end_timecode)
        except ValueError:
            logger.warning(
                "quote_timecode_unparseable | session=%s | field=end | raw=%r",
                transcript.session_id, item.end_timecode,
            )
            repairs["unparseable"] += 1
            end_tc = start_tc

        start_tc, start_repair = repair_timecode(
            start_tc, ceiling,
            session_id=transcript.session_id,
            field="start", raw=item.start_timecode,
            kind="quote", out_of_range="clamp",
        )
        end_tc, end_repair = repair_timecode(
            end_tc, ceiling,
            session_id=transcript.session_id,
            field="end", raw=item.end_timecode,
            kind="quote", out_of_range="clamp",
        )
        for kind in (start_repair, end_repair):
            if kind:
                repairs[kind] += 1
        if (start_repair or end_repair) and end_tc < start_tc:
            # Repairing one end can invert the pair (a scaled start against a
            # clamped end). Collapse rather than ship a negative span into clip
            # export and the position-overlap key, onto the end that was NOT
            # clamped: a clamped value is known wrong, and collapsing a clamped
            # start onto it sent the quote's link to the end of the recording
            # (gpt-5.6-luna, 5 Dec 2026: start "05:04:40", end "05:11:00").
            if start_repair == "clamped" and end_repair != "clamped":
                start_tc = end_tc
            else:
                end_tc = start_tc

        # Resolve segment ordinal (see design-quote-sequences.md)
        seg_idx = _resolve_segment_index(start_tc, transcript.segments)

        # Parse quote type
        try:
            quote_type = QuoteType(item.quote_type)
        except ValueError:
            quote_type = QuoteType.SCREEN_SPECIFIC

        # Parse new sentiment field (v0.7+)
        sentiment: Sentiment | None = None
        if item.sentiment:
            try:
                sentiment = Sentiment(item.sentiment)
            except ValueError:
                sentiment = None
                if unrecognised_sentiments is not None:
                    unrecognised_sentiments.append(item.sentiment)
        intensity = max(1, min(3, item.intensity))

        # Parse deprecated fields for backward compatibility
        try:
            intent = QuoteIntent(item.intent)
        except ValueError:
            intent = QuoteIntent.NARRATION
        try:
            emotion = EmotionalTone(item.emotion)
        except ValueError:
            emotion = EmotionalTone.NEUTRAL
        try:
            journey_stage = JourneyStage(item.journey_stage)
        except ValueError:
            journey_stage = JourneyStage.OTHER

        # Skip very short quotes
        # By reading length, so an unspaced Japanese or Chinese quote counts its characters
        # (0.4 of a word each) and not the pieces between spaces (N167).
        word_count = reading_length(item.text)
        if word_count < min_quote_words:
            logger.debug(
                "Skipping short quote (%.1f words)",
                word_count,
            )
            continue

        # Apply smart quotes to the text (curly quotes)
        text = apply_smart_quotes(_restore_sentence_start(item.text, item.verbatim_excerpt))

        quotes.append(
            ExtractedQuote(
                session_id=transcript.session_id,
                participant_id=_credited_participant(transcript, start_tc, end_tc),
                start_timecode=start_tc,
                end_timecode=end_tc,
                text=text,
                verbatim_excerpt=item.verbatim_excerpt or "",
                topic_label=_checked_topic_label(
                    item.topic_label, topic_map.boundaries if topic_map else [], start_tc,
                ),
                quote_type=quote_type,
                researcher_context=item.researcher_context,
                sentiment=sentiment,
                intensity=intensity,
                segment_index=seg_idx,
                # Deprecated fields (backward compat)
                intent=intent,
                emotion=emotion,
                journey_stage=journey_stage,
            )
        )

    unrepaired = sum(_is_transition_word(q.topic_label) for q in quotes)
    if unrepaired:
        # Nothing better to say (no boundary to snap to): the word will head a section.
        logger.warning(
            "quote_topic_label_is_transition_type | session=%s | quotes=%d",
            transcript.session_id, unrepaired,
        )

    if any(repairs.values()):
        # One line per pass, so 63%-of-quotes-repaired is legible at a glance
        # rather than only as sixty individual warnings. `quotes` is the model's
        # own output count — the population the repair rate is measured over,
        # before the short-quote filter above drops any.
        logger.warning(
            "quote_timecodes_repaired | session=%s | quotes=%d | scaled=%d | "
            "clamped=%d | unparseable=%d",
            transcript.session_id, len(result.quotes),
            repairs["scaled"], repairs["clamped"], repairs["unparseable"],
        )

    return quotes


# ---------------------------------------------------------------------------
# Smart-split on output-cap truncation (low-output-cap model recovery)
# ---------------------------------------------------------------------------


async def _extract_with_split(
    transcript: PiiCleanTranscript,
    topic_map: SessionTopicMap | None,
    llm_client: LLMClient,
    min_quote_words: int,
    depth: int = 0,
    *,
    dropped: dict[str, int] | None = None,
    unrecognised_sentiments: list[str] | None = None,
) -> list[ExtractedQuote]:
    """Extract quotes, splitting the session on truncation or an overlong call.

    Reactive: one normal pass first; only on ``TruncatedResponseError``, or a
    pass that runs past ``_PASS_DEADLINE_S``, do we split and re-extract per
    chunk (Map-Reduce, no cross-chunk context). The per-session semaphore slot
    is held across the whole recursive chain by the caller
    (``extract_quotes._process``) — never released between sub-calls, so
    depth-N chains don't concurrently hammer the API.
    """
    deadline = (
        None if llm_client.provider in _NO_PASS_DEADLINE_PROVIDERS else _PASS_DEADLINE_S
    )
    try:
        quotes = await asyncio.wait_for(
            _extract_one_pass(
                transcript, topic_map, llm_client, min_quote_words, dropped,
                unrecognised_sentiments,
            ),
            timeout=deadline,
        )
    except asyncio.TimeoutError:
        logger.warning(
            "quote_extraction_pass_deadline | session=%s | depth=%d | segments=%d | "
            "deadline_s=%.0f",
            transcript.session_id, depth, len(transcript.segments), _PASS_DEADLINE_S,
        )
        if depth >= _SPLIT_MAX_DEPTH:
            raise _pass_timeout(depth) from None
        trigger = "timeout"
    except TruncatedResponseError:
        if depth >= _SPLIT_MAX_DEPTH:
            # Re-raise: the outer _process records exactly ONE StageFailure for
            # this session (Finding 10), categorised OUTPUT_TRUNCATED.
            raise
        trigger = "truncated"
    else:
        return quotes

    try:
        chunks, reason = _split_transcript(
            transcript, topic_map, _SPLIT_OVERLAP_FRACTION
        )
    except ValueError:
        if trigger == "timeout":
            # Can't be split (one turn, or a half with no participant): the
            # session still failed by running too long, so say that.
            raise _pass_timeout(depth) from None
        raise
    logger.info(
        "quote_extraction_split | session=%s | depth=%d | chunks=%d | reason=%s | "
        "trigger=%s",
        transcript.session_id,
        depth + 1,
        len(chunks),
        reason,
        trigger,
    )
    # ALL-OR-NOTHING per session: if any chunk re-raises after exhausting
    # its own depth budget, the whole session fails (Decision F3). The full
    # topic map is passed down; each pass scopes it to its own span.
    results: list[ExtractedQuote] = []
    for chunk in chunks:
        results.extend(
            await _extract_with_split(
                chunk, topic_map, llm_client, min_quote_words, depth + 1,
                dropped=dropped, unrecognised_sentiments=unrecognised_sentiments,
            )
        )
    # Dedup runs at every recursion level; each re-resolves segment_index
    # against *this* level's segments. The outermost call (depth 0) resolves
    # against the full transcript and is authoritative — intermediate
    # resolutions are harmless but not globally final. Don't add an
    # early-return that would let an intermediate (chunk-local) resolution
    # be the last word.
    return _dedupe_overlapping_quotes(results, transcript.segments)


class PassDeadlineError(TimeoutError):
    """A pass ran past ``_PASS_DEADLINE_S`` and could not be split further.

    A ``TimeoutError``, so it categorises as an SDK timeout did before R33;
    typed so ``_build_cause`` can tell, through any-llm, a model still writing
    from a network that never answered.
    """


def _pass_timeout(depth: int) -> PassDeadlineError:
    """The session's failure when a pass overran and could not be split further.

    Bristlenose-authored, no provider text. The word "timeout" categorises it
    NETWORK, the category an SDK timeout carried before R33.
    """
    return PassDeadlineError(
        f"quote extraction timeout: a pass at split depth {depth} ran past "
        f"{_PASS_DEADLINE_S:.0f} s"
    )


_TRANSITION_WORDS = frozenset(t.value for t in TransitionType)


def _checked_topic_label(label: str, boundaries: list[TopicBoundary], at: float) -> str:
    """A quote's topic label, with a transition type put back to the topic it stood for.

    Until quote-extraction 0.2.0 the prompt listed each boundary as "[00:10] Settings navigation
    (screen_change)", and a small model sometimes answered with the parenthetical, so a quote's
    label became "screen_change".
    That word then names a section in the report and over MCP (a 16 Nov 2026 walk showed it as a
    heading). A transition type is never a topic: snap it to the boundary in force at the quote's
    start. Any other label is left as the model wrote it, and with no boundary to snap to there
    is nothing better to say.
    """
    # The whole old-format prompt line copied back ("Settings navigation (screen_change)", from
    # older or cached replies): the topic is the part before the parenthetical.
    copied = _COPIED_LINE.fullmatch(label)
    if copied and _is_transition_word(copied.group("kind")):
        topic = copied.group("topic").strip()
        if topic and not _is_transition_word(topic):
            return topic
        label = copied.group("kind")
    if not _is_transition_word(label):
        return label
    # A boundary whose own label is a transition word (the same slip, one stage earlier)
    # is no better a topic to snap to. With no usable boundary already started, a later one
    # would file an early quote under a screen it has not reached: leave the label as it is.
    earlier = [
        b for b in boundaries
        if b.timecode_seconds <= at and not _is_transition_word(b.topic_label)
    ]
    if not earlier:
        return label
    return max(earlier, key=lambda b: b.timecode_seconds).topic_label


_COPIED_LINE = re.compile(
    r"\s*(?:\[[\d:]+\]\s*)?(?P<topic>.*?)\s*\(\s*(?P<kind>[\w -]+?)\s*\)\s*"
)


def _is_transition_word(label: str) -> bool:
    return label.strip().lower().replace(" ", "_").replace("-", "_") in _TRANSITION_WORDS


_SENTENCE_END = (".", "?", "!")


def _restore_sentence_start(text: str, excerpt: str) -> str:
    """Capitalise a quote that begins a sentence of the original but starts in lower case.

    The prompt has the model drop a leading filler ("Oh, the search was great"), and the
    text can come back as "the search was great": lower case at the start of a quote the
    participant did begin a sentence with. When the original (``verbatim_excerpt``) shows
    what was cut (a capitalised lead-in of up to three words ending in a comma, or any
    lead-in ending a sentence) the first letter is capitalised. No word is changed.
    A quote that starts mid-sentence in the original, begins with an ellipsis or a bracket,
    or has no excerpt to check against is left exactly as the model wrote it.
    """
    if not text or not text[0].islower() or not excerpt:
        return text
    words = re.findall(r"\w+", text)[:3]
    first = words[0]
    # A brand written with an inner capital ("iPhone", "eBay") or a hyphenated start ("e-mail")
    # is not a lower-case slip: capitalising it would misspell it.
    # Turkish dotted I and Dutch IJ: str.upper() would write the wrong letter.
    if first[0] == "i" and (first.startswith("ij") or any(c in text for c in "\u0131\u00e7\u015f\u011f")):
        return text
    if first[1:] != first[1:].lower() or text[len(first):len(first) + 1] in ("-", "'", "\u2019"):
        return text
    # Anchor on the quote's own opening words, not on the first word alone ("the" is everywhere).
    found = re.search(
        r"(?<!\w)" + r"\W+".join(re.escape(w) for w in words) + r"(?!\w)",
        excerpt, re.IGNORECASE,
    )
    if found is None or found.start() == 0:
        return text
    lead = excerpt[: found.start()].rstrip()
    if not lead or not lead[0].isupper():
        return text
    # A one-word lead-in ("Oh,", "Well,") is a filler; a longer clause before a comma is not,
    # and a trailing ellipsis is a pause, not a full stop.
    one_filler = lead.endswith(",") and len(lead.split()) == 1
    ended = lead.endswith(_SENTENCE_END) and not lead.endswith(("..", "\u2026"))
    if ended or one_filler:
        return text[0].upper() + text[1:]
    return text


def _boundaries_in_range(
    topic_map: SessionTopicMap | None,
    segments: list[TranscriptSegment],
) -> list[TopicBoundary]:
    """The topic boundaries in force across the segments' time span.

    Those inside the span, plus the one in force where it opens, moved to its
    start. Without that one, a session's opening topic never reached the prompt:
    s08 puts it at 0.0 and the first segment rarely starts there (a VTT's first
    cue at 00:02), so its quotes came back with an empty or wrong topic label;
    80% of the sessions in `trial-runs/` on 8 Dec 2026. A right-hand chunk lost
    the topic it opens in the same way. A boundary past the end is still dropped
    (s08's out-of-range rule relies on that).
    """
    if not topic_map or not topic_map.boundaries:
        return []
    if not segments:
        return list(topic_map.boundaries)
    lo = min(s.start_time for s in segments)
    hi = max(s.end_time for s in segments)
    ordered = sorted(topic_map.boundaries, key=lambda b: b.timecode_seconds)
    opening = [b for b in ordered if b.timecode_seconds <= lo][-1:]
    inside = [b for b in ordered if lo < b.timecode_seconds <= hi]
    return [b.model_copy(update={"timecode_seconds": lo}) for b in opening] + inside


def _has_participant_speech(segments: list[TranscriptSegment]) -> bool:
    """True if any segment is participant-attributable speech.

    Mirrors ``coverage._is_participant_code``: an explicit PARTICIPANT role, a
    ``p``-prefixed speaker code, or untagged speech (legacy / single-speaker
    transcripts, where everything is the participant). A chunk that is
    moderator/observer-only has no extractable quotes — treated as a split bug,
    not a silent zero-quote result.
    """
    for s in segments:
        if s.speaker_role == SpeakerRole.PARTICIPANT:
            return True
        code = s.speaker_code or ""
        if code.startswith("p"):
            return True
        if not code and s.speaker_role == SpeakerRole.UNKNOWN:
            return True
    return False


def _adjacent_gap(
    t: float,
    boundary_times: list[float],
    start: float,
    end: float,
) -> float:
    """Largest gap to a neighbouring boundary (or span edge) around time ``t``.

    A boundary bordering a long mono-topic run scores high, so the tiebreaker
    prefers splitting next to long uninterrupted runs over clean ones.
    """
    points = sorted({start, end, *boundary_times})
    try:
        i = points.index(t)
    except ValueError:
        return 0.0
    left = points[i] - points[i - 1] if i > 0 else 0.0
    right = points[i + 1] - points[i] if i < len(points) - 1 else 0.0
    return max(left, right)


def _choose_split_time(
    topic_map: SessionTopicMap | None,
    segments: list[TranscriptSegment],
    start: float,
    end: float,
    span: float,
) -> tuple[float, Literal["topic", "halves"]]:
    """Pick a split timecode. Tier 1: s08 topic boundary; tier 2: halves."""
    eligible: list[TopicBoundary] = []
    if topic_map and topic_map.boundaries and span > 0:
        lo = start + _BOUNDARY_MIDDLE_FRACTION * span
        hi = end - _BOUNDARY_MIDDLE_FRACTION * span
        eligible = [
            b for b in topic_map.boundaries if lo <= b.timecode_seconds <= hi
        ]

    if eligible:
        all_times = [b.timecode_seconds for b in topic_map.boundaries]  # type: ignore[union-attr]
        best = max(
            eligible,
            key=lambda b: (
                b.confidence,
                _adjacent_gap(b.timecode_seconds, all_times, start, end),
            ),
        )
        return best.timecode_seconds, "topic"

    # Mechanical halves — segment-count midpoint. Session-specific timecode
    # (durations differ), which the s10/s11 cross-session correction relies on.
    # CRITICAL: never a fixed clock-time cut — that correlates split bias
    # across the cohort and defeats the voting argument.
    mid_idx = len(segments) // 2
    return segments[mid_idx].start_time, "halves"


def _split_transcript(
    transcript: PiiCleanTranscript,
    topic_map: SessionTopicMap | None,
    overlap_fraction: float,
) -> tuple[list[PiiCleanTranscript], Literal["topic", "halves"]]:
    """Split a transcript at the best available natural boundary.

    Two-tier hierarchy (see handoff): high-confidence s08 topic boundary in the
    middle 60% (tiebreak by bordering the longest mono-topic run) → mechanical
    halves. The topic tier cuts by time around the boundary; the halves tier
    cuts by segment index (output scales with segment count, not elapsed time).
    Either way both chunks share a ~10% overlap band so cross-seam quotes
    survive; ``segment_index`` values are preserved from the parent.

    Returns ``(chunks, reason)`` with ``reason`` a closed enum so the re-id-key
    log line stays bristlenose-controlled (Finding 16). When exactly one chunk
    has no participant speech, only the other is returned (8 Dec 2026).

    Raises:
        ValueError("empty chunk"): if neither chunk has participant speech, or the
            only one that does is no smaller than the transcript (Finding 7) —
            the caller records a StageFailure rather than silently producing zero
            quotes.
    """
    segments = transcript.segments
    if len(segments) < 2:
        raise ValueError("empty chunk")

    start = min(s.start_time for s in segments)
    end = max(s.end_time for s in segments)
    span = end - start
    # An untimed transcript (a plain Word document, every segment at 0.0) has
    # no span, so the topic tier is out of reach — but the halves tier cuts by
    # turn count and needs no clock, so it still halves the output. Refusing
    # here failed every long untimed interview outright (R33).

    split_time, reason = _choose_split_time(topic_map, segments, start, end, span)

    if reason == "topic":
        # Cut by time around the boundary. Safe from "one chunk keeps almost
        # everything" because tier-1 eligibility already bounds the boundary to
        # the middle 60% of the span (so split_time ± overlap stays inside the
        # transcript with room to spare on both sides).
        overlap = overlap_fraction * span
        left_segs = [s for s in segments if s.start_time <= split_time + overlap]
        right_segs = [s for s in segments if s.start_time >= split_time - overlap]
    else:
        # Mechanical halves: cut by SEGMENT INDEX, not time. Output scales with
        # the amount of speech (≈ segment count), and an index split guarantees
        # each half is ~half the segments regardless of how speech is
        # distributed in time. A time cut around the count-midpoint timecode
        # could pull nearly all segments into one chunk when density is
        # back-loaded (long sparse intro, dense tail) — that stalls the
        # recursion at full depth without ever shrinking the output. Index
        # halving can't stall and can't empty a half on lopsided density.
        logger.warning(
            "split_fallback_halves | session=%s | duration=%.1f",
            transcript.session_id,
            span,
        )
        mid_idx = len(segments) // 2
        overlap_count = max(1, round(len(segments) * overlap_fraction))
        left_segs = segments[: mid_idx + overlap_count]
        right_segs = segments[mid_idx - overlap_count :]

    left_speaks = _has_participant_speech(left_segs)
    right_speaks = _has_participant_speech(right_segs)
    if not left_speaks and not right_speaks:
        raise ValueError("empty chunk")
    if not (left_speaks and right_speaks):
        # One side is moderator-only, which the prompt forbids quoting, so it can
        # never yield a quote: carry on with the side that has the participant,
        # rather than lose the interview (FOSSDA s9, 5 Dec 2026: speech recognition
        # filed the interviewee's last nine turns under [m1], a pass overran, and
        # refusing here cost all of it). The chunks cover every segment, so no
        # participant speech is dropped. The kept side must be smaller, or the
        # recursion would redo the same pass at every depth.
        kept = left_segs if left_speaks else right_segs
        if len(kept) >= len(segments):
            raise ValueError("empty chunk")
        logger.warning(
            "quote_extraction_split_moderator_only | session=%s | kept=%d | dropped=%d",
            transcript.session_id,
            len(kept),
            len(right_segs if left_speaks else left_segs),
        )
        return [transcript.model_copy(update={"segments": kept})], reason

    left = transcript.model_copy(update={"segments": left_segs})
    right = transcript.model_copy(update={"segments": right_segs})
    return [left, right], reason


def _dedupe_overlapping_quotes(
    quotes: list[ExtractedQuote],
    full_segments: list[TranscriptSegment],
) -> list[ExtractedQuote]:
    """Merge quotes extracted from overlapping chunks.

    Dedup key is ``verbatim_excerpt`` (Decision F6 — the original substring
    before editorial cleanup, so smart-quote/whitespace variants of ``text``
    collapse). Quotes with an empty ``verbatim_excerpt`` can't be keyed and are
    all kept. After dedup, ``segment_index`` is re-resolved against the FULL
    original transcript so global ordinals are correct (Finding 22).
    """
    seen: set[str] = set()
    merged: list[ExtractedQuote] = []
    for q in quotes:
        key = q.verbatim_excerpt
        if key:
            if key in seen:
                continue
            seen.add(key)
        new_idx = _resolve_segment_index(q.start_timecode, full_segments)
        merged.append(q.model_copy(update={"segment_index": new_idx}))
    return merged
