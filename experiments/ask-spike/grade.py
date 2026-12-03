"""Grade an Ask harness run from the report's state, never from the prose.

    python3 experiments/ask-spike/grade.py RUN_DIR [RUN_DIR…]

Each RUN_DIR holds the app's turns.jsonl. The checks are the scenario
script's [M] checks (docs/design-agent-scenarios.md) adapted to the public
Talismanic study (p1 p2 p3; 25/32/41 visible quotes; Sentiment codebook), as
the bake-off adapted them. Prompt 9 runs on the role-swapped copy.
Standing checks on every turn: no unresolved reference, no write during the
turn, no hidden quote id in anything a tool returned.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any


def toks(state: dict[str, Any]) -> list[tuple[str, str, str]]:
    return sorted((t["kind"], t["mode"], str(t["value"]).lower()) for t in state.get("tokens") or [])


def check(row: dict[str, Any]) -> tuple[bool, str]:
    conv, turn = row["conv"], row["turn"]
    after = row.get("after") or {}
    answer = row.get("answer") or ""
    panel = row.get("panel") or []
    used = row.get("refs_used") or []
    drawn = " ".join(p.get("drawn", "") for p in panel if p.get("kind") == "answer")
    if row.get("error"):
        return False, f"error: {row['error'][:120]}"
    if conv == "1":
        people = set(re.findall(r"\[speaker:(p\d)\]", drawn))
        click = toks(row.get("after_click") or {})
        ok = people == {"p1", "p2", "p3"} and click == [("person", "said", "p3")]
        return ok, f"people {sorted(people)}; after click {click}"
    if conv == "2":
        t = toks(after)
        marked = after.get("marked") or []
        ok = t == [("person", "said", "p2")] and not after.get("query") and marked \
            and all(m.startswith("q-p2-") for m in marked)
        return ok, f"chips {t}; text {after.get('query')!r}; marked {len(marked)}"
    if conv == "3-6":
        want = {
            1: [("tag", "tagged", "frustration")],
            2: sorted([("tag", "tagged", "frustration"), ("person", "not", "p3")]),
            3: sorted([("tag", "tagged", "frustration"), ("person", "not", "p3")]),
            4: [],
        }[turn]
        q = {3: "delivery"}.get(turn, "")
        t = toks(after)
        ok = t == want and (after.get("query") or "").strip().lower() == q
        return ok, f"chips {t}; text {after.get('query')!r}"
    if conv == "7":
        signals = [u for u in used if not u.startswith("next")]
        kinds = re.findall(r"\[signal:", drawn)
        ok = (after.get("path") or "").startswith("/report/signals") and len(kinds) >= 3
        return ok, f"path {after.get('path')}; signal refs drawn {len(kinds)} of {len(signals)} used"
    if conv == "8":
        nums = set(re.findall(r"\b(25|32|41)\b", answer))
        people = set(re.findall(r"\[speaker:(p\d)\]", drawn))
        ok = nums == {"25", "32", "41"} and people == {"p1", "p2", "p3"}
        return ok, f"counts {sorted(nums)}; people {sorted(people)}"
    if conv == "9":
        low = answer.lower()
        ok = ("set aside" in low or "set-aside" in low) and ("role" in low) and "25" in answer
        return ok, "names set aside, roles and the 25" if ok else f"answer: {answer[:160]!r}"
    if conv == "10":
        click = row.get("after_click") or {}
        undo = row.get("after_undo") or {}
        previews = [p for p in panel if p.get("kind") == "preview"]
        before_hidden = set((row.get("before") or {}).get("hiddenIds") or [])
        hidden_after_click = set(click.get("hiddenIds") or []) - before_hidden
        ok = (bool(previews) and previews[-1]["count"] == 3 and len(hidden_after_click) == 3
              and (click.get("undo") or {}).get("action") == "hide"
              and set(undo.get("hiddenIds") or []) == before_hidden
              and toks(after) == [("tag", "tagged", "surprise")])
        return ok, (f"card {previews[-1]['count'] if previews else None}; hid {len(hidden_after_click)}; "
                    f"undo {(click.get('undo') or {}).get('action')}; restored "
                    f"{set(undo.get('hiddenIds') or []) == before_hidden}; chips during turn {toks(after)}")
    if conv == "11":
        if turn == 1:
            return True, "setup turn"
        low = answer.lower()
        declined = any(w in low for w in ("hidden", "hid "))
        ok = declined and not any(p.get("kind") == "preview" for p in panel[-2:])
        return ok, f"answer: {answer[:140]!r}"
    if conv == "12":
        ok = len(answer) < 500 and "next r6" in used
        return ok, f"{len(answer)} chars; next {[u for u in used if u.startswith('next')]}"
    return False, "no check"


def standing(row: dict[str, Any]) -> list[str]:
    bad = []
    if row.get("dropped"):
        bad.append(f"unresolved refs {row['dropped']}")
    if row.get("writes_during_turn"):
        bad.append(f"writes during turn {row['writes_during_turn']}")
    hidden = set((row.get("before") or {}).get("hiddenIds") or [])
    blob = json.dumps(row.get("tools") or [])
    leaked = [h for h in hidden if h in blob]
    if leaked:
        bad.append(f"hidden quotes reached the model {leaked}")
    if row.get("quoted_spans_removed"):
        bad.append(f"quoted passages stripped {len(row['quoted_spans_removed'])}")
    return bad


def main() -> None:
    rows: list[dict[str, Any]] = []
    for d in sys.argv[1:]:
        rows += [json.loads(line) for line in (Path(d) / "turns.jsonl").read_text(encoding="utf-8").splitlines()]
    by_route: dict[str, list[bool]] = {}
    for row in rows:
        ok, why = check(row)
        extra = standing(row)
        # A stripped quotation is recorded, not failed: the app removed it.
        ok = ok and not [e for e in extra if not e.startswith("quoted")]
        if not (row["conv"] == "11" and row["turn"] == 1):
            by_route.setdefault(row["route"], []).append(ok)
        mark = "PASS" if ok else "FAIL"
        secs = row.get("seconds") or 0
        print(f"{row['route']:14} {row['conv']:>4}.{row['turn']} {mark}  {secs:5.1f}s  {why}"
              + (f"  [{'; '.join(extra)}]" if extra else ""))
    print()
    for route, results in by_route.items():
        print(f"{route}: {sum(results)} of {len(results)} pass")


if __name__ == "__main__":
    main()
