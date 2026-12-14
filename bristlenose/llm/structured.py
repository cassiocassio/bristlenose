"""Pydantic models for structured LLM output parsing."""

from __future__ import annotations

import json
from typing import Any, ClassVar, NamedTuple, cast

from pydantic import BaseModel, Field, PrivateAttr, ValidationError, field_validator

# ---------------------------------------------------------------------------
# Speaker identification (Stage 5b)
# ---------------------------------------------------------------------------


class SpeakerBoundary(BaseModel):
    """A speaker change boundary in a single-speaker transcript."""

    segment_index: int = Field(
        ge=0,
        description=(
            "0-based index of the transcript line where this speaker starts talking. "
            "The first boundary must be at the first line index shown."
        ),
    )
    speaker_id: str = Field(
        description="Speaker identifier, e.g. 'Speaker A', 'Speaker B'"
    )
    person_name: str = Field(
        default="",
        description=(
            "The speaker's real name if mentioned in the transcript "
            "(e.g. 'my name is Brian', 'thank you Daniel'). "
            "Empty string if unknown."
        ),
    )


class SpeakerSplitAssignment(BaseModel):
    """LLM output for splitting a single-speaker transcript into multiple speakers."""

    speaker_count: int = Field(description="Number of distinct speakers detected")
    boundaries: list[SpeakerBoundary] = Field(
        description=(
            "Speaker change boundaries in chronological order. "
            "Each boundary means 'from this segment index onwards, this speaker is talking'. "
            "Must start at the first line index shown."
        )
    )


class SpeakerRoleItem(BaseModel):
    """A single speaker-to-role assignment with optional name extraction."""

    speaker_label: str = Field(
        description="The speaker label from the transcript (e.g. 'Speaker A', 'John Smith')"
    )
    role: str = Field(description="One of: researcher, participant, observer")
    reasoning: str = Field(description="Brief explanation for the assignment")
    person_name: str = Field(
        default="",
        description=(
            "The person's real name if mentioned in the transcript "
            "(e.g. from a self-introduction like 'Hi, I'm Sarah'). "
            "Empty string if unknown."
        ),
    )
    job_title: str = Field(
        default="",
        description=(
            "The person's job title or professional role if mentioned "
            "(e.g. 'product manager', 'UX designer'). "
            "Empty string if unknown."
        ),
    )


class SpeakerRoleAssignment(BaseModel):
    """LLM output for speaker role identification."""

    assignments: list[SpeakerRoleItem] = Field(description="Role assignment for each speaker")


# ---------------------------------------------------------------------------
# Topic segmentation (Stage 8)
# ---------------------------------------------------------------------------


class TopicBoundaryItem(BaseModel):
    """A single topic transition point."""

    timecode: str = Field(description="Timestamp where the transition occurs (HH:MM:SS)")
    topic_label: str = Field(description="Concise 3-8 word label for the new topic or screen")
    transition_type: str = Field(
        description="One of: screen_change, topic_shift, task_change, general_context"
    )
    confidence: float = Field(
        description="Confidence score 0.0-1.0",
        ge=0.0,
        le=1.0,
    )


class TopicSegmentationResult(BaseModel):
    """LLM output for topic segmentation of one transcript."""

    boundaries: list[TopicBoundaryItem] = Field(
        description="All topic/screen transitions found in the transcript, in chronological order"
    )


# ---------------------------------------------------------------------------
# Quote extraction (Stage 9)
# ---------------------------------------------------------------------------


class ExtractedQuoteItem(BaseModel):
    """A single extracted quote with editorial cleanup applied."""

    start_timecode: str = Field(description="Start timestamp of the quote (HH:MM:SS)")
    end_timecode: str = Field(description="End timestamp of the quote (HH:MM:SS)")
    text: str = Field(
        description=(
            "The verbatim quote text with editorial cleanup: "
            "filler words replaced with '...', "
            "gentle grammar fixes with [inserted words] in square brackets, "
            "preserving natural emotion and expression"
        )
    )
    verbatim_excerpt: str = Field(
        default="",
        description=(
            "The EXACT original substring from the transcript that this quote "
            "is based on, before any editorial cleanup, from the quote's first "
            "word to its last (the whole passage, not only its first sentence). "
            "Copy-paste the participant's words verbatim — including filler "
            "words, grammar errors, and disfluencies. Must be a contiguous "
            "substring of the transcript text."
        ),
    )
    topic_label: str = Field(description="The topic/screen this quote relates to")
    quote_type: str = Field(description="One of: screen_specific, general_context")
    researcher_context: str | None = Field(
        default=None,
        description=(
            "Optional context from the researcher's question, "
            "e.g. 'When asked about the settings page'. "
            "Only include if the quote is unintelligible without it."
        ),
    )
    # New sentiment field (v0.7+)
    sentiment: str | None = Field(
        default=None,
        description=(
            "Single dominant sentiment: frustration, confusion, doubt, surprise, "
            "satisfaction, delight, confidence. Leave empty/null if purely descriptive."
        ),
    )
    intensity: int = Field(
        default=1,
        description="Sentiment intensity: 1 (mild), 2 (moderate), 3 (strong)",
        ge=1,
        le=3,
    )
    # Deprecated fields — kept for backward compatibility
    intent: str = Field(
        default="narration",
        description="DEPRECATED: use sentiment instead",
    )
    emotion: str = Field(
        default="neutral",
        description="DEPRECATED: use sentiment instead",
    )
    journey_stage: str = Field(
        default="other",
        description="DEPRECATED",
    )


class QuoteExtractionResult(BaseModel):
    """LLM output for quote extraction from one transcript."""

    # One quote missing a field must not cost the session every other quote
    # (`salvage_items`). Opt-in per model: a quote stands alone, whereas a
    # dropped screen cluster or theme would orphan the quotes it held.
    salvage_field: ClassVar[str] = "quotes"

    quotes: list[ExtractedQuoteItem] = Field(
        description="All substantive verbatim quotes extracted from the participant's speech"
    )

    # How many quotes `salvage_items` left out of this reply; 0 when it validated whole.
    _dropped_items: int = PrivateAttr(default=0)


# ---------------------------------------------------------------------------
# Quote clustering by screen (Stage 10)
# ---------------------------------------------------------------------------


class ScreenClusterItem(BaseModel):
    """A screen/task cluster with assigned quote indices."""

    screen_label: str = Field(description="Normalised label for this screen or task")
    description: str = Field(description="Brief 1-2 sentence description of this screen/task")
    display_order: int = Field(description="Order in the logical product flow (1-based)")
    quote_indices: list[int] = Field(
        description="Indices of quotes (0-based) that belong to this cluster"
    )


class ScreenClusteringResult(BaseModel):
    """LLM output for clustering screen-specific quotes."""

    clusters: list[ScreenClusterItem] = Field(
        description="Screen clusters ordered by logical product flow"
    )


# ---------------------------------------------------------------------------
# Thematic grouping (Stage 11)
# ---------------------------------------------------------------------------


class ThemeGroupItem(BaseModel):
    """A theme group with assigned quote indices."""

    theme_label: str = Field(description="Concise label for this theme")
    description: str = Field(description="Brief 1-2 sentence description of this theme")
    quote_indices: list[int] = Field(
        description="Indices of quotes (0-based) that belong to this theme. Each quote should appear in exactly one theme."
    )


class ThematicGroupingResult(BaseModel):
    """LLM output for thematic grouping of contextual quotes."""

    themes: list[ThemeGroupItem] = Field(
        description="Emergent themes identified across all contextual quotes"
    )


# ---------------------------------------------------------------------------
# AutoCode — codebook tag application (serve mode)
# ---------------------------------------------------------------------------


class AutoCodeTagAssignment(BaseModel):
    """A single tag assignment for one quote in an AutoCode batch."""

    quote_index: int = Field(description="0-based index of the quote in the batch")
    tag_name: str = Field(
        description=(
            "The codebook tag name that best matches this quote. "
            "Always return the single best-matching tag — use a low "
            "confidence score (0.1-0.3) when the match is weak."
        )
    )
    confidence: float = Field(
        description="Confidence score 0.0-1.0 for this assignment",
        ge=0.0,
        le=1.0,
    )
    rationale: str = Field(
        description=(
            "Brief 1-sentence explanation for why this tag was chosen, "
            "referencing specific words in the quote and explaining why "
            "adjacent tags were ruled out"
        )
    )


class AutoCodeBatchResult(BaseModel):
    """LLM output for a batch of quote-to-tag assignments."""

    assignments: list[AutoCodeTagAssignment] = Field(
        description="Tag assignment for each quote in the batch"
    )

    @field_validator("assignments", mode="before")
    @classmethod
    def _parse_stringified_json(cls, v: object) -> object:
        """Some LLM providers double-serialize nested arrays as JSON strings."""
        if isinstance(v, str):
            return json.loads(v)
        return v


# ---------------------------------------------------------------------------
# Signal elaboration (serve mode — analysis page)
# ---------------------------------------------------------------------------


class SignalEvidenceFragment(BaseModel):
    """The one actionable, contiguous phrase inside an evidence playback."""

    start: int = Field(ge=0, description="0-based start offset in assertion_text")
    end: int = Field(gt=0, description="Exclusive end offset in assertion_text")
    text: str = Field(
        description=(
            "Exact assertion_text substring from start to end: a small claim about the "
            "product, 5 to 7 words, starting at its behaviour and ending before the outcome"
        )
    )
    rationale: str = Field(
        description="One of: negative_actionable_cause, positive_enabling_cause"
    )


class SignalEvidenceAssertion(BaseModel):
    """One grounded participant playback for a signal-card narrative."""

    text: str = Field(
        description=(
            "Short faithful playback of one participant's evidence, in one or two short "
            "sentences, with no em dash, en dash or spaced hyphen joining clauses"
        )
    )
    source_quote_id: str = Field(
        description="Quote reference supplied in the signal input; do not invent one"
    )
    source_excerpt: str = Field(
        default="",
        description=(
            "Deprecated optional source hint. Provenance is the supplied "
            "source_quote_id; the server derives the stored excerpt from that "
            "canonical quote."
        ),
    )
    intervention_fragment: SignalEvidenceFragment | None = Field(
        default=None,
        description=(
            "One short contiguous actionable product/system mechanism in text. At most "
            "two assertions per signal carry one (the colour budget); null on the others "
            "and on a source with no actionable mechanism."
        ),
    )


class SignalElaborationItem(BaseModel):
    """One elaboration for a single signal card."""

    signal_index: int = Field(
        description="0-based index matching the input signal order"
    )
    signal_name: str = Field(
        description=(
            "2-4 word interpretive name for this signal. "
            "Use the group's analytical vocabulary, not raw quote words."
        )
    )
    pattern: str = Field(
        description="One of: success, gap, tension, recovery"
    )
    elaboration: str = Field(
        description=(
            "Two parts separated by ||, each one or more COMPLETE SENTENCES "
            "ending in a full stop. Before ||: the claim, one sentence that "
            "reads on its own. After ||: the evidence, beginning with a capital "
            "letter. || is a paragraph break, not a syntactic pause — the card "
            "renders the two parts as separate blocks, so do not join them with "
            "an em dash, and do not chain clauses with em dashes inside either "
            "part."
        )
    )
    evidence_assertions: list[SignalEvidenceAssertion] = Field(
        default_factory=list,
        description="Zero to four grounded assertion records, each citing one supplied quote",
    )


class SignalElaborationResult(BaseModel):
    """LLM output for a batch of signal elaborations."""

    elaborations: list[SignalElaborationItem] = Field(
        description="One elaboration per input signal, in order"
    )

    @field_validator("elaborations", mode="before")
    @classmethod
    def _parse_stringified_json(cls, v: object) -> object:
        """Some LLM providers double-serialize nested arrays as JSON strings."""
        if isinstance(v, str):
            return json.loads(v)
        return v


# ---------------------------------------------------------------------------
# Dynamic codebook builder (serve mode — codebook cultivation loop)
# ---------------------------------------------------------------------------


class SynthesizedTagPrompt(BaseModel):
    """LLM output: an inclusion/exclusion prompt inferred from coded exemplars.

    Produced both for the initial synthesis (from the researcher's first few
    coded quotes) and for each refinement pass (folding in accept/reject
    judgements with their reasons).
    """

    summary: str = Field(
        description=(
            "One plain-language sentence naming the shared idea behind the "
            "exemplar quotes — what this code is really about. Researcher-facing."
        )
    )
    definition: str = Field(
        description=(
            "A one-to-two sentence definition of the concept this tag captures, "
            "written in the researcher's analytical vocabulary, not raw quote words."
        )
    )
    apply_when: str = Field(
        description=(
            "Inclusion criteria: when a quote SHOULD get this tag. Concrete and "
            "operational — the signals a reader can check a quote against."
        )
    )
    not_this: str = Field(
        description=(
            "Exclusion criteria: adjacent cases that look similar but should NOT "
            "get this tag, and why. Empty string only if no boundary is yet clear."
        )
    )


class CandidateMatch(BaseModel):
    """LLM verdict on whether one quote matches a single tag's prompt."""

    quote_index: int = Field(description="0-based index of the quote in the batch")
    matches: bool = Field(
        description="True if this quote satisfies the inclusion criteria and is not excluded"
    )
    confidence: float = Field(
        description="Confidence 0.0-1.0 that the quote belongs to this tag",
        ge=0.0,
        le=1.0,
    )
    rationale: str = Field(
        description=(
            "Brief 1-sentence reason, referencing specific words in the quote and "
            "the inclusion/exclusion criteria that decided the verdict"
        )
    )


class CandidateMatchResult(BaseModel):
    """LLM output: per-quote match verdicts for one tag's prompt over a batch."""

    matches: list[CandidateMatch] = Field(
        description="One verdict per quote in the batch, in order"
    )

    @field_validator("matches", mode="before")
    @classmethod
    def _parse_stringified_json(cls, v: object) -> object:
        """Some LLM providers double-serialize nested arrays as JSON strings."""
        if isinstance(v, str):
            return json.loads(v)
        return v


# ---------------------------------------------------------------------------
# Chat lens (serve mode — cited question box)
# ---------------------------------------------------------------------------


class ChatLensClaim(BaseModel):
    """One claim in a chat-lens answer, with its supporting citations.

    The model cites server-constructed integer indices, never quote-id
    strings (design-chat-lens.md §5a Correction 2) — the server maps
    indices back to stable quote ids, so the surface vocabulary stays
    ``claims[].text`` / ``claims[].quote_ids`` / ``unsupported`` (§7).
    """

    text: str = Field(
        description="One finding, stated plainly, standing on its own"
    )
    quote_indices: list[int] = Field(
        default_factory=list,
        description=(
            "The bracketed citation numbers of the quotes that directly "
            "support this claim, copied exactly from the corpus [n] "
            "markers. Cite only numbers that appear in the corpus."
        ),
    )
    citation_exempt: bool = Field(
        default=False,
        description=(
            "True only for connective framing or transition sentences that "
            "assert no finding of their own and so carry no citations. "
            "Any sentence that states something about the participants or "
            "the product is a finding and must cite."
        ),
    )

    @field_validator("quote_indices", mode="before")
    @classmethod
    def _parse_stringified_json(cls, v: object) -> object:
        """Some LLM providers double-serialize nested arrays as JSON strings."""
        if isinstance(v, str):
            return json.loads(v)
        return v


class ChatLensAnswer(BaseModel):
    """LLM output: a cited answer to a researcher's question about their study."""

    claims: list[ChatLensClaim] = Field(
        default_factory=list,
        description=(
            "The findings that answer the question, each cited to corpus "
            "citation numbers. Empty if the corpus does not answer the "
            "question."
        ),
    )
    unsupported: str = Field(
        default="",
        description=(
            "What the question asked that the corpus does not answer, stated "
            "plainly as a fact about the study's coverage. Empty string if "
            "the question is fully answered."
        ),
    )
    abstain_reason: str = Field(
        default="",
        description=(
            "Why the answer is empty or partial, when it is: 'out_of_scope' "
            "(the question is not about this study), 'no_evidence' (in "
            "scope, but no quotes address it), or 'ungroundable' (quotes "
            "seem related but do not actually support an answer). Empty "
            "when the question is answered."
        ),
    )

    @field_validator("claims", mode="before")
    @classmethod
    def _parse_stringified_json(cls, v: object) -> object:
        """Some LLM providers double-serialize nested arrays as JSON strings."""
        if isinstance(v, str):
            return json.loads(v)
        return v


class ChatLensSupportVerdict(BaseModel):
    """One support judgement: does the cited evidence entail the claim?"""

    claim_index: int = Field(
        description="0-based index matching the input claim order"
    )
    supported: bool = Field(
        description=(
            "True if the quoted evidence, on its own, supports the claim as "
            "stated; false if it does not (irrelevant, partial, or "
            "contradicting). Judge only from the quoted evidence."
        )
    )


class ChatLensSupportResult(BaseModel):
    """LLM output: per-claim support verdicts (sentence granularity)."""

    verdicts: list[ChatLensSupportVerdict] = Field(
        default_factory=list,
        description="One verdict per claim, in input order",
    )

    @field_validator("verdicts", mode="before")
    @classmethod
    def _parse_stringified_json(cls, v: object) -> object:
        """Some LLM providers double-serialize nested arrays as JSON strings."""
        if isinstance(v, str):
            return json.loads(v)
        return v


def openai_strict_schema(model: type[BaseModel]) -> dict[str, Any]:
    """A Pydantic JSON schema rewritten for OpenAI Structured Outputs.

    Structured Outputs constrains the model at decode time, so the response is
    *guaranteed* to match the schema. JSON mode — what this path used before —
    only guarantees valid JSON, and matches the schema roughly 80% of the time.
    The remaining 20% arrived here as a ``ValidationError`` that failed the run,
    because there is no repair step: ``model_validate`` is the first and only
    check.

    Strict mode imposes two rules Pydantic's output does not satisfy:

    1. **Every object needs ``additionalProperties: false``.**
    2. **Every property must appear in ``required``.** Pydantic omits any field
       that has a default, which is 17 fields across our models.

    Rule 2 has a wrinkle: forcing a defaulted field to be required means the
    model must emit *something*, and the honest something is ``null``. So those
    fields are also made nullable here, and :func:`drop_nulls` removes them
    again before validation, letting Pydantic apply the default it already has.
    That round trip is why the two functions belong together.

    Safe because a Pydantic field is absent from ``required`` **iff** it has a
    default — so a dropped null always resolves to that default, never to a
    missing value.
    """
    schema = model.model_json_schema()

    def rewrite(node: Any) -> Any:
        if isinstance(node, list):
            return [rewrite(v) for v in node]
        if not isinstance(node, dict):
            return node
        # `default` is not in the keyword subset Structured Outputs accepts, and
        # it is meaningless in a response schema anyway — the model is being
        # asked to emit a value, and defaults are applied here afterwards.
        out = {k: rewrite(v) for k, v in node.items() if k != "default"}
        if "properties" in out:
            props = out["properties"]
            was_required = set(out.get("required", []))
            for name, prop in props.items():
                if name in was_required:
                    continue
                # Defaulted field: strict mode wants it required, so give the
                # model a way to say "nothing here".
                if "anyOf" in prop:
                    if {"type": "null"} not in prop["anyOf"]:
                        prop["anyOf"] = [*prop["anyOf"], {"type": "null"}]
                elif "type" in prop:
                    prop["anyOf"] = [{"type": prop.pop("type")}, {"type": "null"}]
                    for key in ("items", "enum"):
                        if key in prop:
                            prop["anyOf"][0][key] = prop.pop(key)
            out["required"] = list(props)
            out["additionalProperties"] = False
        return out

    # `rewrite` is recursive over arbitrary JSON, so it is typed Any; the
    # top level of a Pydantic schema is always an object.
    return cast("dict[str, Any]", rewrite(schema))


# Keywords Claude's strict tool use refuses with a 400 ("For 'integer' type,
# property 'minimum' is not supported", live on claude-sonnet-5-5, 2 Dec 2026).
# Our models emit only the first three today; the rest are the documented
# numeric, string and array constraints, listed so a new `Field(max_length=…)`
# does not fail every Claude call.
_CLAUDE_STRICT_UNSUPPORTED = frozenset(
    {
        "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf",
        "minLength", "maxLength", "minItems", "maxItems",
    }
)


def anthropic_strict_schema(model: type[BaseModel]) -> dict[str, Any]:
    """:func:`openai_strict_schema`, less the constraints Claude's strict tools refuse.

    Pydantic still enforces every dropped constraint when the reply is
    validated, which is what Anthropic's own SDK helpers do. The walk skips the
    keys of ``properties`` and ``$defs``, which are field and model names, so a
    field called ``minimum`` would survive.
    """

    def strip(node: Any, *, names: bool = False) -> Any:
        if isinstance(node, list):
            return [strip(v) for v in node]
        if not isinstance(node, dict):
            return node
        if names:
            return {k: strip(v) for k, v in node.items()}
        return {
            k: strip(v, names=k in ("properties", "$defs"))
            for k, v in node.items()
            if k not in _CLAUDE_STRICT_UNSUPPORTED
        }

    return cast("dict[str, Any]", strip(openai_strict_schema(model)))


def drop_nulls(data: Any) -> Any:
    """Strip ``null`` values so Pydantic applies its own defaults.

    Companion to :func:`openai_strict_schema` and :func:`anthropic_strict_schema`
    — see the former's docstring for why the nulls are there in the first place.
    """
    if isinstance(data, list):
        return [drop_nulls(v) for v in data]
    if isinstance(data, dict):
        return {k: drop_nulls(v) for k, v in data.items() if v is not None}
    return data


# ---------------------------------------------------------------------------
# Malformed-payload repair — for providers with no decode-time enforcement
# ---------------------------------------------------------------------------


def _as_json(value: Any) -> Any:
    """``json.loads`` a string that looks like JSON; otherwise return it unchanged."""
    if not isinstance(value, str):
        return value
    s = value.strip()
    if not s or s[0] not in "[{":
        return value
    try:
        return json.loads(s)
    except (json.JSONDecodeError, ValueError):
        return value


def repair_candidates(data: Any, model: type[BaseModel]) -> list[tuple[str, Any]]:
    """Plausible re-readings of a payload that failed ``model_validate``.

    Two shapes were observed on ``claude-sonnet-5`` at quote-clustering and
    thematic-grouping (see ``docs/design-llm-live-checking.md``): a field
    arriving as a **JSON string** carrying the whole result re-serialised, and a
    field arriving as a **dict** carrying the expected container inside it. Both
    are one level deep, so this looks exactly one level and no further.

    Every candidate is derived from ``model``'s own declared fields — this is not
    a general "make it parse" pass. A repair that guesses is a repair that hides
    the next genuine break, which is the whole reason it is confined to the
    providers where the API makes no shape guarantee at all.

    Returns ``(what_was_done, candidate)`` pairs, cheapest reading first. The
    caller validates each in turn; nothing here decides anything.
    """
    out: list[tuple[str, Any]] = []
    fields = set(model.model_fields)

    # 1. The whole payload came back re-serialised as one string.
    if isinstance(data, str):
        decoded = _as_json(data)
        if decoded is not data:
            out.append(("whole payload was a JSON string", decoded))
        return out

    if not isinstance(data, dict):
        return out

    # 1b. The whole result nested under a key the model does NOT declare.
    #
    # Measured on claude-sonnet-5 at quote-clustering, 5 Sep 2026: the tool input
    # came back as {"parameters": {"clusters": [...]}} -- the JSON-Schema keyword
    # for a tool's argument object, leaking into the argument object itself. The
    # recorded analysis had named only the str/dict field shapes, so the first
    # version of this repair could not touch it: it iterates the model's own
    # fields, and `parameters` is not one.
    #
    # The guard is structural rather than a list of wrapper names, so a different
    # vendor's leak (`arguments`, `input`, `properties`) is covered too -- but it
    # is narrow: exactly one key, not a field of the model, and an inner object
    # whose keys look like the model's. A wrapper carrying anything else is left
    # alone to fail.
    if len(data) == 1:
        key, inner = next(iter(data.items()))
        inner = _as_json(inner)
        if (
            key not in fields
            and isinstance(inner, dict)
            and fields & set(inner)
            and set(inner) <= fields
        ):
            out.append((f"the whole result was wrapped in a {key!r} envelope", inner))

    for name in model.model_fields:
        if name not in data:
            continue
        value = data[name]

        # 2. The field arrived as a JSON string.
        decoded = _as_json(value)
        if decoded is not value:
            out.append((f"field {name!r} was a JSON string", {**data, name: decoded}))

        # 3. The field arrived as a dict wrapping what was expected.
        if isinstance(decoded, dict):
            # 3a. ...the parent object, nested inside one of its own fields.
            if fields & set(decoded) and set(decoded) <= fields:
                out.append((f"the whole result was nested inside {name!r}", decoded))
            # 3b. ...a dict keyed by the field's own name.
            if name in decoded:
                out.append((f"field {name!r} was wrapped in a dict keyed {name!r}",
                            {**data, name: decoded[name]}))
            # 3c. ...a single-key dict whose value is the container.
            elif len(decoded) == 1:
                only = next(iter(decoded.values()))
                if isinstance(only, list):
                    out.append((f"field {name!r} was wrapped in a single-key dict",
                                {**data, name: only}))

    return out


class Salvage(NamedTuple):
    result: BaseModel
    dropped: int
    total: int
    fields: list[str]  # what was wrong with the dropped items, by field name


def salvage_items(data: Any, model: type[BaseModel]) -> Salvage | None:
    """Keep the list items that validate and leave out the rest.

    Only for a model that names its list in ``salvage_field``. Measured on
    ``mistral-small-latest``, 23 Oct 2026: one quote in thirty arrived without
    ``start_timecode``, the whole reply failed, and the session ended with no
    quotes. Each item is validated alone, inside the rest of the payload, so a
    defect outside the list still fails every item.

    ``fields`` names what was wrong with the dropped items by field name only:
    the values are participant speech. Returns ``None`` when more items fail
    than pass, so the caller raises the original error: a reply that is mostly
    wrong is a bad reply, not one bad quote, and keeping its remnant would mark
    the session complete with a skewed sample (a model that breaks one kind of
    quote loses all of that kind). Majority ceiling decided 23 Oct 2026. The
    session then fails, is shown as failed and is retried; on any-llm the
    schema retry asks once more first.
    """
    field = getattr(model, "salvage_field", None)
    if field is None or not isinstance(data, dict) or not isinstance(data.get(field), list):
        return None
    kept: list[Any] = []
    fields: set[str] = set()
    for item in data[field]:
        try:
            model.model_validate({**data, field: [item]})
        except ValidationError as exc:
            for err in exc.errors():
                # loc is (field, 0, <name>, ...): the item's own path.
                fields.add(".".join(str(p) for p in err["loc"][2:]) or "item")
            continue
        kept.append(item)
    total = len(data[field])
    if not kept or total - len(kept) > len(kept):
        return None
    result = model.model_validate({**data, field: kept})
    result._dropped_items = total - len(kept)  # type: ignore[attr-defined]
    return Salvage(result, total - len(kept), total, sorted(fields))


def dropped_items(result: BaseModel) -> int:
    """How many list items :func:`salvage_items` left out of ``result``."""
    return int(getattr(result, "_dropped_items", 0) or 0)
