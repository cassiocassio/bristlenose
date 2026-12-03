"""Validate a notebook document against ``bristlenose/data/notebook-schema.json``.

The document is the editor's (ProseMirror/TipTap) JSON. Every write is checked
here before it is stored, so the database never holds a node, mark or attribute
the schema does not name, and never holds HTML (docs/design-notebook.md §5).
Size and depth are checked while walking, before any work proportional to a
hostile document's size is done twice.

What this module does not do: decide whether a block id, a speaker code or a tag
id belongs to this project. It returns them, and ``bristlenose.server.notebook``
checks them against the database.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from importlib.resources import files
from typing import Any

from bristlenose.utils.safe_url import is_safe_url

_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
# A speaker's identity code (p3, m2, o1), an unidentified slot (m?, o?), and the
# letter an unidentified slot can carry (speaker_slots.unidentified_code).
_SPEAKER_CODE_RE = re.compile(r"^[pmo](?:[0-9]{1,4}|\?)[a-z]?$")


class NotebookInvalidError(ValueError):
    """The document breaks the schema. ``path`` says where, for the 422."""

    def __init__(self, path: str, message: str) -> None:
        super().__init__(f"{path}: {message}")
        self.path = path
        self.message = message


@dataclass
class Validated:
    """A document that passed, and what in it the caller must check further."""

    doc: dict[str, Any]
    block_ids: list[str] = field(default_factory=list)
    mention_codes: set[str] = field(default_factory=set)
    tag_ids: set[int] = field(default_factory=set)


@lru_cache(maxsize=1)
def schema() -> dict[str, Any]:
    """The schema file, read once."""
    raw = files("bristlenose.data").joinpath("notebook-schema.json").read_text(encoding="utf-8")
    data: dict[str, Any] = json.loads(raw)
    return data


def schema_version() -> int:
    return int(schema()["version"])


def limits() -> dict[str, int]:
    return {k: int(v) for k, v in schema()["limits"].items()}


def empty_doc() -> dict[str, Any]:
    """A notebook with nothing written: an empty title."""
    return {"type": "doc", "content": [{"type": "title"}]}


def validate(doc: Any, *, raw_size: int | None = None) -> Validated:
    """Check ``doc`` and return it with the ids it names.

    ``raw_size`` is the request body's length in bytes when known, so an
    oversized document is refused before it is walked.
    """
    lim = limits()
    if raw_size is not None and raw_size > lim["doc_bytes"]:
        raise NotebookInvalidError("$", "document too large")
    if not isinstance(doc, dict) or doc.get("type") != "doc":
        raise NotebookInvalidError("$", "not a document")
    walker = _Walker(lim)
    walker.node(doc, "$", depth=0, allowed={"doc"})
    content = doc.get("content")
    if not isinstance(content, list) or not content or content[0].get("type") != "title":
        raise NotebookInvalidError("$.content[0]", "the first node must be the title")
    if any(isinstance(n, dict) and n.get("type") == "title" for n in content[1:]):
        raise NotebookInvalidError("$.content", "only the first node may be the title")
    return Validated(doc, walker.block_ids, walker.mention_codes, walker.tag_ids)


class _Walker:
    def __init__(self, lim: dict[str, int]) -> None:
        self.lim = lim
        self.nodes = 0
        self.block_ids: list[str] = []
        self.mention_codes: set[str] = set()
        self.tag_ids: set[int] = set()
        s = schema()
        self.node_specs: dict[str, Any] = s["nodes"]
        self.inline_specs: dict[str, Any] = s["inline_nodes"]
        self.mark_specs: dict[str, Any] = s["marks"]
        self.block_nodes: set[str] = set(s["block_nodes"])
        self.list_content: set[str] = set(s["list_content"])

    def _count(self, path: str) -> None:
        self.nodes += 1
        if self.nodes > self.lim["nodes"]:
            raise NotebookInvalidError(path, "too many nodes")

    def node(self, n: Any, path: str, *, depth: int, allowed: set[str]) -> None:
        if depth > self.lim["depth"]:
            raise NotebookInvalidError(path, "nested too deep")
        if not isinstance(n, dict):
            raise NotebookInvalidError(path, "not a node")
        t = n.get("type")
        if t not in allowed or t not in self.node_specs:
            raise NotebookInvalidError(path, f"node {t!r} not allowed here")
        self._count(path)
        spec = self.node_specs[t]
        _only_keys(n, {"type", "attrs", "content"}, path)
        self._attrs(n.get("attrs"), spec.get("attrs", {}), path)
        if t == "evidence":
            block_id = n["attrs"]["blockId"]
            self.block_ids.append(block_id)
            if len(self.block_ids) > self.lim["evidence"]:
                raise NotebookInvalidError(path, "too many evidence blocks")
        content = n.get("content")
        if spec.get("atom"):
            if content not in (None, []):
                raise NotebookInvalidError(path, f"{t} has no content")
            return
        if spec.get("inline"):
            self._inline(content, f"{path}.content")
            return
        if content is None:
            content = []
        if not isinstance(content, list):
            raise NotebookInvalidError(path, "content must be a list")
        rules = spec.get("content", [])
        if t == "doc":
            for i, child in enumerate(content):
                kids = {"title"} if i == 0 else self.block_nodes
                self.node(child, f"{path}.content[{i}]", depth=depth + 1, allowed=kids)
            return
        if not content and any(r.endswith("+") for r in rules):
            raise NotebookInvalidError(path, f"{t} must not be empty")
        kids = self.list_content if t == "listItem" else {"listItem"}
        for i, child in enumerate(content):
            self.node(child, f"{path}.content[{i}]", depth=depth + 1, allowed=kids)

    def _inline(self, content: Any, path: str) -> None:
        if content is None:
            return
        if not isinstance(content, list):
            raise NotebookInvalidError(path, "content must be a list")
        for i, n in enumerate(content):
            p = f"{path}[{i}]"
            if not isinstance(n, dict):
                raise NotebookInvalidError(p, "not a node")
            t = n.get("type")
            if t not in self.inline_specs:
                raise NotebookInvalidError(p, f"inline node {t!r} not allowed")
            self._count(p)
            _only_keys(n, {"type", "attrs", "text", "marks"}, p)
            self._attrs(n.get("attrs"), self.inline_specs[t].get("attrs", {}), p)
            if t == "text":
                text = n.get("text")
                if not isinstance(text, str) or not text:
                    raise NotebookInvalidError(p, "text must be a non-empty string")
                if len(text) > self.lim["text_chars"]:
                    raise NotebookInvalidError(p, "text too long")
                if any(0xD800 <= ord(c) <= 0xDFFF for c in text):
                    raise NotebookInvalidError(p, "text holds a lone surrogate")
                self._marks(n.get("marks"), p)
            elif "text" in n or "marks" in n:
                raise NotebookInvalidError(p, f"{t} carries no text or marks")
            if t == "mention":
                self.mention_codes.add(n["attrs"]["code"])
            elif t == "tag":
                self.tag_ids.add(n["attrs"]["tagId"])

    def _marks(self, marks: Any, path: str) -> None:
        if marks is None:
            return
        if not isinstance(marks, list):
            raise NotebookInvalidError(path, "marks must be a list")
        seen: set[str] = set()
        for i, m in enumerate(marks):
            p = f"{path}.marks[{i}]"
            if not isinstance(m, dict) or m.get("type") not in self.mark_specs:
                raise NotebookInvalidError(p, "mark not allowed")
            if m["type"] in seen:
                raise NotebookInvalidError(p, "mark repeated")
            seen.add(m["type"])
            _only_keys(m, {"type", "attrs"}, p)
            self._attrs(m.get("attrs"), self.mark_specs[m["type"]].get("attrs", {}), p)

    def _attrs(self, attrs: Any, spec: dict[str, Any], path: str) -> None:
        if attrs is None:
            attrs = {}
        if not isinstance(attrs, dict):
            raise NotebookInvalidError(path, "attrs must be an object")
        unknown = set(attrs) - set(spec)
        if unknown:
            raise NotebookInvalidError(path, f"unknown attribute {sorted(unknown)[0]!r}")
        for name, rule in spec.items():
            if name not in attrs:
                if rule.get("optional"):
                    continue
                raise NotebookInvalidError(path, f"missing attribute {name!r}")
            _check_value(attrs[name], rule, f"{path}.attrs.{name}")


def _only_keys(obj: dict[str, Any], allowed: set[str], path: str) -> None:
    extra = set(obj) - allowed
    if extra:
        raise NotebookInvalidError(path, f"unknown key {sorted(extra)[0]!r}")


def _check_value(value: Any, rule: dict[str, Any], path: str) -> None:
    if "enum" in rule:
        # Exact type too: 2.0 and True compare equal to 2 and 1.
        if not any(type(value) is type(v) and value == v for v in rule["enum"]):
            raise NotebookInvalidError(path, "value not allowed")
        return
    kind = rule.get("type")
    if kind == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            raise NotebookInvalidError(path, "must be an integer")
        if value < rule.get("min", -(2**63)) or value > rule.get("max", 2**63):
            raise NotebookInvalidError(path, "out of range")
    elif kind == "uuid":
        if not isinstance(value, str) or not _UUID_RE.fullmatch(value):
            raise NotebookInvalidError(path, "must be a block id")
    elif kind == "speaker_code":
        if not isinstance(value, str) or not _SPEAKER_CODE_RE.fullmatch(value):
            raise NotebookInvalidError(path, "must be a speaker code")
    elif kind == "url":
        # Stored only as it would be normalised: a link that safe_url would have
        # to clean (a newline, a quote mark) is refused, never stored raw for a
        # Markdown or Slack writer to trip over later.
        if (
            not isinstance(value, str)
            or len(value) > 2048
            or has_lone_surrogate(value)
            or not is_safe_url(value)
            or any(c in value for c in "\"'<>\\ \t\r\n")
        ):
            raise NotebookInvalidError(path, "link not allowed")
    else:  # pragma: no cover - a schema file naming a type this module lacks
        raise NotebookInvalidError(path, f"schema names unknown type {kind!r}")


def evidence_nodes_removed(doc: dict[str, Any], block_ids: set[str]) -> tuple[dict[str, Any], int]:
    """``doc`` without the evidence nodes whose block ids are in ``block_ids``.

    Used by the consent purge and by a removal from another lens: a filter over
    the JSON by block id, needing no understanding of the prose. Returns the new
    document and how many nodes were removed.
    """
    removed = 0

    def walk(node: dict[str, Any]) -> dict[str, Any]:
        nonlocal removed
        content = node.get("content")
        if not isinstance(content, list):
            return node
        kept = []
        for child in content:
            if (
                isinstance(child, dict)
                and child.get("type") == "evidence"
                and (child.get("attrs") or {}).get("blockId") in block_ids
            ):
                removed += 1
                continue
            kept.append(walk(child) if isinstance(child, dict) else child)
        return {**node, "content": kept}

    return walk(doc), removed


def evidence_nodes_replaced_by_marker(
    doc: dict[str, Any], block_ids: set[str]
) -> tuple[dict[str, Any], int]:
    """``doc`` with each named evidence node swapped for a ``removedEvidence``
    marker, in place, so the researcher can see where withdrawn evidence was
    until they dismiss the notice (docs/design-notebook.md §6.2). The marker
    carries nothing: no id, no code, no time."""
    replaced = 0
    content = []
    for node in doc.get("content") or []:
        if (
            isinstance(node, dict)
            and node.get("type") == "evidence"
            and (node.get("attrs") or {}).get("blockId") in block_ids
        ):
            content.append({"type": "removedEvidence"})
            replaced += 1
        else:
            content.append(node)
    return {**doc, "content": content}, replaced


def markers_removed(doc: dict[str, Any]) -> dict[str, Any]:
    """``doc`` without its ``removedEvidence`` markers (the notice dismissed)."""
    content = [
        n for n in doc.get("content") or []
        if not (isinstance(n, dict) and n.get("type") == "removedEvidence")
    ]
    return {**doc, "content": content}


def has_lone_surrogate(value: str) -> bool:
    """A lone UTF-16 surrogate, which JSON can carry and UTF-8 cannot store."""
    return any(0xD800 <= ord(c) <= 0xDFFF for c in value)


def evidence_appended(doc: dict[str, Any], block_id: str) -> dict[str, Any]:
    """``doc`` with an evidence node for ``block_id`` added at the end."""
    content = list(doc.get("content") or [{"type": "title"}])
    content.append({"type": "evidence", "attrs": {"blockId": block_id}})
    return {**doc, "content": content}
