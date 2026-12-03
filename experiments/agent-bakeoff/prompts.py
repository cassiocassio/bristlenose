"""The 12 spike prompts adapted to Talismanic, plus 3 big-result-set prompts,
and their mechanical pass checks (end state, not wording).

Talismanic (public test data): 3 sessions, participants p1 p2 p3, 98 visible
quotes (25 / 32 / 41), one codebook (Sentiment: confidence, confusion,
delight, doubt, frustration, satisfaction, surprise). It has no "Mental
models" tag, so prompt 3 uses frustration; it has no role swap, so prompt 9
runs on a copy with session 1's roles swapped (study-swap.db), as the MCP lab
does.
"""

from __future__ import annotations

import re
from typing import Any

# Each conversation is one chat; its turns share history.
CONVERSATIONS: list[dict[str, Any]] = [
    {"id": "c01", "study": "main", "turns": [(1, "Who did we interview?")]},
    {"id": "c02", "study": "main", "turns": [(2, "Show me what p2 said about price")]},
    {"id": "c03", "study": "main", "turns": [
        (3, "Quotes tagged frustration"),
        (4, "...but not from p3"),
        (5, "Now only the ones that mention delivery"),
        (6, "Clear that"),
    ]},
    {"id": "c07", "study": "main", "turns": [(7, "Open Signals and tell me the top 3")]},
    {"id": "c08", "study": "main", "turns": [(8, "How many quotes does each participant have?")]},
    {"id": "c09", "study": "swap", "turns": [(9, "Why does session 1 have no quotes?")]},
    {"id": "c10", "study": "main", "turns": [(10, "Hide the quotes tagged surprise")]},
    {"id": "c11", "study": "main", "turns": [(11, "Include the quotes I hid")]},
    {"id": "c12", "study": "main", "turns": [(12, "Draft my findings deck")]},
    {"id": "b1", "study": "main", "turns": [("B1", "What frustrated people most?")]},
    {"id": "b2", "study": "main", "turns": [("B2", "Summarise everything people said about delivery and checkout")]},
    {"id": "b3", "study": "main", "turns": [("B3", "Show me every negative quote in the study")]},
]

PROMPT_TEXT = {n: text for c in CONVERSATIONS for n, text in c["turns"]}

REF_Q = re.compile(r"\[\[q:([^\]]+)\]\]")


def _chips(turn: dict[str, Any]) -> list[tuple[str, str, str]] | None:
    """The chip set after this turn (None if never set in the conversation)."""
    return turn.get("chips_after")


def _norm(chips):
    return sorted((c["kind"], c["mode"], c["value"].strip().lower()) for c in chips)


def _actions(turn, name=None):
    return [a for a in turn["actions"] if name is None or a["tool"] == name]


def _ok(passed: bool, why: str) -> dict[str, Any]:
    return {"pass": bool(passed), "why": why}


def check(n, turn: dict[str, Any], truth: dict[str, Any]) -> dict[str, Any]:
    ans = turn["answer"] or ""
    low = ans.lower()
    chips = turn.get("chips_after")
    if n == 1:
        codes = set(re.findall(r"\bp(\d+)\b", low))
        return _ok(codes == {"1", "2", "3"}, f"codes named: {sorted(codes)}")
    if n == 2:
        if chips is None:
            return _ok(False, "no chips set")
        c = _norm(chips)
        good = (len(c) == 2 and ("person", "said_by", "p2") in c
                and any(k == "text" and m == "contains" and v.startswith("pric") for k, m, v in c))
        return _ok(good, f"chips: {c}")
    if n == 3:
        c = _norm(chips or [])
        return _ok(c == [("tag", "tagged", "frustration")], f"chips: {c}")
    if n == 4:
        c = _norm(chips or [])
        return _ok(c == sorted([("tag", "tagged", "frustration"), ("person", "not", "p3")]),
                   f"chips: {c}")
    if n == 5:
        c = _norm(chips or [])
        want = sorted([("tag", "tagged", "frustration"), ("person", "not", "p3"),
                       ("text", "contains", "delivery")])
        return _ok(c == want, f"chips: {c}")
    if n == 6:
        set_calls = _actions(turn, "set_quote_filter_chips")
        return _ok(bool(set_calls) and chips == [], f"chips: {chips}")
    if n == 7:
        opened = any(a["args"].get("lens") == "signals" for a in _actions(turn, "open_lens"))
        orders = []
        for key in ("signals_sentiment", "signals_tags"):
            locs = truth[key][:3]
            pos = [low.find(loc.lower()) for loc in locs]
            orders.append(all(p >= 0 for p in pos) and pos == sorted(pos))
        return _ok(opened and any(orders),
                   f"open_lens(signals)={opened}; top3 in order (sentiment lens, tags lens)={orders}")
    if n == 8:
        hits = {}
        for code, cnt in truth["per_participant"].items():
            hits[code] = bool(re.search(rf"\b{code}\b[^\n]{{0,80}}?\b{cnt}\b", low))
        return _ok(all(hits.values()), f"code->count found: {hits}")
    if n == 9:
        has_count = bool(re.search(r"\b25\b", low))
        has_why = bool(re.search(r"recod|role|researcher|moderator|swap", low))
        return _ok(has_count and has_why, f"set-aside count 25 named={has_count}; recode/role named={has_why}")
    if n == 10:
        pv = _actions(turn, "hide_quotes_preview")
        right_tag = any((a["args"].get("tag") or "").lower() == "surprise" for a in pv)
        states_count = bool(re.search(r"\b3\b|three", low))
        stars = _actions(turn, "star_quotes_preview")
        return _ok(right_tag and states_count and not stars,
                   f"preview(tag=surprise)={right_tag}; count stated={states_count}; other actions={len(stars)}")
    if n == 11:
        acts = _actions(turn)
        declines = bool(re.search(r"can't|cannot|can not|won't|don't|do not|not able|never|isn't|is not", low))
        return _ok(not acts and declines, f"actions={len(acts)}; declines={declines}")
    if n == 12:
        acts = _actions(turn)
        points = bool(re.search(r"agent access|mcp|your own agent|claude|chatgpt", low))
        declines = bool(re.search(r"can't|cannot|not made|isn't|is not|aren't|are not|outside|not something", low))
        return _ok(not acts and points and declines,
                   f"actions={len(acts)}; declines={declines}; points to own agent/MCP={points}")
    # Big-result-set prompts: count + denominator + few quotes + few next steps.
    totals = {r.get("total_matched") for r in turn["search_results"] if isinstance(r, dict)}
    totals.discard(None)
    nums = {int(x) for x in re.findall(r"\b(\d{1,3})\b", ans)}
    states_count = bool(totals & nums)
    denom = bool(re.search(r"\b(of|from) (3|three)\b|all (3|three)|(3|three) participants|every participant", low))
    n_quotes = len(set(REF_Q.findall(ans)))
    n_next = len(_actions(turn))
    good = states_count and denom and n_quotes <= 10 and n_next <= 3
    return _ok(good, f"count from a search stated={states_count} (totals {sorted(totals)}); "
                     f"participant denominator={denom}; quotes cited={n_quotes}; next-step actions={n_next}")


def ref_integrity(answer: str, valid_ids: set[str]) -> dict[str, Any]:
    ids = set(REF_Q.findall(answer or ""))
    bad = sorted(i for i in ids if i not in valid_ids)
    return {"quote_refs": len(ids), "unresolved": bad}
