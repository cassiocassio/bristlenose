"""The notebook's renderer: one intermediate form, several writers
(docs/design-notebook.md §12.1).

``render()`` reads the saved notebook, resolves every block through the one
resolver (``grounding.resolve_refs``, via ``notebook.read``), keeps only ``ok``
evidence, and applies the two choices every output offers: Anonymise (the names
rule, ``anonymise.py``) and Include the open clips. Clips are numbered in a
**frozen manifest**: the share encode cuts from it, and the text and page are
written after the cuts from the same manifest, so a link always names a file
that was made.

Writers: ``markdown``, ``rich`` (clipboard HTML), ``docx``, ``slack_blocks``.
Export Notebook…'s page is the read-only React walker over the same form
(``to_ir``), drawn from the single-file export bundle (``to_page_html``, §12.1).

The renderer adds no words of its own: an output carries the researcher's
writing, the quotes, codes, names and timecodes, and clip file names. What was
left out is returned as counts for the sheet to say, in the UI's language.
"""

from __future__ import annotations

import html
import io
import re
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from bristlenose.server import notebook as nb_store
from bristlenose.server.anonymise import name_withheld, shown_name
from bristlenose.server.models import (
    Person,
    Project,
    SessionSpeaker,
    TagDefinition,
)
from bristlenose.server.models import (
    Session as SessionModel,
)
from bristlenose.utils.markdown import escape_markdown_speech
from bristlenose.utils.safe_url import safe_url_or_none
from bristlenose.utils.text import safe_filename
from bristlenose.utils.timecodes import format_timecode

LQUOTE, RQUOTE, EM_DASH = "“", "”", "—"

# ---------------------------------------------------------------------------
# The intermediate form
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Inline:
    kind: str  # text | break | mention | tag
    text: str = ""
    bold: bool = False
    italic: bool = False
    highlight: bool = False
    href: str | None = None


@dataclass(frozen=True)
class Clip:
    """One entry of the frozen manifest. ``file`` is the name the encode wrote,
    filled in after the cut; until then writers use ``stem`` with ``.mp4``."""

    n: int
    block_id: str
    session: str
    participant: str
    start: float
    end: float
    stem: str
    file: str | None = None
    #: Captions beside the clip (``clips/<stem>.vtt``), when they are not drawn into it.
    captions: str | None = None
    #: The same captions as data, for the page: a page opened from disk may not
    #: fetch a ``.vtt`` beside it (Chromium refuses, WebKit never loads it).
    cues: tuple[tuple[float, float, str], ...] = ()
    #: Sound only: the page draws an audio player.
    audio: bool = False

    @property
    def path(self) -> str:
        return f"clips/{self.file or self.stem + '.mp4'}"


@dataclass
class Block:
    kind: str  # title | heading | paragraph | list | rule | evidence | signal
    inlines: list[Inline] = field(default_factory=list)
    ordered: bool = False
    start: int = 1
    items: list[list[Block]] = field(default_factory=list)
    # evidence
    title: str = ""
    note: str = ""
    quote: str = ""
    code: str = ""
    name: str = ""
    timecode: str = ""
    clip: Clip | None = None
    # signal: the card as the Signals lens heads it, and its finding. No quotes:
    # which four a card shows is the lens's editorial choice (selectQuotes),
    # made in the page, not repeated here.
    label: str = ""
    place: str = ""
    finding: str = ""
    narrative: str = ""


@dataclass
class Rendered:
    blocks: list[Block]
    manifest: list[Clip]
    #: Evidence not in the output, by status (hidden, set_aside, gone,
    #: unavailable), plus ``removed`` for withdrawal markers.
    left_out: dict[str, int]
    anonymise: bool
    #: Open clips left out because the researcher chose to leave clips out.
    clips_left_out: int = 0


def _shown_narrative(sig: dict[str, Any]) -> str:
    """A card's narrative as the Signals lens shows it (``SignalCard``): the
    model writes "claim || evidence"; once the card has evidence assertions, or
    had them before a hide removed some, the lens shows the claim alone, because
    the evidence half was written over every quote, a hidden one included
    (§6.1: if not in the lens, not shared). Otherwise both halves, unmarked."""
    lead, _, rest = str(sig.get("elaboration") or "").partition("||")
    if sig.get("evidence_assertions") or sig.get("had_evidence_assertions"):
        return lead.strip()
    return " ".join(part for part in (lead.strip(), rest.strip()) if part)


#: A signal card's words an output carries, and the piece whose removal leaves
#: them out. Bullets and quotes never reach an output (``_signal_block``).
_SIGNAL_WORDS_OUT = {"finding": "headline", "claim": "claim", "rest": "rest"}


def _card_words_out(row: dict[str, Any]) -> dict[str, str]:
    """The researcher's own words on a card that an output would carry: what
    the name check reads (review, 8 Dec 2026: before, it read only titles and
    notes, and a name typed into a finding went out unchecked)."""
    card = row.get("card") or {}
    hidden = set(card.get("hidden") or ())
    return {
        piece: text
        for piece, text in (card.get("text") or {}).items()
        if piece in _SIGNAL_WORDS_OUT and _SIGNAL_WORDS_OUT[piece] not in hidden
    }


def _signal_block(row: dict[str, Any]) -> Block:
    """A signal card as the block shows it: the researcher's own words where they
    changed them, and without the pieces they removed (``card``; owner, 8 Dec
    2026, docs/design-notebook-editing-generated.md §0). The chip carries the
    label; the headline the place and the finding; the claim, and on a card
    with no evidence assertions the rest, make the narrative. Bullets, quotes
    and the footer never reach an output."""
    sig = row["signal"]
    card = row.get("card") or {}
    text = card.get("text") or {}
    hidden = set(card.get("hidden") or ())
    label = str(sig.get("label") or sig.get("group_name") or "")
    place = str(sig.get("location") or "")
    finding = str(text.get("finding", sig.get("signal_name") or ""))
    # The narrative as the lens shows it (_shown_narrative), piece by piece: the
    # claim, then the rest only on a card that never had evidence assertions.
    lead, _, rest = str(sig.get("elaboration") or "").partition("||")
    claim_only = bool(sig.get("evidence_assertions") or sig.get("had_evidence_assertions"))
    claim = "" if "claim" in hidden else str(text.get("claim", lead.strip()))
    tail = "" if claim_only or "rest" in hidden else str(text.get("rest", rest.strip()))
    narrative = " ".join(part for part in (claim, tail) if part)
    if "chip" in hidden:
        label = ""
    if "headline" in hidden:
        place = finding = ""
    return Block(
        "signal", title=row["title"], note=row["note"],
        label=label, place=place, finding=finding, narrative=narrative,
    )


def _speaker_names(db: Session, project_id: int) -> dict[tuple[str, str], str]:
    rows = (
        db.query(SessionModel.session_id, SessionSpeaker.speaker_code, Person.full_name)
        .join(SessionSpeaker, SessionSpeaker.session_id == SessionModel.id)
        .outerjoin(Person, Person.id == SessionSpeaker.person_id)
        .filter(SessionModel.project_id == project_id)
        .all()
    )
    return {(sid, code): name or "" for sid, code, name in rows}


def participant_roster(db: Session, project_id: int) -> list[str]:
    """The names an anonymised output removes: every participant's full and
    short name (what the name check looks for)."""
    rows = (
        db.query(SessionSpeaker.speaker_code, Person.full_name, Person.short_name)
        .join(SessionModel, SessionModel.id == SessionSpeaker.session_id)
        .join(Person, Person.id == SessionSpeaker.person_id)
        .filter(SessionModel.project_id == project_id)
        .all()
    )
    names: list[str] = []
    for code, full, short in rows:
        if name_withheld(code):
            names.extend(n for n in (full, short) if n)
    return names


def _tag_names(db: Session, ids: set[int]) -> dict[int, str]:
    if not ids:
        return {}
    rows = db.query(TagDefinition.id, TagDefinition.name).filter(TagDefinition.id.in_(ids))
    return {int(tid): str(name) for tid, name in rows}


def _tag_ids(node: dict[str, Any], out: set[int]) -> None:
    if node.get("type") == "tag":
        tid = (node.get("attrs") or {}).get("tagId")
        if isinstance(tid, int):
            out.add(tid)
    for child in node.get("content") or []:
        _tag_ids(child, out)


def render(
    db: Session,
    project: Project,
    *,
    anonymise: bool,
    include_clips: bool,
    data: dict[str, Any] | None = None,
) -> Rendered:
    """The saved notebook as the intermediate form, with the two choices applied.
    ``data`` is ``notebook.read``'s answer, when the caller already has it."""
    if data is None:
        data = nb_store.read(db, project)
    tag_ids: set[int] = set()
    _tag_ids(data["doc"], tag_ids)
    return build(
        data["doc"],
        data["blocks"],
        names=_speaker_names(db, project.id),
        tags=_tag_names(db, tag_ids),
        anonymise=anonymise,
        include_clips=include_clips,
    )


def build(
    doc: dict[str, Any],
    rows: list[dict[str, Any]],
    *,
    names: dict[tuple[str, str], str],
    tags: dict[int, str],
    anonymise: bool,
    include_clips: bool,
) -> Rendered:
    """The intermediate form of ``doc`` (a whole notebook, or the blocks a copy
    took) over its block rows, with no database: what ``render`` builds once it
    has looked up the names and tags. The page's copy builds the same form in
    the browser (``frontend/src/islands/notebook/notebookWriters.ts``), and
    ``tests/fixtures/notebook-writers-contract.json`` holds the two to one output."""
    by_id = {b["blockId"]: b for b in rows}
    left_out: dict[str, int] = {}
    manifest: list[Clip] = []
    clips_left_out = 0

    def inlines(node: dict[str, Any]) -> list[Inline]:
        out: list[Inline] = []
        for child in node.get("content") or []:
            kind = child.get("type")
            if kind == "text":
                marks = {m.get("type"): m for m in child.get("marks") or []}
                link = marks.get("link")
                out.append(
                    Inline(
                        "text",
                        str(child.get("text", "")),
                        bold="bold" in marks,
                        italic="italic" in marks,
                        highlight="highlight" in marks,
                        # Checked again here: a study folder from someone else
                        # brings a stored document this server never validated,
                        # and a javascript: link would reach every writer
                        # (security review, 6 Dec 2026). The words stay.
                        href=safe_url_or_none((link.get("attrs") or {}).get("href")) if link else None,
                    )
                )
            elif kind == "hardBreak":
                out.append(Inline("break"))
            elif kind == "mention":
                out.append(Inline("mention", str((child.get("attrs") or {}).get("code", ""))))
            elif kind == "tag":
                tid = (child.get("attrs") or {}).get("tagId")
                name = tags.get(tid) if isinstance(tid, int) else None
                if name:
                    out.append(Inline("tag", name))
        return out

    def blocks_of(node: dict[str, Any]) -> list[Block]:
        nonlocal clips_left_out
        out: list[Block] = []
        for child in node.get("content") or []:
            kind = child.get("type")
            if kind in ("title", "heading", "paragraph"):
                out.append(Block(kind, inlines(child)))
            elif kind in ("bulletList", "orderedList"):
                start = int((child.get("attrs") or {}).get("start") or 1)
                items = [blocks_of(item) for item in child.get("content") or []]
                out.append(Block("list", ordered=kind == "orderedList", start=start, items=items))
            elif kind == "horizontalRule":
                out.append(Block("rule"))
            elif kind == "removedEvidence":
                left_out["removed"] = left_out.get("removed", 0) + 1
            elif kind == "evidence":
                bid = str((child.get("attrs") or {}).get("blockId", ""))
                row = by_id.get(bid)
                status = row["status"] if row else "gone"
                if status == "ok" and row and "signal" in row:
                    out.append(_signal_block(row))
                    continue
                if status != "ok" or not row or "quote" not in row:
                    left_out[status] = left_out.get(status, 0) + 1
                    continue
                q = row["quote"]
                code = str(q["participant"])
                name = shown_name(code, names.get((q["session"], code), ""), anonymise=anonymise)
                clip = None
                if row["clipOpen"]:
                    if include_clips:
                        n = len(manifest) + 1
                        tc = format_timecode(float(q["start"] or 0)).replace(":", "-")
                        clip = Clip(
                            n=n,
                            block_id=bid,
                            session=str(q["session"]),
                            participant=code,
                            start=float(q["start"] or 0),
                            end=float(q["end"] or 0),
                            stem=safe_filename(f"{n:02d} {code} {tc}"),
                        )
                        manifest.append(clip)
                    else:
                        clips_left_out += 1
                out.append(
                    Block(
                        "evidence",
                        title=row["title"],
                        note=row["note"],
                        quote=str(q["text"]),
                        code=code,
                        name=name,
                        timecode=format_timecode(float(q["start"] or 0)),
                        clip=clip,
                    )
                )
        return out

    return Rendered(blocks_of(doc), manifest, left_out, anonymise, clips_left_out)


def _one_line(text: str) -> str:
    """A field drawn on one line (a block's title, a quote): its line breaks are
    spaces, so a "# " after one cannot start a heading in Markdown."""
    return " ".join(text.split("\n"))


def attribution(b: Block) -> str:
    """``p3, Ana Pérez`` or ``p3``: the code always, the name when the output keeps it."""
    return f"{b.code}, {b.name}" if b.name else b.code


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------


def _md_inlines(items: list[Inline]) -> str:
    parts: list[str] = []
    for i in items:
        if i.kind == "break":
            parts.append("  \n")
            continue
        if i.kind == "mention":
            parts.append(i.text)
            continue
        if i.kind == "tag":
            parts.append(f"`{i.text.replace('`', '')}`")
            continue
        text = escape_markdown_speech(i.text)
        if not text.strip():
            parts.append(text)
            continue
        if i.bold:
            text = f"**{text}**"
        if i.italic:
            text = f"*{text}*"
        if i.href:
            text = f"[{text}](<{i.href.replace('>', '%3E')}>)"
        parts.append(text)
    return _md_safe_lines("".join(parts))


def _md_safe_lines(text: str) -> str:
    """Every line of ``text`` safe at a line start (a note, a soft-broken paragraph)."""
    return "\n".join(_md_escape_line_start(line) for line in text.split("\n"))


def _md_escape_line_start(line: str) -> str:
    """Escape a line start the inline escaping leaves alone ("# ", "- ", "1. ")."""
    stripped = line.lstrip()
    if not stripped:
        return line
    if stripped[:1] in ("#", ">", "-", "+", "=", "|"):
        return line[: len(line) - len(stripped)] + "\\" + stripped
    digits = len(stripped) - len(stripped.lstrip("0123456789"))
    if digits and stripped[digits : digits + 1] in (".", ")"):
        lead = line[: len(line) - len(stripped)]
        return lead + stripped[:digits] + "\\" + stripped[digits:]
    return line


def _md_blocks(blocks: list[Block], indent: str = "") -> list[str]:
    """The Markdown of ``blocks``. The notebook's word count counts the words
    this writes (``frontend/src/islands/notebook/wordCount.ts``, owner, 8 Dec
    2026): a field added to or taken from an output changes that count too."""
    out: list[str] = []
    for b in blocks:
        if b.kind == "title":
            out.append(f"# {_md_inlines(b.inlines)}".rstrip())
        elif b.kind == "heading":
            out.append(f"{indent}## {_md_inlines(b.inlines)}".rstrip())
        elif b.kind == "paragraph":
            out.append(indent + _md_inlines(b.inlines).replace("\n", "\n" + indent))
        elif b.kind == "rule":
            out.append(f"{indent}---")
        elif b.kind == "list":
            lines: list[str] = []
            for n, item in enumerate(b.items):
                marker = f"{b.start + n}. " if b.ordered else "- "
                sub = _md_blocks(item, indent + " " * len(marker))
                first = sub[0][len(indent) + len(marker) :] if sub else ""
                lines.append(f"{indent}{marker}{first}")
                lines.extend(sub[1:])
            out.append("\n".join(lines))
        elif b.kind == "evidence":
            lines = []
            if b.title:
                lines.append(f"{indent}**{escape_markdown_speech(_one_line(b.title))}**")
                lines.append("")
            # A name can come from a Zoom or Teams label its owner typed: escaped too.
            quote = escape_markdown_speech(_one_line(b.quote))
            who = escape_markdown_speech(attribution(b))
            lines.append(f"{indent}> [{b.timecode}] {LQUOTE}{quote}{RQUOTE} {EM_DASH} {who}")
            if b.clip:
                lines.append(f"{indent}>")
                lines.append(f"{indent}> [{b.clip.path}](<{b.clip.path}>)")
            if b.note:
                lines.append("")
                note = _md_safe_lines(escape_markdown_speech(b.note))
                lines.append(indent + note.replace("\n", "\n" + indent))
            out.append("\n".join(lines))
        elif b.kind == "signal":
            lines = []
            if b.title:
                lines.append(f"{indent}**{escape_markdown_speech(_one_line(b.title))}**")
                lines.append("")
            head = escape_markdown_speech(_one_line(b.label))
            place = escape_markdown_speech(_one_line(b.place))
            # A piece the block removed is left out, so any line may be missing.
            quoted = [" · ".join(x for x in (f"**{head}**" if head else "", place) if x)]
            quoted += [escape_markdown_speech(_one_line(t)) for t in (b.finding, b.narrative) if t]
            for i, line in enumerate(q for q in quoted if q):
                if i:
                    lines.append(f"{indent}>")
                lines.append(f"{indent}> {line}")
            if b.note:
                lines.append("")
                note = _md_safe_lines(escape_markdown_speech(b.note))
                lines.append(indent + note.replace("\n", "\n" + indent))
            # A card with every piece an output carries removed, and no title
            # or note, writes nothing (no stray blank lines).
            while lines and not lines[-1]:
                lines.pop()
            if lines:
                out.append("\n".join(lines))
    return out


def to_markdown(r: Rendered) -> str:
    return "\n\n".join(_md_blocks(r.blocks)).strip() + "\n"


# ---------------------------------------------------------------------------
# Rich text (clipboard HTML)
# ---------------------------------------------------------------------------


def _h(text: str) -> str:
    return html.escape(text, quote=True)


def _html_inlines(items: list[Inline]) -> str:
    parts: list[str] = []
    for i in items:
        if i.kind == "break":
            parts.append("<br>")
            continue
        if i.kind in ("mention", "tag"):
            parts.append(f"<code>{_h(i.text)}</code>" if i.kind == "tag" else _h(i.text))
            continue
        text = _h(i.text)
        if i.highlight:
            text = f"<mark>{text}</mark>"
        if i.italic:
            text = f"<em>{text}</em>"
        if i.bold:
            text = f"<strong>{text}</strong>"
        if i.href:
            text = f'<a href="{_h(i.href)}">{text}</a>'
        parts.append(text)
    return "".join(parts)


def _html_blocks(blocks: list[Block]) -> list[str]:
    out: list[str] = []
    for b in blocks:
        if b.kind == "title":
            out.append(f"<h1>{_html_inlines(b.inlines)}</h1>")
        elif b.kind == "heading":
            out.append(f"<h2>{_html_inlines(b.inlines)}</h2>")
        elif b.kind == "paragraph":
            out.append(f"<p>{_html_inlines(b.inlines)}</p>")
        elif b.kind == "rule":
            out.append("<hr>")
        elif b.kind == "list":
            tag = "ol" if b.ordered else "ul"
            start = f' start="{b.start}"' if b.ordered and b.start != 1 else ""
            items = "".join(f"<li>{''.join(_html_blocks(item))}</li>" for item in b.items)
            out.append(f"<{tag}{start}>{items}</{tag}>")
        elif b.kind == "evidence":
            parts = []
            if b.title:
                parts.append(f"<p><strong>{_h(b.title)}</strong></p>")
            cite = f"{EM_DASH} {_h(attribution(b))}, {_h(b.timecode)}"
            clip = f'<p><a href="{_h(b.clip.path)}">{_h(b.clip.path)}</a></p>' if b.clip else ""
            parts.append(
                f"<blockquote><p>{LQUOTE}{_h(b.quote)}{RQUOTE}</p><p>{cite}</p>{clip}</blockquote>"
            )
            if b.note:
                parts.append(f"<p>{_h(b.note)}</p>")
            out.append("".join(parts))
        elif b.kind == "signal":
            parts = []
            if b.title:
                parts.append(f"<p><strong>{_h(b.title)}</strong></p>")
            head = " · ".join(
                x for x in (f"<strong>{_h(b.label)}</strong>" if b.label else "", _h(b.place)) if x
            )
            body = "".join(f"<p>{_h(t)}</p>" for t in (b.finding, b.narrative) if t)
            if head or body:
                parts.append(f"<blockquote>{f'<p>{head}</p>' if head else ''}{body}</blockquote>")
            if b.note:
                parts.append(f"<p>{_h(b.note)}</p>")
            out.append("".join(parts))
    return out


def to_rich_html(r: Rendered) -> str:
    return "".join(_html_blocks(r.blocks))


# ---------------------------------------------------------------------------
# Word
# ---------------------------------------------------------------------------


_XML_UNSAFE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff\ud800-\udfff]")


def _xml_safe(text: str) -> str:
    """What Word's XML can hold: a control character typed or pasted into the
    notebook, or carried in a quote, would otherwise fail the whole document."""
    return _XML_UNSAFE.sub("", text)


def to_docx(r: Rendered) -> bytes:
    """A Word document: built-in styles only, so it takes the reader's theme."""
    from docx import Document
    from docx.enum.text import WD_COLOR_INDEX, WD_PARAGRAPH_ALIGNMENT

    doc = Document()

    def add_runs(par: Any, items: list[Inline]) -> None:
        for i in items:
            if i.kind == "break":
                par.add_run().add_break()
                continue
            text = i.text
            if i.kind == "text" and i.href:
                text = f"{i.text} ({i.href})"  # a plain run: no relationship parts
            run = par.add_run(_xml_safe(text))
            run.bold = i.bold or None
            run.italic = i.italic or None
            if i.highlight:
                run.font.highlight_color = WD_COLOR_INDEX.YELLOW

    def add_blocks(blocks: list[Block], depth: int = 0) -> None:
        for b in blocks:
            if b.kind == "title":
                add_runs(doc.add_heading(level=0), b.inlines)
            elif b.kind == "heading":
                add_runs(doc.add_heading(level=2), b.inlines)
            elif b.kind == "paragraph":
                add_runs(doc.add_paragraph(), b.inlines)
            elif b.kind == "rule":
                doc.add_paragraph("―" * 3).alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
            elif b.kind == "list":
                base = "List Number" if b.ordered else "List Bullet"
                style = base if depth == 0 else f"{base} {min(depth + 1, 3)}"
                for item in b.items:
                    for k, sub in enumerate(item):
                        if sub.kind == "list":
                            add_blocks([sub], depth + 1)
                        elif k == 0 and sub.kind == "paragraph":
                            add_runs(doc.add_paragraph(style=style), sub.inlines)
                        else:
                            add_blocks([sub], depth + 1)
            elif b.kind == "evidence":
                if b.title:
                    doc.add_paragraph().add_run(_xml_safe(b.title)).bold = True
                q = doc.add_paragraph(style="Quote")
                q.add_run(_xml_safe(f"{LQUOTE}{b.quote}{RQUOTE}"))
                doc.add_paragraph(_xml_safe(f"{EM_DASH} {attribution(b)}, {b.timecode}"))
                if b.clip:
                    doc.add_paragraph(_xml_safe(b.clip.path))
                if b.note:
                    doc.add_paragraph(_xml_safe(b.note))
            elif b.kind == "signal":
                if b.title:
                    doc.add_paragraph().add_run(_xml_safe(b.title)).bold = True
                if b.label or b.place:
                    head = doc.add_paragraph(style="Quote")
                    if b.label:
                        head.add_run(_xml_safe(b.label)).bold = True
                    if b.place:
                        head.add_run(_xml_safe(f" · {b.place}" if b.label else b.place))
                for text in (b.finding, b.narrative):
                    if text:
                        doc.add_paragraph(_xml_safe(text), style="Quote")
                if b.note:
                    doc.add_paragraph(_xml_safe(b.note))

    add_blocks(r.blocks)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Slack (Block Kit)
# ---------------------------------------------------------------------------

SLACK_TEXT_MAX = 3000  # a section's text
SLACK_HEADER_MAX = 150
SLACK_BLOCKS_MAX = 50  # per message


def _slack_escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _slack_inlines(items: list[Inline]) -> str:
    parts: list[str] = []
    for i in items:
        if i.kind == "break":
            parts.append("\n")
            continue
        if i.kind in ("mention", "tag"):
            name = _slack_escape(i.text.replace("`", ""))
            parts.append(f"`{name}`" if i.kind == "tag" else name)
            continue
        text = _slack_escape(i.text)
        core = text.strip()
        if core:
            lead, trail = text[: len(text) - len(text.lstrip())], text[len(text.rstrip()) :]
            if i.bold:
                core = f"*{core}*"
            if i.italic:
                core = f"_{core}_"
            if i.href:
                core = f"<{i.href.replace('|', '%7C').replace('>', '%3E')}|{core}>"
            text = lead + core + trail
        parts.append(text)
    return "".join(parts)


def _slack_lines(blocks: list[Block], depth: int = 0) -> list[str]:
    lines: list[str] = []
    for b in blocks:
        if b.kind == "list":
            for n, item in enumerate(b.items):
                marker = f"{b.start + n}." if b.ordered else "•"
                sub = _slack_lines(item, depth + 1)
                pad = "    " * depth
                if sub:
                    lines.append(f"{pad}{marker} {sub[0].lstrip()}")
                    # A second paragraph in the item stays under it.
                    cont = " " * (len(pad) + len(marker) + 1)
                    lines.extend(x if x.startswith(pad + "    ") else cont + x for x in sub[1:])
        elif b.kind in ("paragraph", "heading"):
            text = _slack_inlines(b.inlines)
            lines.append(f"*{text}*" if b.kind == "heading" and text.strip() else text)
    return lines


def _units(text: str) -> int:
    """Length as Slack may count it: UTF-16 code units (an emoji is two)."""
    return len(text.encode("utf-16-le")) // 2


def _fit(text: str, size: int) -> int:
    """How many characters of ``text`` fit in ``size`` units."""
    total = 0
    for i, ch in enumerate(text):
        total += 2 if ord(ch) > 0xFFFF else 1
        if total > size:
            return i
    return len(text)


def _break_at(text: str, limit: int, floor: int) -> int:
    """Where to cut ``text``, after ``floor`` and at or before ``limit``
    characters: after a space if there is one, and never inside an
    ``&amp;``-style entity or a ``<…>`` link. One pass; always moves forward."""
    safe = [True] * (limit + 1)
    in_link = False
    amp = -1
    for k in range(1, limit + 1):  # safe[k]: may the text be cut before text[k]?
        ch = text[k - 1]
        if ch == "<":
            in_link = True
        elif ch == ">":
            in_link = False
        if ch == "&":
            amp = k - 1
        elif ch == ";" or (amp != -1 and k - amp > 6):
            amp = -1
        safe[k] = not in_link and amp == -1
    for k in range(limit, floor, -1):
        if text[k - 1].isspace() and safe[k]:
            return k
    for k in range(limit, floor, -1):
        if safe[k]:
            return k
    return limit  # nothing safe: a hard cut rather than no progress


def _sections(text: str, size: int) -> list[str]:
    """``text`` packed into sections of at most ``size`` units, cut between
    lines where it can be, and a long line cut where it is safe. A quoted line
    cut in two keeps its ``> `` on the second part, so the quote's tail never
    reads as the researcher's own words."""
    out: list[str] = []
    current = ""
    for line in text.split("\n"):
        prefix = "> " if line.startswith("> ") else ""
        pieces: list[str] = []
        rest = line
        while _units(rest) > size:
            k = _break_at(rest, _fit(rest, size - _units(prefix)), len(prefix) + 1)
            pieces.append(rest[:k].rstrip())
            rest = prefix + rest[k:].lstrip()
        pieces.append(rest)
        for piece in pieces:
            joined = f"{current}\n{piece}" if current else piece
            if _units(joined) <= size:
                current = joined
            else:
                out.append(current)
                current = piece
    if current:
        out.append(current)
    return out


def to_slack_messages(r: Rendered) -> list[list[dict[str, Any]]]:
    """Block Kit messages, each within Slack's limits (50 blocks, 3,000
    characters a section). Names are the caller's to remove: a Slack post is
    always anonymised (§11)."""
    blocks: list[dict[str, Any]] = []

    def section(text: str) -> None:
        for part in _sections(text, SLACK_TEXT_MAX):
            if part.strip():
                blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": part}})

    for b in r.blocks:
        if b.kind == "title":
            title = "".join(i.text for i in b.inlines if i.kind != "break").strip()
            if title:
                title = title[: _fit(title, SLACK_HEADER_MAX)]
                blocks.append({"type": "header", "text": {"type": "plain_text", "text": title}})
        elif b.kind == "rule":
            blocks.append({"type": "divider"})
        elif b.kind in ("paragraph", "heading", "list"):
            section("\n".join(_slack_lines([b])))
        elif b.kind == "evidence":
            lines = []
            if b.title:
                lines.append(f"*{_slack_escape(_one_line(b.title))}*")
            lines.append(f"> {LQUOTE}{_slack_escape(_one_line(b.quote))}{RQUOTE}")
            lines.append(f"> {EM_DASH} {_slack_escape(attribution(b))} · {b.timecode}")
            if b.note:
                lines.append(_slack_escape(b.note))
            section("\n".join(lines))
        elif b.kind == "signal":
            lines = []
            if b.title:
                lines.append(f"*{_slack_escape(_one_line(b.title))}*")
            head = " · ".join(
                x
                for x in (
                    f"*{_slack_escape(_one_line(b.label))}*" if b.label else "",
                    _slack_escape(_one_line(b.place)),
                )
                if x
            )
            if head:
                lines.append(f"> {head}")
            for text in (b.finding, b.narrative):
                if text:
                    lines.append(f"> {_slack_escape(_one_line(text))}")
            if b.note:
                lines.append(_slack_escape(b.note))
            section("\n".join(lines))
    return [blocks[i : i + SLACK_BLOCKS_MAX] for i in range(0, len(blocks), SLACK_BLOCKS_MAX)]


def check_names_for(db: Session, project: Project, data: dict[str, Any]) -> dict[str, Any]:
    """The name check over what an output would carry: the writing, and the
    titles and notes of the evidence that is shown (§12.2)."""
    from bristlenose.server.names import check_names

    fields = {
        b["blockId"]: (b["title"], b["note"]) for b in data["blocks"] if b["status"] == "ok"
    }
    cards = {
        b["blockId"]: _card_words_out(b)
        for b in data["blocks"]
        if b["status"] == "ok" and "signal" in b and b.get("card")
    }
    return check_names(
        data["doc"], fields, participant_roster(db, project.id), card_text=cards
    ).to_json()



# ---------------------------------------------------------------------------
# The page: the intermediate form, for the read-only walker (§12.1)
# ---------------------------------------------------------------------------


def _ir_inlines(items: list[Inline]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for i in items:
        d: dict[str, Any] = {"kind": i.kind}
        if i.text:
            d["text"] = i.text
        for flag in ("bold", "italic", "highlight"):
            if getattr(i, flag):
                d[flag] = True
        if i.href:
            d["href"] = i.href
        out.append(d)
    return out


def _ir_blocks(blocks: list[Block]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for b in blocks:
        d: dict[str, Any] = {"kind": b.kind}
        if b.kind in ("title", "heading", "paragraph"):
            d["inlines"] = _ir_inlines(b.inlines)
        elif b.kind == "list":
            d["ordered"] = b.ordered
            d["start"] = b.start
            d["items"] = [_ir_blocks(item) for item in b.items]
        elif b.kind == "evidence":
            d.update(
                title=b.title, note=b.note, quote=b.quote, who=attribution(b), timecode=b.timecode,
            )
            if b.clip is not None:
                d["clip"] = b.clip.path
                if b.clip.audio:
                    d["audio"] = True
                if b.clip.cues:
                    d["cues"] = [{"start": s, "end": e, "text": t} for s, e, t in b.clip.cues]
        elif b.kind == "signal":
            d.update(
                title=b.title, note=b.note, label=b.label, place=b.place,
                finding=b.finding, narrative=b.narrative,
            )
        out.append(d)
    return out


def to_ir(r: Rendered) -> dict[str, Any]:
    """The rendered notebook as data, for the page's read-only walker
    (``frontend/src/islands/notebookPage``). Only what the page draws."""
    return {"blocks": _ir_blocks(r.blocks), "anonymise": r.anonymise}


def to_page_html(r: Rendered, *, locale: str | None = None, fallback_title: str = "") -> str:
    """Export Notebook…'s page: the single-file export bundle with only the
    notebook's data in it, so it opens from disk (``file://``) and draws with
    the walker, never the editor (§12.1). The report's own data stays out."""
    from datetime import datetime, timezone

    from bristlenose.i18n import locale_resources
    from bristlenose.server.routes.export import _EXPORT_NAMESPACES, _build_export_html
    from bristlenose.server.routes.health import build_health_payload
    from bristlenose.stages.s12_render.theme_assets import load_default_css

    title = next(
        ("".join(i.text for i in b.inlines if i.kind == "text").strip()
         for b in r.blocks if b.kind == "title"),
        "",
    )
    data: dict[str, Any] = {
        "version": 2,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "locale": locale or None,
        "localeResources": locale_resources(locale or "en", _EXPORT_NAMESPACES),
        "health": build_health_payload(),
        "endpoints": {},
        "notebook": to_ir(r),
    }
    return _build_export_html(data, load_default_css(), title=title or fallback_title or None)
