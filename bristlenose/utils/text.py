"""Text cleanup utilities: smart quotes, disfluency removal, editorial helpers."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Any

# ``inflect`` costs ~0.84 s to import (measured with ``python -X importtime``
# on 4 Nov 2026) and this module is on every command's import path, so the
# engine is built on first plural rather than at import.
_inflect_engine: Any = None


def _plural_noun(singular: str) -> str:
    global _inflect_engine
    if _inflect_engine is None:
        import inflect

        _inflect_engine = inflect.engine()
    return _inflect_engine.plural_noun(singular)  # type: ignore[no-any-return]


def count_noun(n: int, singular: str, plural: str | None = None) -> str:
    """Format ``1 session`` / ``2 sessions`` / ``0 sessions`` for CLI output.

    Uses ``inflect`` for irregular plurals (child→children, person→people).
    Pass ``plural`` explicitly only when inflect's default disagrees.

    Note: returns ``"0 sessions"`` for ``n == 0`` (matches existing voice).
    Use ``inflect.engine().no()`` directly if you want ``"no sessions"``.
    """
    if n == 1:
        return f"{n} {singular}"
    plural_form = plural if plural is not None else _plural_noun(singular)
    return f"{n} {plural_form}"


def nfc(text: str) -> str:
    """``text`` in Unicode's composed form (NFC), as a tag name is stored.

    macOS file names and text from other apps often spell an accent as a letter plus
    a combining mark ("e" + U+0301) where a keyboard types one character ("\u00e9").
    The two look identical and compare unequal, so a pasted "Café" made a second
    tag beside the typed one (seen 22 Dec 2026).
    """
    return unicodedata.normalize("NFC", text)


def tag_name_key(name: str) -> str:
    """What a tag name is matched by: lower-cased and composed (NFC).

    The one key for every name lookup; the SPA's ``tagNameKey`` in
    ``frontend/src/utils/tagName.ts`` is the same rule. Stored rows are never
    rewritten: an old decomposed name still matches, because the key, not the
    row, is normalised.
    """
    return nfc(name.lower())

# Maximum length for slugified project names in filenames
_MAX_SLUG_LENGTH = 50


def slugify(text: str, max_length: int = _MAX_SLUG_LENGTH) -> str:
    """Convert text to a URL/filename-safe slug.

    - Lowercase
    - Replace spaces and underscores with hyphens
    - Strip accents (café → cafe)
    - Remove all non-alphanumeric chars except hyphens
    - Collapse multiple hyphens
    - Truncate to max_length (default 50)

    Examples:
        "Rockclimbing" → "rockclimbing"
        "Rock Climbing" → "rock-climbing"
        "My Project (2026)" → "my-project-2026"
        "Client: Acme / Phase 1" → "client-acme-phase-1"
    """
    # Normalise unicode and strip accents
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))

    # Lowercase
    text = text.lower()

    # Replace spaces and underscores with hyphens
    text = re.sub(r"[\s_]+", "-", text)

    # Remove anything that's not alphanumeric or hyphen
    text = re.sub(r"[^a-z0-9-]", "", text)

    # Collapse multiple hyphens
    text = re.sub(r"-+", "-", text)

    # Strip leading/trailing hyphens
    text = text.strip("-")

    # Truncate
    if len(text) > max_length:
        text = text[:max_length].rstrip("-")

    return text


# A report filename's slug is cut to this many UTF-8 bytes as well as to
# ``_MAX_SLUG_LENGTH`` code points, so ``bristlenose-<slug>-report.html`` stays
# at 124 bytes: inside Linux's 255, Windows' 255 UTF-16 units and eCryptfs's ~143.
_MAX_PROJECT_SLUG_BYTES = 100

# Kept by the letter-and-mark rule but drawn as nothing, so a filename holding
# one looks like another name and is not: variation selectors (the U+FE0F after
# an emoji above all), the combining grapheme joiner, and the Hangul fillers.
_INVISIBLE_IN_A_NAME = frozenset(
    [chr(c) for c in range(0xFE00, 0xFE10)]
    + [chr(c) for c in range(0xE0100, 0xE01F0)]
    + ["͏", "ᅟ", "ᅠ", "ㅤ", "ﾠ"]
)


def project_slug(
    name: str,
    max_length: int = _MAX_SLUG_LENGTH,
    max_bytes: int = _MAX_PROJECT_SLUG_BYTES,
) -> str:
    """The slug a project name gives its report files. Never empty.

    Unlike ``slugify()``, which keeps only ASCII on purpose (screen-shot
    exports want web-server-friendly names), this keeps letters in any script,
    so a study named in Japanese, Hindi or Danish does not come out empty or
    mangled (``bristlenose--report.html`` for all of them, before 2 Dec 2026).

    A character that maps to ASCII letters or digits gives those (``é`` → ``e``,
    ``ﬁ`` → ``fi``), so a name that slugged to something with ``slugify()``
    slugs the same here, unless it held a letter ``slugify()`` threw away
    (``ø``, ``ß``, any non-Latin letter). Other letters and numbers are kept as
    they are; a combining mark is kept only after a kept non-ASCII character
    (Devanagari and Thai vowel signs); whitespace, ``_`` and ``-`` become a
    hyphen; punctuation, symbols, emoji and format characters (bidi controls,
    zero-width joiners) are dropped. A name with no letter or number left
    gets ``project-`` and six hex digits of its hash, so two such studies
    still get two files.

    Truncation counts code points, so a very long name in a script with
    vowel signs can end on a consonant without its sign. Cosmetic, and
    accepted: the standard library has no grapheme segmenter.

    Examples:
        "Rock Climbing" → "rock-climbing"
        "café" → "cafe"
        "Ærø/Øresund: fase 1" → "ærøøresund-fase-1"
        "日本語の調査" → "日本語の調査"
        "ΟΔΟΣ" → "οδος"
    """
    normal = unicodedata.normalize("NFC", name)
    # Lower the whole string, not each character: Greek capital sigma lowers
    # to the final form only at the end of a word.
    lowered = normal.lower()
    out: list[str] = []
    # A mark belongs to the character just before it in the name: kept only if
    # that character was kept and is not ASCII. Tracking the last *emitted*
    # character instead let the U+FE0F after a dropped emoji stick to a letter.
    mark_may_follow = False
    for c in lowered:
        if c.isspace() or c in "_-":
            out.append("-")
            mark_may_follow = False
            continue
        if c in _INVISIBLE_IN_A_NAME:
            continue
        # The character's ASCII form, made exactly as `slugify()` makes it:
        # lowered after NFKD (`™` → `TM` → `tm`), whitespace and `_` as a
        # hyphen (`¯` decomposes to a space and a mark, so `0¯0` → `0-0`).
        decomposed = "".join(
            d for d in unicodedata.normalize("NFKD", c) if not unicodedata.combining(d)
        ).lower()
        ascii_form = re.sub(r"[^a-z0-9-]", "", re.sub(r"[\s_]+", "-", decomposed))
        category = unicodedata.category(c)[0]
        if ascii_form:
            out.append(ascii_form)
            mark_may_follow = False
        elif category in "LN":
            out.append(c)
            mark_may_follow = True
        elif category == "M" and mark_may_follow:
            out.append(c)
        else:
            mark_may_follow = False
    text = unicodedata.normalize("NFC", "".join(out))
    text = re.sub(r"-+", "-", text).strip("-")
    text = text[:max_length]
    while len(text.encode("utf-8")) > max_bytes:
        text = text[:-1]
    text = text.rstrip("-")
    if text:
        return text
    digest = hashlib.sha256(normal.encode("utf-8")).hexdigest()
    return f"project-{digest[:6]}"


# Characters forbidden in filenames on Windows (NTFS) and macOS (HFS+/APFS).
# Forward/back slashes and null bytes are path separators or terminators.
_UNSAFE_FILENAME_CHARS = re.compile(r'[/\\:\*\?"<>|\x00\r\n]')

# Maximum length for export filenames (leaves room for extension + path prefix)
_MAX_FILENAME_LENGTH = 120


def safe_filename(text: str, max_length: int = _MAX_FILENAME_LENGTH) -> str:
    """Sanitise user-derived text for use as a filename component.

    Unlike ``slugify()``, this preserves spaces, case, and accented characters
    so that exported filenames are human-readable in Finder/Explorer.

    Safety guarantees:
    - No path separators (``/``, ``\\``)
    - No null bytes
    - No Windows-illegal characters (``:``, ``*``, ``?``, ``"``, ``<``, ``>``, ``|``)
    - No ``..`` path traversal sequences
    - No leading/trailing dots or spaces (Windows/macOS gotcha)
    - Truncated to *max_length* (default 120)
    - Returns ``"_"`` if input is empty or reduces to nothing visible (only
      spaces, controls or format characters such as a zero-width space)

    Examples:
        "Sarah" → "Sarah"
        "p1 03m45 Sarah onboarding was confusing" → unchanged
        "../../etc/cron.d/evil" → "etccron.devil"
        'He said "delete everything"' → "He said delete everything"
    """
    # Remove unsafe characters FIRST. Stripping ".." first let a removed
    # separator reassemble it: "a.:.b" lost the ":" and came out "a..b",
    # breaking the guarantee above (found by a property test, 11 Oct 2026).
    text = _UNSAFE_FILENAME_CHARS.sub("", text)

    # Strip path traversal sequences (loop handles reassembly, e.g. "....//")
    while ".." in text:
        text = text.replace("..", "")

    # Collapse multiple spaces (from removed chars)
    text = re.sub(r"  +", " ", text)

    # Strip leading/trailing dots and spaces
    text = text.strip(". ")

    # Truncate
    if len(text) > max_length:
        text = text[:max_length].rstrip(". ")

    # A name of only invisible characters would download as "-report-en.html".
    if not any(unicodedata.category(c)[0] not in "ZC" for c in text):
        return "_"
    return text


def apply_smart_quotes(text: str) -> str:
    """Replace straight double quotes with smart (curly) double quotes.

    Opening: \u201c  Closing: \u201d
    Also handles single quotes: \u2018 \u2019
    """
    # Double quotes
    result = text
    # Opening double quote: after start-of-string, whitespace, or open paren/bracket
    result = re.sub(r'(^|[\s(\[])"', "\\1\u201c", result)
    # Closing double quote: everything else
    result = result.replace('"', "\u201d")

    # Single quotes / apostrophes
    # Apostrophes within words (don't, it's, I'm) — use right single quote
    return re.sub(r"(\w)'(\w)", "\\1\u2019\\2", result)


def wrap_in_smart_quotes(text: str) -> str:
    """Wrap text in smart double quotes, stripping any existing outer quotes."""
    from bristlenose.utils.markdown import LQUOTE, RQUOTE

    text = text.strip()
    # Remove existing outer quotes (straight or smart)
    if (text.startswith('"') and text.endswith('"')) or (
        text.startswith(LQUOTE) and text.endswith(RQUOTE)
    ):
        text = text[1:-1].strip()
    return f"{LQUOTE}{text}{RQUOTE}"


# Filler patterns to remove — replaced with ellipsis
_FILLER_WORDS = re.compile(
    r"\b(?:"
    r"um+|uh+|ah+|er+|hmm+|"
    r"you know|"
    r"sort of|kind of|"
    r"I mean"
    r")\b",
    re.IGNORECASE,
)

# "like" when used as filler (not comparison/simile)
# Heuristic: "like" preceded by a comma or start, and followed by a comma or common filler context
_LIKE_FILLER = re.compile(
    r"(?:^|,)\s*like\s*(?:,|\s)", re.IGNORECASE
)


def remove_disfluencies(text: str) -> str:
    """Remove filler words and replace with ellipsis.

    Handles: um, uh, ah, er, hmm, "you know", "sort of", "kind of", "I mean",
    and "like" when used as filler.

    Returns cleaned text with `...` where fillers were removed.
    """
    result = text

    # Remove filler words, replace with ellipsis marker
    result = _FILLER_WORDS.sub("\u2026", result)

    # Handle filler "like" — only when clearly filler, not comparison
    # Replace ", like," and ", like " patterns
    result = re.sub(r",\s*like\s*,", " \u2026", result, flags=re.IGNORECASE)
    result = re.sub(r",\s*like\s+", " \u2026 ", result, flags=re.IGNORECASE)

    # Clean up multiple consecutive ellipses
    result = re.sub(r"(?:\u2026\s*)+", "... ", result)
    result = re.sub(r"\.\.\.\s*\.\.\.", "...", result)

    # Clean up whitespace
    result = re.sub(r"\s{2,}", " ", result)
    result = result.strip()

    # Don't start or end with ellipsis
    result = re.sub(r"^\.\.\.\s*", "", result)
    return re.sub(r"\s*\.\.\.$", "", result)


def format_editorial_insertion(word: str) -> str:
    """Format a word as an editorial insertion: [word]."""
    return f"[{word}]"


def format_researcher_context(context: str) -> str:
    """Format researcher context prefix: [When asked about X]."""
    context = context.strip()
    if not context.startswith("["):
        context = f"[{context}]"
    return context


def clean_transcript_text(text: str) -> str:
    """Basic cleanup of raw transcript text.

    - Collapse whitespace
    - Strip leading/trailing whitespace
    - Fix common transcription artefacts
    """
    result = text
    result = re.sub(r"\s+", " ", result)
    result = result.strip()
    # Fix double periods
    return re.sub(r"\.{2}(?!\.)", ".", result)
