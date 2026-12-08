"""Data models shared across all pipeline stages."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, SerializerFunctionWrapHandler, model_serializer

from bristlenose.events import PipelineSummary

# Re-exported so the many stages importing it from here keep working. There is
# exactly one implementation, in utils.timecodes — see docs/design-shared-formats.md.
from bristlenose.utils.timecodes import format_timecode as format_timecode
from bristlenose.utils.timecodes import format_timecode_prompt

# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


class FileType(str, Enum):
    AUDIO = "audio"
    VIDEO = "video"
    SUBTITLE_SRT = "subtitle_srt"
    SUBTITLE_VTT = "subtitle_vtt"
    DOCX = "docx"


class SpeakerRole(str, Enum):
    RESEARCHER = "researcher"
    PARTICIPANT = "participant"
    OBSERVER = "observer"
    UNKNOWN = "unknown"


class TransitionType(str, Enum):
    SCREEN_CHANGE = "screen_change"
    TOPIC_SHIFT = "topic_shift"
    TASK_CHANGE = "task_change"
    GENERAL_CONTEXT = "general_context"


class QuoteType(str, Enum):
    SCREEN_SPECIFIC = "screen_specific"
    GENERAL_CONTEXT = "general_context"


class Sentiment(str, Enum):
    """Research-backed sentiment categories for quote tagging.

    See docs/academic-sources.html for theoretical foundations.
    """

    FRUSTRATION = "frustration"  # Difficulty, annoyance, friction
    CONFUSION = "confusion"  # Not understanding, uncertainty
    DOUBT = "doubt"  # Scepticism, worry, distrust
    SURPRISE = "surprise"  # Expectation mismatch (neutral — flag for investigation)
    SATISFACTION = "satisfaction"  # Met expectations, task success
    DELIGHT = "delight"  # Exceeded expectations, pleasure
    CONFIDENCE = "confidence"  # Trust, feeling in control


# Deprecated enums — kept for backward compatibility with existing intermediate JSON
class QuoteIntent(str, Enum):
    NARRATION = "narration"
    CONFUSION = "confusion"
    JUDGMENT = "judgment"
    FRUSTRATION = "frustration"
    DELIGHT = "delight"
    SUGGESTION = "suggestion"
    TASK_MANAGEMENT = "task_management"


class EmotionalTone(str, Enum):
    NEUTRAL = "neutral"
    FRUSTRATED = "frustrated"
    DELIGHTED = "delighted"
    CONFUSED = "confused"
    AMUSED = "amused"
    SARCASTIC = "sarcastic"
    CRITICAL = "critical"


class JourneyStage(str, Enum):
    LANDING = "landing"
    BROWSE = "browse"
    SEARCH = "search"
    PRODUCT_DETAIL = "product_detail"
    CART = "cart"
    CHECKOUT = "checkout"
    ERROR_RECOVERY = "error_recovery"
    OTHER = "other"


# ---------------------------------------------------------------------------
# Ingestion models
# ---------------------------------------------------------------------------


# Every format the bundled ffmpeg already decodes AND a researcher plausibly
# receives. Widened 18 Aug 2026 after a 58-file format-torture drop showed 16
# real recordings — a Skype-for-Business .wmv, an AVCHD camcorder .mts, a
# feature-phone .3gp — being declined despite ffprobe reading them perfectly.
#
# Deliberately NOT here: .ts and .mts's sibling spellings are ambiguous.
# macOS maps `.ts` to MPEG-2 transport stream, so Spotlight indexes 33,381
# TypeScript files on a dev machine as `public.movie`. Accepting `.ts` by
# extension would ingest a frontend checkout as video. If transport streams
# ever need first-class support, gate them on content sniffing, not suffix.
AUDIO_EXTENSIONS = {
    ".wav", ".mp3", ".m4a", ".flac", ".ogg", ".wma", ".aac",
    ".aiff", ".aif", ".caf",
}
VIDEO_EXTENSIONS = {
    ".mp4", ".m4v", ".mov", ".avi", ".mkv", ".webm",
    ".wmv", ".asf", ".mts", ".m2ts", ".3gp", ".flv", ".mpg", ".mpeg",
}
SUBTITLE_SRT_EXTENSIONS = {".srt"}
SUBTITLE_VTT_EXTENSIONS = {".vtt"}
DOCX_EXTENSIONS = {".docx"}

ALL_EXTENSIONS = (
    AUDIO_EXTENSIONS | VIDEO_EXTENSIONS | SUBTITLE_SRT_EXTENSIONS | SUBTITLE_VTT_EXTENSIONS | DOCX_EXTENSIONS
)


def classify_file(path: Path) -> FileType | None:
    """Return the FileType for a path, or None if unsupported."""
    ext = path.suffix.lower()
    if ext in AUDIO_EXTENSIONS:
        return FileType.AUDIO
    if ext in VIDEO_EXTENSIONS:
        return FileType.VIDEO
    if ext in SUBTITLE_SRT_EXTENSIONS:
        return FileType.SUBTITLE_SRT
    if ext in SUBTITLE_VTT_EXTENSIONS:
        return FileType.SUBTITLE_VTT
    if ext in DOCX_EXTENSIONS:
        return FileType.DOCX
    return None


class MediaTimeMeta(BaseModel):
    """Time metadata read from a media CONTAINER — the recorder wrote it, and it
    survives copying and downloading, which the filesystem's birthtime does not.

    Captured at ingest (``docs/design-timezones.md`` § 5.1) and read by
    ``utils.session_start`` to place a session's start (§ 5.4). Fields are optional
    because coverage is partial by construction: recorder-written files carry
    them, ffmpeg-transcoded ones do not.

    ``creation_local`` is the one field that answers *what did the clock in
    the room say, and in what zone* — an aware datetime carrying the file's own
    offset (``com.apple.quicktime.creationdate``). ``creation_utc`` is the
    same instant from ``creation_time``, whose ``Z`` was verified honest against
    a BST-era file. ``author`` is Apple's free-text authoring field: ReplayKit stamps
    ``ReplayKitRecording`` there, but QuickTime Player and iMovie stamp the
    Mac's owner — measured, it carried a real person's name. Keep, drop or
    redact is a consent-gradient decision owed before § 5.3 persists it.
    ``make``/``model``/``software``/``encoder`` are what § 5.2's writer
    classifier will read; ``encoder`` is the muxer, never the stream codec.
    """

    creation_utc: datetime | None = None
    creation_local: datetime | None = None
    offset_minutes: int | None = None
    make: str | None = None
    model: str | None = None
    software: str | None = None
    encoder: str | None = None
    author: str | None = None
    #: Broadcast WAV start on the recorder's own clock — NAIVE, no zone
    #: (bext OriginationDate + OriginationTime; ffprobe `date` + bare
    #: `creation_time`). Field recorders: Zoom H/F series, Sound Devices, Tascam.
    origination: datetime | None = None
    #: bext Originator (ffprobe `encoded_by`), e.g. "ZOOM F8".
    originator: str | None = None
    #: GoPro's format-level `firmware` ("HD8.01.01.20.00"); identifies the camera.
    firmware: str | None = None


class InputFile(BaseModel):
    """A single input file discovered during ingestion."""

    path: Path
    file_type: FileType
    created_at: datetime
    size_bytes: int
    duration_seconds: float | None = None
    # Container time metadata, captured at ingest; read by utils.session_start.
    container_meta: MediaTimeMeta | None = None
    error: str | None = None
    #: The stage that wrote ``error``, when it was not stage 2 (which judges a
    #: file unreadable and is the default): ``"s01_ingest"`` for a copy the
    #: session registry folds into another session (R49, decision #97). The
    #: Files bucket labels the row with it.
    error_stage: str | None = None


class InputSession(BaseModel):
    """One research session — one or more participants, one or more input files."""

    session_id: str  # "s1", "s2", ... — session identity
    session_number: int  # 1, 2, ...
    participant_id: str  # primary participant "p1" — provisional until Stage 5b
    participant_number: int  # primary participant number
    files: list[InputFile]
    audio_path: Path | None = None
    has_existing_transcript: bool = False
    session_date: datetime
    #: Which signal `session_date` came from (`utils.session_start.StartSource`
    #: value); None for a session not resolved by ingest.
    session_start_source: str | None = None

    @property
    def has_audio(self) -> bool:
        return any(f.file_type == FileType.AUDIO for f in self.files)

    @property
    def has_video(self) -> bool:
        return any(f.file_type == FileType.VIDEO for f in self.files)

    @property
    def has_subtitles(self) -> bool:
        return any(
            f.file_type in (FileType.SUBTITLE_SRT, FileType.SUBTITLE_VTT) for f in self.files
        )

    @property
    def has_docx(self) -> bool:
        return any(f.file_type == FileType.DOCX for f in self.files)


# ---------------------------------------------------------------------------
# Transcript models
# ---------------------------------------------------------------------------


class Word(BaseModel):
    """A single word with timing information."""

    text: str
    start_time: float  # seconds
    end_time: float  # seconds
    confidence: float = 1.0


#: ``TranscriptSegment.source`` for cues read from a transcript Bristlenose's
#: own cloud import wrote (it carries a ``NOTE bristlenose-cloud-transcript``
#: block — ``docs/design-cloud-import-transcripts.md`` §4). A vendor ``.vtt``
#: stays ``"vtt"``.
CLOUD_TRANSCRIPT_SOURCE = "cloud-vtt"

#: Sources a subtitle file can produce (stage 3).
SUBTITLE_SOURCES = frozenset({"srt", "vtt", CLOUD_TRANSCRIPT_SOURCE})

#: Every source that came from a transcript FILE rather than from Whisper. The
#: platform — or the researcher's own export — decided who spoke, so a label on
#: one of these is a *platform label*: never second-guessed by a model, and it
#: beats the LLM's guess at a participant's name. Whisper backends write their
#: own names ("whisper", "mlx-whisper", "faster-whisper").
PLATFORM_TRANSCRIPT_SOURCES = frozenset(SUBTITLE_SOURCES | {"docx"})


#: How an inaudible segment is written in the transcript ``.txt``/``.md`` files,
#: and read back. The usual transcription convention; it appears only in those
#: files and in LLM input, never in the report, where the flag is drawn instead.
INAUDIBLE_TOKEN = "[inaudible]"

class TranscriptSegment(BaseModel):
    """A contiguous segment of speech from one speaker."""

    start_time: float  # seconds
    end_time: float  # seconds
    text: str
    speaker_label: str | None = None  # "Speaker A", "John Smith", etc.
    speaker_role: SpeakerRole = SpeakerRole.UNKNOWN
    speaker_code: str = ""  # "p1", "m1", "m2", "o1" — per-segment speaker identity
    words: list[Word] = Field(default_factory=list)
    source: str = ""  # "whisper" / "mlx-whisper" / "faster-whisper", "srt", "vtt", "cloud-vtt", "docx"
    segment_index: int = -1  # 0-based ordinal within the session transcript
    #: Someone spoke here and nothing usable was heard. ``text`` is empty and
    #: ``words`` too: Whisper's guess is not kept, so it can never be quoted.
    #: Surfaces draw it as a gap of this duration, never as words; the
    #: transcript files carry it as `INAUDIBLE_TOKEN`.
    inaudible: bool = False

    @property
    def line_text(self) -> str:
        """The text for a transcript file line or an LLM prompt: the inaudible
        token for a gap, the words otherwise."""
        return INAUDIBLE_TOKEN if self.inaudible else self.text

    @model_serializer(mode="wrap")
    def _omit_false_inaudible(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        # Absent unless set, so the dump of every existing segment is unchanged:
        # the stage fingerprints hash it, and a new key would re-run (and bill)
        # speaker identification, topics and quotes on every project.
        data: dict[str, Any] = handler(self)
        if not self.inaudible:
            data.pop("inaudible", None)
        return data



class FullTranscript(BaseModel):
    """Complete transcript for one session, with all segments normalised."""

    session_id: str  # "s1", "s2", ... — session identity
    participant_id: str  # primary participant code
    source_file: str
    session_date: datetime
    duration_seconds: float
    segments: list[TranscriptSegment]
    #: What Whisper decided the audio was, when it was left to decide. ``None``
    #: for a transcript that came from a subtitle or docx file (nothing
    #: detected anything), and ``None`` for a run that PINNED the language via
    #: ``--whisper-language`` — a pinned value is our input echoed back, not a
    #: detection, and recording it as one would be a tautology dressed as
    #: evidence. Surfaced in the transcript file's header so the researcher can
    #: see what the model thought it was listening to.
    detected_language: str | None = None
    #: The language the run was TOLD to transcribe in (``--whisper-language``),
    #: for a session Whisper transcribed. Kept apart from ``detected_language``
    #: for the reason above, and recorded as ``(set)`` rather than
    #: ``(detected)``: it is not evidence of anything, but it IS the language,
    #: and an exported clip's subtitle track needs one.
    pinned_language: str | None = None

    def full_text(self) -> str:
        """Return the full transcript as timestamped text, for LLM PROMPTS.

        ``format_timecode_prompt``, NOT ``format_timecode``: the only two callers
        are the s08 and s09 prompts, both of which ask the model for ``HH:MM:SS``
        and parse its answer back with ``parse_timecode``. Rendering the
        transcript in the same padded form is what stops a model resolving the
        mismatch itself. See that function's docstring for the measurement.

        This is NOT the on-disk transcript format — s07 writes that, still via
        ``format_timecode``, and ``pipeline.py`` reads it back.
        """
        lines: list[str] = []
        for seg in self.segments:
            tc = format_timecode_prompt(seg.start_time)
            role_tag = f" [{seg.speaker_role.value.upper()}]" if seg.speaker_role != SpeakerRole.UNKNOWN else ""
            lines.append(f"[{tc}]{role_tag} {seg.line_text}")
        return "\n\n".join(lines)

    def participant_text(self) -> str:
        """Return only participant speech as timestamped text, for LLM PROMPTS.

        No callers as of 11 Sep 2026. Padded like ``full_text`` anyway, so a
        future caller inherits the fix rather than the defect it was written to
        remove.
        """
        lines: list[str] = []
        for seg in self.segments:
            if seg.speaker_role == SpeakerRole.PARTICIPANT:
                tc = format_timecode_prompt(seg.start_time)
                lines.append(f"[{tc}] {seg.line_text}")
        return "\n\n".join(lines)


class PiiCleanTranscript(FullTranscript):
    """Same structure as FullTranscript, but with PII redacted from text."""

    pii_entities_found: int = 0


# ---------------------------------------------------------------------------
# Topic segmentation models
# ---------------------------------------------------------------------------


class TopicBoundary(BaseModel):
    """A point in the transcript where the topic or screen changes."""

    timecode_seconds: float
    topic_label: str
    transition_type: TransitionType
    confidence: float = 1.0


class SessionTopicMap(BaseModel):
    """All topic boundaries for one session."""

    session_id: str  # "s1", "s2", ... — session identity
    participant_id: str  # primary participant code
    boundaries: list[TopicBoundary]

    def topic_at(self, seconds: float) -> TopicBoundary | None:
        """Return the topic boundary active at a given timecode."""
        active: TopicBoundary | None = None
        for b in self.boundaries:
            if b.timecode_seconds <= seconds:
                active = b
            else:
                break
        return active


# ---------------------------------------------------------------------------
# Quote models
# ---------------------------------------------------------------------------


class ExtractedQuote(BaseModel):
    """A single verbatim quote extracted from participant speech."""

    session_id: str = ""  # "s1", "s2", ... — session identity
    participant_id: str
    start_timecode: float  # seconds
    end_timecode: float  # seconds
    text: str  # verbatim with editorial cleanup applied
    verbatim_excerpt: str = ""  # exact original substring before editorial cleanup
    topic_label: str
    quote_type: QuoteType
    researcher_context: str | None = None  # e.g. "When asked about the dashboard"

    # New sentiment field (v0.7+)
    sentiment: Sentiment | None = None  # Single dominant sentiment, or None if descriptive
    intensity: int = 1  # 1=mild, 2=moderate, 3=strong — kept for future use

    # Segment ordinal — position of the source segment in the transcript (see design-quote-sequences.md)
    segment_index: int = -1  # -1 = unknown (backward compat with pre-v0.11 data)

    # Deprecated fields — kept for backward compatibility with existing intermediate JSON
    intent: QuoteIntent = QuoteIntent.NARRATION
    emotion: EmotionalTone = EmotionalTone.NEUTRAL
    journey_stage: JourneyStage = JourneyStage.OTHER

    def formatted(self, display_name: str | None = None) -> str:
        """Render the quote in final output format."""
        from bristlenose.utils.markdown import EM_DASH, LQUOTE, RQUOTE

        tc = format_timecode(self.start_timecode)
        name = display_name if display_name else self.participant_id
        prefix = f"[{self.researcher_context}] " if self.researcher_context else ""
        return f"{prefix}[{tc}] {LQUOTE}{self.text}{RQUOTE} {EM_DASH} {name}"


class ScreenCluster(BaseModel):
    """A group of quotes about the same screen or task."""

    screen_label: str
    description: str
    display_order: int
    quotes: list[ExtractedQuote]


class ThemeGroup(BaseModel):
    """A group of general/contextual quotes sharing an emergent theme."""

    theme_label: str
    description: str
    quotes: list[ExtractedQuote]


# ---------------------------------------------------------------------------
# Pipeline result
# ---------------------------------------------------------------------------


class PipelineResult(BaseModel):
    """Top-level result object for the entire pipeline run."""

    project_name: str
    participants: list[InputSession]
    raw_transcripts: list[FullTranscript]
    clean_transcripts: list[PiiCleanTranscript]
    screen_clusters: list[ScreenCluster]
    theme_groups: list[ThemeGroup]
    output_dir: Path
    report_path: Path | None = None
    people: PeopleFile | None = None
    # Pipeline timing and LLM usage (populated by run/analyze, zero for render)
    elapsed_seconds: float = 0.0
    llm_input_tokens: int = 0
    llm_output_tokens: int = 0
    llm_calls: int = 0
    # Calls cut off before answering: not in the token totals (LLMUsageTracker)
    llm_cancelled_calls: int = 0
    llm_model: str = ""
    llm_provider: str = ""
    total_quotes: int = 0
    # Human-readable error reason when pipeline fails (e.g. "API credit balance too low")
    pipeline_error: str = ""
    pipeline_error_link: str = ""
    # Warning reason when pipeline partially succeeds (some sessions failed)
    pipeline_warning: str = ""
    # Per-stage outcome rollup. Populated by run / analyze / transcribe-only;
    # None for render. Carried through to the terminus event by the CLI.
    summary: PipelineSummary | None = None


# ---------------------------------------------------------------------------
# People file models (participant registry)
# ---------------------------------------------------------------------------


class PersonComputed(BaseModel):
    """Stats refreshed on every pipeline run."""

    participant_id: str
    session_id: str = ""  # "s1", "s2", ... — which session this entry belongs to
    session_date: datetime
    duration_seconds: float
    words_spoken: int
    pct_words: float  # % of total words across all participants
    pct_time_speaking: float  # % of session duration spent speaking
    source_file: str
    #: ``"failed"`` marks a placeholder row: the session was ingested (it holds
    #: this id and number) but no transcript came out of it, so the stats above
    #: are zeros, not measurements. ``None`` (written as no key at all) is every
    #: ordinary row, so files written before 16 Nov 2026 read unchanged and a
    #: reader that has never heard of the field ignores it (pydantic's default
    #: ``extra="ignore"``). Refreshed with the rest of ``computed`` each run, so
    #: a session that later succeeds loses the mark. Contract:
    #: ``docs/design-shared-formats.md`` § people.yaml.
    status: Literal["failed"] | None = None


class PersonEditable(BaseModel):
    """Human-editable fields — preserved across re-runs."""

    full_name: str = ""
    short_name: str = ""  # display name in reports
    role: str = ""  # job title or main activity
    persona: str = ""  # archetype label
    notes: str = ""


class PersonEntry(BaseModel):
    """One participant: computed stats + human-editable fields."""

    computed: PersonComputed
    editable: PersonEditable = Field(default_factory=PersonEditable)


class PeopleFile(BaseModel):
    """Complete people.yaml structure."""

    generated_by: str = "bristlenose"
    last_updated: datetime = Field(default_factory=datetime.now)
    participants: dict[str, PersonEntry] = Field(default_factory=dict)


# Resolve forward reference: PipelineResult.people uses PeopleFile defined above.
PipelineResult.model_rebuild()
