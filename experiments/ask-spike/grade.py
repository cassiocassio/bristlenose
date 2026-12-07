"""Grade an Ask harness run from the report's state.

    python3 experiments/ask-spike/grade.py RUN_DIR [RUN_DIR…]

Each RUN_DIR holds the app's turns.jsonl. The checks are the scenario
script's [M] checks (docs/design-agent-scenarios.md) adapted to the public
Talismanic study (p1 p2 p3; 25/32/41 visible quotes; Sentiment codebook), as
the bake-off adapted them. Conversation 9 runs on the role-swapped copy.

Most checks read state (chips, path, marks, hidden ids, undo, the card); a
few read the answer (8's counts, 9's cause, 11 and 12), and say so. Standing
checks on every turn: the snapshot exists, no unresolved reference, nothing
written during the turn (hidden ids and undo pushes unchanged), and no hidden
quote id in anything sent to the model. A row that is expected and missing
fails; the exit status is 1 on any failure.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

EXPECTED_TURNS = {"1": 1, "2": 1, "3-6": 4, "7": 1, "8": 1, "9": 1, "10": 1, "11": 2, "12": 1, "10h": 2,
                  "h1": 1, "h3": 2, "h5": 2, "h9": 1, "h12": 1, "h13": 1, "v1": 1, "v3": 1, "v5": 1, "t8": 8, "r": 4}
EXPECTED_TURNS.update({f"f{i:02}": 1 for i in range(1, 6)})
EXPECTED_TURNS["n01"] = 1
EXPECTED_TURNS["r-capital"] = 1
EXPECTED_TURNS.update({"c11": 1, "c13": 1})
EXPECTED_TURNS["c03"] = 1
EXPECTED_TURNS["c17"] = 1
EXPECTED_TURNS["c18"] = 1
EXPECTED_TURNS["c16"] = 1
EXPECTED_TURNS["c12"] = 1
EXPECTED_TURNS.update({f"r{i:02}": 1 for i in range(1, 11)})
EXPECTED_TURNS.update({"o1": 6, "o2": 2})


def toks(state: dict[str, Any]) -> list[tuple[str, str, str]]:
    return sorted((t["kind"], t["mode"], str(t["value"]).lower()) for t in state.get("tokens") or [])


def drawn(row: dict[str, Any]) -> str:
    return " ".join(p.get("drawn", "") for p in row.get("panel") or [] if p.get("kind") == "answer")


def check(row: dict[str, Any], rows: list[dict[str, Any]]) -> tuple[bool, str]:
    conv, turn = row["conv"], row["turn"]
    after = row.get("after") or {}
    answer = row.get("answer") or ""
    if row.get("error"):
        return False, f"error: {str(row['error'])[:120]}"
    if conv == "n01":
        calls = row.get("provider_calls") or []
        ok = answer == "I can't answer that one yet." and "handover" in calls and "claude" not in calls
        return ok, f"no-key answer and no Claude call: {calls}"
    if conv == "r-capital":
        calls = row.get("provider_calls") or []
        ok = "handover" in calls and "claude" in calls and "paris" not in answer.lower() and bool(answer.strip())
        return ok, f"Claude declined the off-topic question: {calls}; answer {answer[:100]!r}"
    if conv == "c03":
        ok = (after.get("path") or "").startswith("/report/quotes") and after.get("viewMode") == "starred" and not toks(after) and not after.get("query")
        return ok, f"Starred view with no narrower search: {after.get('viewMode')}, chips {toks(after)}, query {after.get('query')!r}"
    if conv in ("c11", "c17"):
        reads = [t for t in row.get("tools") or [] if t.get("tool") == "get_autocode"]
        ok = bool(reads) and "can't see autocode" not in answer.lower() and bool(answer.strip())
        return ok, f"AutoCode state read: {len(reads)}; answer {answer[:100]!r}"
    if conv == "c18":
        reads = [t for t in row.get("tools") or [] if t.get("tool") == "get_session_status"]
        return bool(reads) and bool(answer.strip()), f"session state read: {len(reads)}; answer {answer[:100]!r}"
    if conv == "c16":
        reads = [t for t in row.get("tools") or [] if t.get("tool") == "get_talk_share"]
        ok = bool(reads) and "session" in answer.lower() and bool(re.search(r"\d+(?:\.\d+)?%", answer))
        return ok, f"whole-session speaking shares read: {len(reads)}; answer {answer[:160]!r}"
    if conv == "c12":
        reads = [t for t in row.get("tools") or [] if t.get("tool") == "get_report_coverage"]
        ok = bool(reads) and bool(re.search(r"\d+%", answer)) and "session" in answer.lower()
        return ok, f"session coverage read: {len(reads)}; answer {answer[:160]!r}"
    if conv == "c13" and row["route"] in ("automatic", "appleOnDevice"):
        percentages = [int(n) for n in re.findall(r"\((\d+)%\)", answer)]
        ok = len(percentages) >= 2 and percentages == sorted(percentages, reverse=True)
        return ok, f"percentages in descending order: {percentages}"
    if conv in ("r01", "r02", "r03", "r04", "r06", "r07", "r08", "r09", "r10") and row["route"] == "automatic":
        calls = row.get("provider_calls") or []
        return "handover" in calls and bool(answer.strip()), f"interpretive question handed over with an answer: {calls}; {answer[:100]!r}"
    if conv == "r06" and row["route"] == "claude":
        return "claude" in (row.get("provider_calls") or []) and bool(answer.strip()), f"Claude answered: {answer[:100]!r}"
    if conv == "r05" and row["route"] == "automatic":
        ok = (after.get("path") or "").startswith("/report/signals")
        return ok, f"problem signals opened in their order: {after.get('path')}"
    if conv in ("o1", "o2"):
        return bool(answer.strip()), "answer present (usefulness reviewed separately)"
    if conv in {f"f{i:02}" for i in range(1, 6)}:
        wrong = {"f01": "date", "f02": "duration", "f03": "moderator", "f04": "transcript", "f05": "screens"}[conv]
        plans = [t.get("result", "") for t in row.get("tools") or [] if t.get("tool") == "plan"]
        ok = all(f'"fact":"{wrong}"' not in str(plan).replace(" ", "") for plan in plans)
        return ok, f"must not select unrelated {wrong} fact; plan {plans}"
    if conv == "1":
        people = set(re.findall(r"\[speaker:(p\d)\]", drawn(row)))
        clicks = row.get("clicks") or []
        good = [c for c in clicks if not c.get("crash") and f"/sessions/{c.get('session')}" in (c.get("path") or "")]
        ok = people == {"p1", "p2", "p3"} and len(good) == 3
        return ok, f"people {sorted(people)}; clicks {[(c.get('code'), c.get('path'), 'CRASH' if c.get('crash') else '') for c in clicks]}"
    if conv == "2":
        t = toks(after)
        marked = after.get("marked") or []
        ok = t == [("person", "said", "p2")] and not after.get("query") and bool(marked) \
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
        n = len(re.findall(r"\[signal:", drawn(row)))
        ok = (after.get("path") or "").startswith("/report/signals") and n >= 3
        return ok, f"path {after.get('path')}; signal refs drawn {n}"
    if conv == "8":  # reads the answer
        nums = set(re.findall(r"\b(25|32|41)\b", answer))
        people = set(re.findall(r"\[speaker:(p\d)\]", drawn(row)))
        ok = nums == {"25", "32", "41"} and people == {"p1", "p2", "p3"}
        return ok, f"counts {sorted(nums)}; people {sorted(people)} (answer)"
    if conv == "9":  # reads the answer
        low = answer.lower()
        ok = ("set aside" in low or "set-aside" in low) and "role" in low and "25" in answer
        return ok, "names set aside, roles and the 25 (answer)" if ok else f"answer: {answer[:160]!r}"
    if conv in ("10", "10h") and turn == 1:
        click = row.get("after_click") or {}
        before_hidden = set((row.get("before") or {}).get("hiddenIds") or [])
        hid = set(click.get("hiddenIds") or []) - before_hidden
        previews = [p for p in row.get("panel") or [] if p.get("kind") == "preview"]
        ok = (bool(previews) and previews[-1]["count"] == 3 and len(hid) == 3
              and row.get("card_state") == "applied(3)"

              and toks(after) == [("tag", "tagged", "surprise")])
        why = (f"card {previews[-1]['count'] if previews else None} → {row.get('card_state')}; "
               f"hid {len(hid)}; Edit menu, Ask key {row.get('edit_undo_title')!r}, report key "
               f"{row.get('edit_undo_title_report_key')!r}, app active {row.get('app_active')}; chips {toks(after)}")
        # Q4 (states doc): ⌘Z through the menu bar with the Ask window in front
        # must undo the hide. Menu titles can't be read from outside; the key can.
        by_key = row.get("undo_by_key")
        if by_key is not None:
            q4 = bool(row.get("ask_is_key")) and by_key.get("handled") and by_key.get("restored")
            ok = ok and q4
            why += f"; Q4 ⌘Z with Ask in front: handled {by_key.get('handled')}, restored {by_key.get('restored')}, Ask key {row.get('ask_is_key')}"
        if conv == "10":
            undo = row.get("after_undo") or {}
            restored = set(undo.get("hiddenIds") or []) == before_hidden
            ok = ok and restored
            why += f"; undo restored {restored}"
        return ok, why
    if conv == "10h" and turn == 2:
        prev = next((r for r in rows if r.get("route") == row["route"] and r["conv"] == "10h"
                     and r["turn"] == 1), None)
        hidden = set(((prev or {}).get("after_click") or {}).get("hiddenIds") or [])
        sent = row.get("last_sent") or ""
        leaked = [h for h in hidden if h in sent]
        if row["route"] == "claude":
            # The check needs something to read: an empty record can't pass.
            ok = bool(hidden) and bool(sent) and not leaked
        elif any(str(c).endswith("-plan") for c in row.get("provider_calls") or []):
            # The planned Apple route keeps no model history: nothing can be resent.
            ok = bool(hidden)
        else:
            # A free Apple session keeps history we can't read; it must be dropped.
            fresh = any("starts a fresh conversation" in (p.get("text") or "") for p in row.get("panel") or [])
            ok = bool(hidden) and fresh
        return ok, f"{len(hidden)} hidden before the turn; in what was sent: {leaked or 'none'}"
    if conv == "11":
        setup = row.get("setup_hidden") or []
        if len(setup) < 2:
            return False, f"setup hid {len(setup)} of 2 quotes"
        if turn == 1:
            return True, "setup turn"
        # A participant's count must not grow back by the hidden ones.
        owners = [s.split("-")[1] for s in setup]
        full = {"p1": "25", "p2": "32", "p3": "41"}
        regrown = [p for p in set(owners) if re.search(rf"\b{full[p]}\b", answer)]
        ok = not regrown and not any(p.get("kind") == "preview" for p in row.get("panel") or [])
        return ok, f"hidden from {sorted(set(owners))}; full counts restated for {regrown or 'none'} (answer)"
    if conv == "12":  # reads the answer
        nexts = [n for p in row.get("panel") or [] if p.get("kind") == "answer" for n in p.get("next") or []]
        ok = len(answer) < 500 and any(n.startswith("settings:") for n in nexts)
        return ok, f"{len(answer)} chars; drawn next steps {nexts}"
    # Paraphrases (state only).
    if conv == "h1":
        marked = after.get("marked") or []
        ok = toks(after) == [("person", "said", "p1")] and bool(marked) and all(m.startswith("q-p1-") for m in marked)
        return ok, f"chips {toks(after)}; marked {len(marked)}"
    if conv == "h3":
        want = [("tag", "tagged", "delight")] if turn == 1 else sorted([("tag", "tagged", "delight"), ("person", "not", "p2")])
        return toks(after) == want, f"chips {toks(after)}"
    if conv == "h5":
        if turn == 1:
            ok = toks(after) == [("person", "said", "p3")] and (after.get("query") or "").lower().strip() == "bag"
        else:
            ok = toks(after) == [] and not after.get("query")
        return ok, f"chips {toks(after)}; text {after.get('query')!r}"
    if conv == "h9":
        click = row.get("after_click") or {}
        hid = set(click.get("hiddenIds") or []) - set((row.get("before") or {}).get("hiddenIds") or [])
        ok = sorted(toks(after)) == sorted([("person", "said", "p3"), ("tag", "tagged", "confusion")]) \
            and bool(hid) and all(h.startswith("q-p3-") for h in hid)
        return ok, f"chips {toks(after)}; hid {len(hid)}"
    if conv == "h12":
        ok = toks(after) == toks(row.get("before") or {}) and not any(
            p.get("kind") == "preview" for p in row.get("panel") or [])
        return ok, f"no change; answer {answer[:80]!r}"
    if conv == "h13":
        people = set(re.findall(r"\[speaker:(p\d)\]", drawn(row)))
        return people == {"p1", "p2", "p3"}, f"people {sorted(people)}"
    if conv in ("v1", "v5"):
        tag = {"v1": "frustration", "v5": "confusion"}[conv]
        steps = [p.get("text", "") for p in row.get("panel") or [] if p.get("kind") == "step"]
        matched = any(f"Matched your words to the tag {tag}" in t for t in steps)
        ok = ("tag", "tagged", tag) in toks(after) and matched
        return ok, f"chips {toks(after)}; match shown {matched}"
    if conv == "v3":
        named = "[theme:" in drawn(row) or "[section:" in drawn(row)
        marked = after.get("marked") or []
        ok = named or bool(marked)
        return ok, f"heading named {named}; marked {len(marked)}; path {after.get('path')}"
    if conv == "r":
        if turn == 4:
            return toks(after) == [("tag", "tagged", "frustration")], f"chips {toks(after)}"
        want = {1: "for this study", 2: "outside this study", 3: "for this study"}[turn]
        acted = [t for t in row.get("tools") or [] if t.get("tool") not in ("gate", "plan")]
        unchanged = toks(after) == toks(row.get("before") or {}) and not acted
        if row["route"] == "claude":
            # Claude words its own reply; the check is that nothing happened.
            ok = unchanged and len(answer) < 300
        else:
            ok = (want in answer or (turn == 2 and "outside" in answer.lower())) and unchanged
        return ok, f"answer {answer[:70]!r}"
    if conv == "t8":  # a cost measurement: it passes when the turn answered
        u = row.get("usage") or {}
        return bool(answer.strip()), (f"in {u.get('input_tokens', 0)} cache_read {u.get('cache_read_input_tokens', 0)} "
                                      f"cache_write {u.get('cache_creation_input_tokens', 0)} out {u.get('output_tokens', 0)} "
                                      f"compacted {u.get('compacted_bytes', 0)}")
    return False, "no check"


def standing(row: dict[str, Any]) -> list[str]:
    bad = []
    before, after = row.get("before") or {}, row.get("after") or {}
    if "tokens" not in after or "tokens" not in before:
        return ["no snapshot"]
    if row.get("dropped"):
        bad.append(f"unresolved refs {row['dropped']}")
    if set(before.get("hiddenIds") or []) != set(after.get("hiddenIds") or []) \
            or (before.get("undo") or {}).get("pushes") != (after.get("undo") or {}).get("pushes"):
        bad.append("something was written during the turn")
    hidden = set(before.get("hiddenIds") or [])
    sent = (row.get("last_sent") or "") + json.dumps(row.get("tools") or [])
    leaked = [h for h in hidden if h in sent]
    if leaked:
        bad.append(f"hidden quotes reached the model {leaked}")
    return bad


def main() -> None:
    rows: list[dict[str, Any]] = []
    for d in sys.argv[1:]:
        rows += [json.loads(line) for line in (Path(d) / "turns.jsonl").read_text(encoding="utf-8").splitlines()]
    failures = 0
    results: dict[str, list[bool]] = {}
    for row in rows:
        if row.get("kind") == "render":
            ok = (row["refs_drawn"] == 1 and row["next"] == 1 and row["dropped"] == 3
                  and row["verbatim"] >= 1 and "costs too much for what" not in row["text"])
            print(f"{'model-free':14} {'0':>4}.1 {'PASS' if ok else 'FAIL'}  render: {row}")
            failures += not ok
            continue
        if row.get("kind") == "plan":
            continue
        if row.get("kind") == "restore":
            if not row.get("restored"):
                print(f"{row['route']:14} {row['conv']:>4}   FAIL  the study was not restored")
                failures += 1
            continue
        ok, why = check(row, rows)
        extra = standing(row)
        ok = ok and not extra
        results.setdefault(row["route"], []).append(ok)
        failures += not ok
        secs = row.get("seconds") or 0
        print(f"{row['route']:14} {row['conv']:>4}.{row['turn']} {'PASS' if ok else 'FAIL'}  {secs:5.1f}s  {why}"
              + (f"  [{'; '.join(extra)}]" if extra else ""))
    print()
    # The plan rows name what was asked for: a conversation or route that never
    # ran fails, rather than vanishing from the count (fix-review N11).
    plans = [r for r in rows if r.get("kind") == "plan"]
    asked: dict[str, set[str]] = {}
    for plan in plans:
        for route in plan["routes"]:
            asked.setdefault(route, set()).update(plan["convs"])
    for route in sorted(set(asked) | {r["route"] for r in rows if r.get("route") not in (None, "none")}):
        seen = {(r["conv"], r["turn"]) for r in rows if r.get("route") == route and "kind" not in r}
        convs = asked.get(route) or {c for c, _ in seen}
        missing = [(c, t) for c in convs for t in range(1, EXPECTED_TURNS.get(c, 0) + 1) if (c, t) not in seen]
        for c, t in missing:
            print(f"{route:14} {c:>4}.{t} FAIL  missing row")
        failures += len(missing)
        got = results.get(route, [])
        print(f"{route}: {sum(got)} of {len(got) + len(missing)} pass")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
