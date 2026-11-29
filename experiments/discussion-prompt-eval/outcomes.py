"""What a researcher would see: per guide item, which sessions asked it.

From labels alone (no model call), for every arm run on a guided study:
- the ASKED matrix: guide item × session, true when any turn of that session is
  labelled ``planned`` with that item (what the Planned view's dots show);
- ad-libs per section and new-topic turns per session;
- stability within a model (cells its 3 runs disagree on: a flip a user would
  see by re-running) and the difference between models' modal matrices;
- against the synthetic corpus's gold, the cells each run gets wrong.

End-to-end arms (``<study>~<provider><k>`` studies, each provider's own guide
parse, see ``e2e_inputs.py``) are mapped back to the frozen spine's items by
text, so they read in the same terms: a parse item matches a frozen item when
one's text contains the other's or they are ≥0.6 alike (difflib). Frozen items
no parse item matches are "missing from this parse": they can never show as
asked. Items in an ``instruction`` section are counted apart, because the
stage records an instruction section's title only (``stage.py``, record.spine),
so the Planned view shows no items for it.

    .venv/bin/python experiments/discussion-prompt-eval/outcomes.py EVAL_DIR

Writes EVAL_DIR/outcomes.json; prints counts only.
"""

from __future__ import annotations

import argparse
import difflib
import itertools
import json
from collections import Counter
from pathlib import Path

RUNS = ("v100", "v100b", "v100c")
MODELS = ("claude", "chatgpt", "gemini")
GUIDED = ("talismanic", "synthetic-gold", "lefoll", "nn")


def asked(study: dict, spine_items: set[str]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for sid, rec in study.items():
        for lb in rec.get("labels") or []:
            if lb["kind"] == "planned" and lb.get("item_id") in spine_items:
                out.setdefault(lb["item_id"], set()).add(sid)
    return out


def cells(a: dict[str, set[str]], items: list[str], sessions: list[str]) -> set[tuple[str, str]]:
    return {(i, s) for i in items for s in sessions if s in a.get(i, set())}


def kinds(study: dict) -> Counter:
    return Counter(lb["kind"] for rec in study.values() for lb in rec.get("labels") or [])


def adlibs(study: dict) -> Counter:
    return Counter(lb.get("section_id", "") for rec in study.values() for lb in rec.get("labels") or []
                   if lb["kind"] == "adlib")


def norm(s: str) -> str:
    return " ".join(s.lower().replace("’", "'").split())


def match(parse_text: str, frozen: dict[str, str]) -> str | None:
    p = norm(parse_text)
    best, score = None, 0.0
    for fid, ft in frozen.items():
        f = norm(ft)
        r = 1.0 if (p and (p in f or f in p)) else difflib.SequenceMatcher(None, p, f).ratio()
        if r > score:
            best, score = fid, r
    return best if score >= 0.6 else None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("eval_dir")
    ev = Path(ap.parse_args().eval_dir)
    out: dict[str, dict] = {}
    for name in GUIDED:
        p = ev / f"inputs-{name}.json"
        if not p.exists():
            continue
        inp = json.loads(p.read_text(encoding="utf-8"))
        items = [it["id"] for s in inp["spine"] for it in s["items"]]
        sessions = list(inp["sessions"])
        runs = {}
        for m in MODELS:
            for r in RUNS:
                ap_ = ev / f"arm-{m}-{r}.json"
                if ap_.exists():
                    a = json.loads(ap_.read_text(encoding="utf-8"))
                    if name in a["studies"]:
                        runs[(m, r)] = a["studies"][name]
        mats = {mr: cells(asked(st, set(items)), items, sessions) for mr, st in runs.items()}
        res: dict[str, object] = {"items": len(items), "sessions": len(sessions),
                                  "cells": len(items) * len(sessions)}
        per_run = {}
        for (m, r), st in runs.items():
            per_run[f"{m}-{r}"] = {"asked_cells": len(mats[(m, r)]),
                                   "items_never_asked": sum(1 for i in items
                                                            if not any((i, s) in mats[(m, r)] for s in sessions)),
                                   "kinds": dict(kinds(st)), "adlib_by_section": dict(adlibs(st))}
        res["per_run"] = per_run
        modal: dict[str, set] = {}
        for m in MODELS:
            ms = [mats[(m, r)] for r in RUNS if (m, r) in mats]
            if not ms:
                continue
            allc = set().union(*ms)
            modal[m] = {c for c in allc if sum(c in x for x in ms) * 2 > len(ms)}
            flips = [c for c in allc if 0 < sum(c in x for x in ms) < len(ms)]
            res[f"{m}_flips"] = len(flips)
            res[f"{m}_flips_per_session"] = {s: sum(1 for _, ss in flips if ss == s) for s in sessions}
            # The relaxed stability clause (owner, 28 Nov 2026) counts TURNS, not
            # cells: the turns labelled planned with a flipped cell's item in some
            # runs but not all. One such turn usually moves two cells (it leaves
            # one item's dot and joins another's). A turn is "stable" when its
            # kind+item agrees in at least 2 of the model's runs.
            sts = [runs[(m, r)] for r in RUNS if (m, r) in runs]
            flipset = set(flips)
            movers: dict[str, list] = {s: [] for s in sessions}
            for s in sessions:
                labs = [{lb["turn_id"]: (lb["kind"], lb.get("item_id") if lb["kind"] == "planned" else "")
                         for lb in (st.get(s, {}).get("labels") or [])} for st in sts]
                for tid in sorted(set().union(*labs)):
                    vals = [lb.get(tid) for lb in labs]
                    hit = {v[1] for v in vals if v and v[0] == "planned" and (v[1], s) in flipset}
                    if hit and len(set(vals)) > 1:
                        top = Counter(vals).most_common(1)[0][1]
                        movers[s].append({"turn": tid, "labels": [list(v) if v else None for v in vals],
                                          "stable_2_of_3": top * 2 > len(vals)})
            res[f"{m}_flip_turns_per_session"] = {s: len(v) for s, v in movers.items()}
            res[f"{m}_flip_turns"] = {s: v for s, v in movers.items() if v}
            res[f"{m}_runs"] = len(ms)
            res[f"{m}_pairwise_cell_diff"] = [len(a ^ b) for a, b in itertools.combinations(ms, 2)]
        res["modal_pair_diff"] = {f"{x}|{y}": len(modal[x] ^ modal[y])
                                  for x, y in itertools.combinations(modal, 2)}
        if "claude" in modal and "chatgpt" in modal:
            a, b = modal["claude"], modal["chatgpt"]
            res["modal_cells"] = {"claude": len(a), "chatgpt": len(b), "both": len(a & b),
                                  "claude_only": sorted(f"{i}@{s}" for i, s in a - b),
                                  "chatgpt_only": sorted(f"{i}@{s}" for i, s in b - a)}
            res["between_pairwise_cell_diff"] = [len(mats[("claude", r1)] ^ mats[("chatgpt", r2)])
                                                 for r1 in RUNS for r2 in RUNS
                                                 if ("claude", r1) in mats and ("chatgpt", r2) in mats]
        if "gold" in inp:
            g = inp["gold"]
            sess_of = {t["id"]: s for s, ts in inp["sessions"].items() for t in ts}
            gold = {(lb["item_id"], sess_of[t]) for t, lb in g.items()
                    if lb["kind"] == "planned" and lb["item_id"] and t in sess_of}
            res["gold_cells"] = len(gold)
            res["vs_gold"] = {f"{m}-{r}": {"missed": len(gold - x), "extra": len(x - gold)}
                              for (m, r), x in mats.items()}
        # end-to-end arms: each provider's own parse, mapped back to the frozen items
        frozen_text = {it["id"]: it["text"] for s in inp["spine"] for it in s["items"]}
        e2e = {}
        for m in MODELS:
            ap_ = ev / f"arm-{m}-e2e.json"
            if not ap_.exists():
                continue
            arm = json.loads(ap_.read_text(encoding="utf-8"))
            for sname, st in arm["studies"].items():
                if not sname.startswith(name + "~"):
                    continue
                sp = json.loads((ev / f"inputs-{sname}.json").read_text(encoding="utf-8"))["spine"]
                to_frozen = {it["id"]: match(it["text"], frozen_text) for s in sp for it in s["items"]}
                instr_items = {it["id"] for s in sp if s["kind"] == "instruction" for it in s["items"]}
                covered = {v for v in to_frozen.values() if v}
                shown = {v for k, v in to_frozen.items() if v and k not in instr_items}
                a = asked(st, set(to_frozen))
                mapped = {(to_frozen[i], s) for i, ss in a.items() for s in ss if to_frozen.get(i)}
                visible = {(to_frozen[i], s) for i, ss in a.items() for s in ss
                           if to_frozen.get(i) and i not in instr_items}
                ref = modal.get(m, set())
                e2e[sname] = {
                    "model": m, "parse_items": len(to_frozen),
                    "parse_sections": [s["kind"] for s in sp],
                    "frozen_items_missing_from_parse": sorted(set(items) - covered),
                    "frozen_items_in_instruction_sections": sorted(covered - shown),
                    "parse_items_unmatched": sum(1 for v in to_frozen.values() if v is None),
                    "asked_cells_mapped": len(mapped), "asked_cells_visible": len(visible),
                    # None when this model has no run on the frozen spine to compare with
                    "vs_own_frozen_modal": ({"missed": len(ref - mapped), "extra": len(mapped - ref)}
                                            if m in modal else None),
                    "kinds": dict(kinds(st))}
        res["e2e"] = e2e
        # downstream: what consolidate + route made of each run's labels (same provider)
        ds = {}
        for f in sorted(ev.glob("downstream-*.json")):
            d = json.loads(f.read_text(encoding="utf-8"))
            rec = d["studies"].get(name, {}).get("run")
            if rec:
                ds[f.stem.removeprefix("downstream-")] = rec
        if ds:
            def qsec(rec):
                return [q["section"] for q in rec["quotes"]]
            summ = {}
            for k, rec in ds.items():
                secs = Counter(qsec(rec))
                g = [q["gold"] for q in rec["quotes"]]
                summ[k] = {
                    "sections": [(s["id"], s["origin"], sum(len(i["turns"]) for i in s["items"]),
                                  len(s["items"])) for s in rec["sections"]],
                    "emergent_kept": [s["title"] for s in rec["sections"] if s["origin"] == "emergent"],
                    "standalone": len(rec["standalone"]),
                    "quotes_by_section": dict(secs), "unrouted": secs.get(None, 0),
                    "how": dict(Counter(q["how"] for q in rec["quotes"])),
                    "vs_gold_pct": (round(100 * sum(a == b for a, b in zip(qsec(rec), g, strict=True))
                                          / len(g), 1) if any(g) else None),
                    "errors": rec["errors"], "cost_usd": rec["cost_usd"]}
            keys = list(ds)

            def agree(a, b):
                x, y = qsec(ds[a]), qsec(ds[b])
                return round(100 * sum(p == q for p, q in zip(x, y, strict=True)) / len(x), 1)
            pairs = {f"{a}|{b}": agree(a, b) for a, b in itertools.combinations(keys, 2)}
            res["downstream"] = {"runs": summ, "quote_section_agreement": pairs}
        out[name] = res
    (ev / "outcomes.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    for name, r in out.items():
        print(f"\n== {name}: {r['items']} items × {r['sessions']} sessions = {r['cells']} cells")
        for k, v in r["per_run"].items():
            print(f"  {k:15s} asked {v['asked_cells']:3d}  never-asked items {v['items_never_asked']:2d}  kinds {v['kinds']}")
        for m in MODELS:
            if f"{m}_flips" in r:
                print(f"  {m}: cells its runs disagree on {r[f'{m}_flips']} {r[f'{m}_flips_per_session']} "
                      f"(pairwise {r[f'{m}_pairwise_cell_diff']})")
        if "downstream" in r:
            for k, v in r["downstream"]["runs"].items():
                print(f"  downstream {k:20s} emergent {v['emergent_kept']} standalone {v['standalone']} "
                      f"unrouted {v['unrouted']} how {v['how']} vs gold {v['vs_gold_pct']} errors {v['errors']}")
            print("  quote-section agreement: " + ", ".join(f"{k} {v}%" for k, v in
                                                          r["downstream"]["quote_section_agreement"].items()))
        if "modal_cells" in r:
            mc = r["modal_cells"]
            print(f"  modal asked: claude {mc['claude']} chatgpt {mc['chatgpt']} both {mc['both']} | "
                  f"between-run pairwise diffs {r['between_pairwise_cell_diff']} | modal pair diffs {r['modal_pair_diff']}")
        if "vs_gold" in r:
            print(f"  gold cells {r['gold_cells']}: " + ", ".join(f"{k} −{v['missed']}/+{v['extra']}"
                                                              for k, v in r["vs_gold"].items()))
        for k, v in r["e2e"].items():
            print(f"  e2e {k:22s} parse {v['parse_items']} items {v['parse_sections']} | missing "
                  f"{len(v['frozen_items_missing_from_parse'])} in-instruction "
                  f"{len(v['frozen_items_in_instruction_sections'])} | asked mapped {v['asked_cells_mapped']} "
                  f"visible {v['asked_cells_visible']} | vs own frozen modal "
                  + (f"−{v['vs_own_frozen_modal']['missed']}/+{v['vs_own_frozen_modal']['extra']}"
                     if v["vs_own_frozen_modal"] else "n/a (no frozen-spine run)") + f" | kinds {v['kinds']}")


if __name__ == "__main__":
    main()
