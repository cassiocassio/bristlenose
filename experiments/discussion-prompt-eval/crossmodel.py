"""Cross-model agreement with no privileged yardstick (d-crossmodel, 28 Nov 2026).

Every model is a rater; none is the reference. For each study and field it
reports agreement WITHIN each model (its own repeat runs, the noise a user
gets) and BETWEEN models (every run of one against every run of the other),
the gap between them with an equivalence margin, each model's modal label over
its runs, majority of three as a description (not truth), accuracy against the
synthetic corpus's hand-labelled gold, missing/invalid labels, and every
between-model disagreement on the modal labels sorted by type.

    .venv/bin/python experiments/discussion-prompt-eval/crossmodel.py EVAL_DIR \
        [--models claude,chatgpt,gemini]

Arms are found by name: ``<model>-v100``, ``<model>-v100b``, ``<model>-v100c``.
Writes EVAL_DIR/crossmodel.json (private: the disagreement list carries turn
ids, never turn text, but it sits with the inputs) and prints numbers only.

Fields:
- ``kind``: over every turn sent; a missing label is its own value ("∅").
- ``item``: only turns where BOTH raters said ``planned``; is it the same item?
- ``section``: only turns where both said ``adlib``; the same section?
- ``role``: over every turn sent.

CIs resample turns within sessions (stratified), so they treat turns as
independent, which they are not: read them as optimistic. Each session's own
value and their macro average are reported beside them, and for a study of six
sessions or more, a kappa CI that resamples whole sessions (``kappa_ci_cluster``).
"""

from __future__ import annotations

import argparse
import itertools
import json
import random
from collections import Counter
from pathlib import Path

MISSING = "∅"
GUIDED = ("talismanic", "synthetic-gold", "lefoll", "nn")
RUNS = ("v100", "v100b", "v100c")
B = 2000
MARGIN = 0.10  # equivalence margin on kappa: between within MARGIN of within
SEED = 20261128


def kappa(a: list[str], b: list[str]) -> float | None:
    n = len(a)
    if not n:
        return None
    po = sum(x == y for x, y in zip(a, b, strict=True)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb.get(k, 0) for k in ca) / (n * n)
    if pe == 1:
        return 1.0 if po == 1 else 0.0
    return (po - pe) / (1 - pe)


def lab(rec: dict | None, tid: str) -> dict | None:
    if not rec:
        return None
    for lb in rec.get("labels") or []:
        if lb["turn_id"] == tid:
            return lb
    return None


def key(lb: dict | None) -> tuple[str, str, str]:
    """(kind, target, role); target = item for planned, section for adlib, else ""."""
    if lb is None:
        return (MISSING, "", MISSING)
    k = lb["kind"]
    t = lb.get("item_id", "") if k == "planned" else lb.get("section_id", "") if k == "adlib" else ""
    return (k, t or "", lb.get("role", "core"))


def section_of(k: tuple[str, str, str]) -> str:
    kind, t, _ = k
    if kind == "planned":
        return t.split(".")[0]
    return t if kind == "adlib" else ""


def pair_values(x: list[tuple], y: list[tuple], field: str) -> tuple[list[str], list[str]]:
    """The two columns compared for *field*, restricted as the docstring says."""
    pairs: list[tuple[str, str]] = []
    for p, q in zip(x, y, strict=True):
        if field == "kind":
            pairs.append((p[0], q[0]))
        elif field == "role":
            pairs.append((p[2], q[2]))
        elif (field == "item" and p[0] == q[0] == "planned") or (field == "section" and p[0] == q[0] == "adlib"):
            pairs.append((p[1], q[1]))
    return [a for a, _ in pairs], [b for _, b in pairs]


def agree_stats(cols: list[list[tuple]], pairs: list[tuple[int, int]], field: str,
                idx: list[int] | None = None) -> tuple[float | None, float | None, int]:
    """Mean pairwise percent and kappa over *pairs* of rater columns, on rows *idx*."""
    pcts, ks, ns = [], [], []
    for i, j in pairs:
        x = cols[i] if idx is None else [cols[i][r] for r in idx]
        y = cols[j] if idx is None else [cols[j][r] for r in idx]
        a, b = pair_values(x, y, field)
        if not a:
            continue
        pcts.append(100 * sum(p == q for p, q in zip(a, b, strict=True)) / len(a))
        k = kappa(a, b)
        if k is not None:
            ks.append(k)
        ns.append(len(a))
    if not pcts:
        return None, None, 0
    return sum(pcts) / len(pcts), (sum(ks) / len(ks) if ks else None), round(sum(ns) / len(ns))


def boot(cols, pairs, field, strata, rng, stat="pct"):
    """Percentile CI of the mean pairwise stat, resampling rows within each session."""
    vals = []
    for _ in range(B):
        idx = [r for rows in strata for r in (rng.choice(rows) for _ in rows)]
        p, k, _ = agree_stats(cols, pairs, field, idx)
        v = p if stat == "pct" else k
        if v is not None:
            vals.append(v)
    if len(vals) < B / 2:
        return None
    vals.sort()
    return [round(vals[int(0.025 * len(vals))], 3), round(vals[int(0.975 * len(vals)) - 1], 3)]


def boot_cluster(cols, pairs, field, strata, rng, stat="pct"):
    """Percentile CI resampling whole SESSIONS (turns within a session are not
    independent). Only meaningful with several sessions; reported at six or more."""
    vals = []
    for _ in range(B):
        idx = [r for rows in (rng.choice(strata) for _ in strata) for r in rows]
        p, k, _ = agree_stats(cols, pairs, field, idx)
        v = p if stat == "pct" else k
        if v is not None:
            vals.append(v)
    if len(vals) < B / 2:
        return None
    vals.sort()
    return [round(vals[int(0.025 * len(vals))], 3), round(vals[int(0.975 * len(vals)) - 1], 3)]


def boot_gap(cols, within_a, within_b, between, field, strata, rng):
    """CI of kappa(between) − mean(kappa(within A), kappa(within B)), same resamples."""
    vals = []
    for _ in range(B):
        idx = [r for rows in strata for r in (rng.choice(rows) for _ in rows)]
        _, kb, _ = agree_stats(cols, between, field, idx)
        _, ka, _ = agree_stats(cols, within_a, field, idx)
        _, kc, _ = agree_stats(cols, within_b, field, idx)
        if None not in (kb, ka, kc):
            vals.append(kb - (ka + kc) / 2)
    if len(vals) < B / 2:
        return None
    vals.sort()
    return [round(vals[int(0.025 * len(vals))], 3), round(vals[int(0.975 * len(vals)) - 1], 3)]


def modal(keys: list[tuple]) -> tuple:
    """The model's stable answer over its runs; a three-way tie keeps the first run's."""
    c = Counter(keys)
    top = c.most_common()
    if len(top) > 1 and top[0][1] == top[1][1]:
        return keys[0]
    return top[0][0]


def dis_type(p: tuple, q: tuple) -> str:
    """What kind of disagreement two (kind, target, role) labels are."""
    (kp, tp, rp), (kq, tq, rq) = p, q
    if MISSING in (kp, kq):
        return "no label"
    if kp == kq and tp == tq:
        return "role only" if rp != rq else "same"
    s = {kp, kq}
    if kp == kq == "planned":
        return "other item, same section" if section_of(p) == section_of(q) else "other item, other section"
    if kp == kq == "adlib":
        return "ad-lib, other section"
    if s == {"planned", "adlib"}:
        return ("planned vs ad-lib, same section" if section_of(p) == section_of(q)
                else "planned vs ad-lib, other section")
    if "new" in s and s & {"planned", "adlib"}:
        return "guide vs new topic"
    if "instruction" in s and s & {"planned", "adlib", "new"}:
        return "instruction vs question"
    if "chat" in s and s & {"planned", "adlib", "new"}:
        return "chat vs question"
    if s == {"instruction", "chat"}:
        return "instruction vs chat"
    return "other"


def invalid(lb: dict | None, items: set[str], sections: set[str]) -> bool:
    if lb is None:
        return True
    k = lb["kind"]
    return ((k == "planned" and lb.get("item_id") not in items)
            or (k == "adlib" and lb.get("section_id") not in sections))


def analyse_study(name: str, inp: dict, arms: dict[str, dict[str, dict]], models: list[str]) -> dict:
    sessions = list(inp["sessions"].items())
    tids = [t["id"] for _, ts in sessions for t in ts]
    sess_of = [sid for sid, ts in sessions for _ in ts]
    items = {it["id"] for s in inp["spine"] for it in s["items"]}
    secs = {s["id"] for s in inp["spine"]}
    raters: list[tuple[str, str]] = [(m, r) for m in models for r in RUNS if r in arms.get(m, {})
                                     and name in arms[m][r]["studies"]]
    cols = [[key(lab(arms[m][r]["studies"][name].get(sess_of[i]), t)) for i, t in enumerate(tids)]
            for m, r in raters]
    strata = [[i for i, s in enumerate(sess_of) if s == sid] for sid, _ in sessions]
    rng = random.Random(SEED)
    idx_of = {m: [k for k, (mm, _) in enumerate(raters) if mm == m] for m in models}
    fields = ("kind", "item", "section", "role")
    out: dict[str, object] = {"n_turns": len(tids), "raters": [f"{m}-{r}" for m, r in raters]}

    # format compliance per run
    comp = {}
    for k, (m, r) in enumerate(raters):
        recs = arms[m][r]["studies"][name]
        miss = sum(cols[k][i][0] == MISSING for i in range(len(tids)))
        bad = sum(invalid(lab(recs.get(sess_of[i]), t), items, secs) and cols[k][i][0] != MISSING
                  for i, t in enumerate(tids))
        comp[f"{m}-{r}"] = {"missing": miss, "invalid_id": bad,
                            "failed_sessions": sum(1 for v in recs.values() if v.get("error"))}
    out["compliance"] = comp

    def block(pairs, field):
        p, k, n = agree_stats(cols, pairs, field)
        per = {}
        for sid, rows in zip([s for s, _ in sessions], strata, strict=True):
            sp, sk, sn = agree_stats(cols, pairs, field, rows)
            per[sid] = {"pct": None if sp is None else round(sp, 1),
                        "kappa": None if sk is None else round(sk, 3), "n": sn}
        macro = [v["pct"] for v in per.values() if v["pct"] is not None]
        cluster = (boot_cluster(cols, pairs, field, strata, rng, "kappa")
                   if len(strata) >= 6 and k is not None else None)
        return {"kappa_ci_cluster": cluster, "pct": None if p is None else round(p, 1), "kappa": None if k is None else round(k, 3),
                "n": n, "pct_ci": boot(cols, pairs, field, strata, rng, "pct") if p is not None else None,
                "kappa_ci": boot(cols, pairs, field, strata, rng, "kappa") if k is not None else None,
                "per_session": per, "macro_pct": round(sum(macro) / len(macro), 1) if macro else None}

    within = {m: list(itertools.combinations(idx_of[m], 2)) for m in models}
    out["within"] = {m: {f: block(within[m], f) for f in fields} for m in models if len(idx_of[m]) >= 2}
    out["between"] = {}
    for a, b in itertools.combinations(models, 2):
        if not idx_of[a] or not idx_of[b]:
            continue
        pairs = [(i, j) for i in idx_of[a] for j in idx_of[b]]
        res = {f: block(pairs, f) for f in fields}
        for f in ("kind", "role"):  # equivalence on kappa, both raters' noise as the baseline
            if len(idx_of[a]) >= 2 and len(idx_of[b]) >= 2:
                ci = boot_gap(cols, within[a], within[b], pairs, f, strata, rng)
                _, kb, _ = agree_stats(cols, pairs, f)
                _, ka, _ = agree_stats(cols, within[a], f)
                _, kc, _ = agree_stats(cols, within[b], f)
                gap = None if None in (kb, ka, kc) else round(kb - (ka + kc) / 2, 3)
                verdict = ("can't tell" if ci is None else
                           "converge" if ci[0] >= -MARGIN and ci[1] <= MARGIN else
                           "differ" if ci[1] < -MARGIN else "can't tell")
                res[f]["gap_kappa"], res[f]["gap_ci"], res[f]["equivalence"] = gap, ci, verdict
        out["between"][f"{a}|{b}"] = res

    # modal labels per model and modal-vs-modal agreement
    modal_cols = {m: [modal([cols[k][i] for k in idx_of[m]]) for i in range(len(tids))]
                  for m in models if idx_of[m]}
    mm = list(modal_cols)
    mcols = [modal_cols[m] for m in mm]
    # block() reads `cols` from this scope at call time: point it at the modal columns
    saved = cols
    cols = mcols  # noqa: F841
    out["modal_between"] = {}
    for (i, a), (j, b) in itertools.combinations(enumerate(mm), 2):
        out["modal_between"][f"{a}|{b}"] = {f: block([(i, j)], f) for f in fields}
    cols = saved

    # majority of three (descriptive) and who is the outlier on a 2–1 split
    if len(mm) >= 3:
        split = Counter()
        for i in range(len(tids)):
            ks = [modal_cols[m][i][:2] for m in mm]  # kind + target
            c = Counter(ks)
            if len(c) == 1:
                split["all agree"] += 1
            elif len(c) == 3:
                split["all differ"] += 1
            else:
                odd = next(m for m, k in zip(mm, ks, strict=True) if c[k] == 1)
                split[f"{odd} alone"] += 1
        out["majority_split"] = dict(split)

    # disagreements on modal labels, typed, per model pair (turn ids only)
    dis = []
    for i, t in enumerate(tids):
        row = {m: modal_cols[m][i] for m in mm}
        types = {f"{a}|{b}": dis_type(row[a], row[b]) for a, b in itertools.combinations(mm, 2)}
        if any(v != "same" for v in types.values()):
            dis.append({"turn": t, "labels": {m: list(v) for m, v in row.items()}, "types": types,
                        "run_labels": {f"{m}-{r}": list(cols[k][i]) for k, (m, r) in enumerate(raters)}})
    out["disagreements"] = dis
    out["types"] = {p: dict(Counter(d["types"][p] for d in dis if d["types"][p] != "same"))
                    for p in (f"{a}|{b}" for a, b in itertools.combinations(mm, 2))}

    # gold (synthetic corpus only): accuracy per run and for the modal label
    if "gold" in inp:
        g = inp["gold"]

        def acc(col):
            n_k = sum(1 for i, t in enumerate(tids) if t in g)
            ok_k = sum(1 for i, t in enumerate(tids) if t in g and col[i][0] == g[t]["kind"])
            tgt = [(i, t) for i, t in enumerate(tids) if t in g and g[t]["kind"] in ("planned", "adlib")]
            ok_t = sum(1 for i, t in tgt if col[i][0] == g[t]["kind"] and col[i][1] ==
                       (g[t]["item_id"] if g[t]["kind"] == "planned" else g[t]["section_id"]))
            gk = [g[t]["kind"] for t in tids if t in g]
            ck = [col[i][0] for i, t in enumerate(tids) if t in g]
            return {"kind_pct": round(100 * ok_k / n_k, 1), "kind_kappa": round(kappa(gk, ck) or 0, 3),
                    "target_pct": round(100 * ok_t / len(tgt), 1) if tgt else None,
                    "n_kind": n_k, "n_target": len(tgt)}
        out["gold"] = {f"{m}-{r}": acc(cols[k]) for k, (m, r) in enumerate(raters)}
        out["gold_modal"] = {m: acc(modal_cols[m]) for m in mm}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("eval_dir")
    ap.add_argument("--models", default="claude,chatgpt,gemini")
    args = ap.parse_args()
    ev = Path(args.eval_dir)
    models = args.models.split(",")
    arms: dict[str, dict[str, dict]] = {}
    for m in models:
        for r in RUNS:
            p = ev / f"arm-{m}-{r}.json"
            if p.exists():
                arms.setdefault(m, {})[r] = json.loads(p.read_text(encoding="utf-8"))
    models = [m for m in models if m in arms]
    inputs = {p.stem.removeprefix("inputs-"): json.loads(p.read_text(encoding="utf-8"))
              for p in ev.glob("inputs-*.json") if p.stem != "inputs-manifest"}
    res = {}
    for name, inp in inputs.items():
        if not any(name in a["studies"] for runs in arms.values() for a in runs.values()):
            continue
        res[name] = analyse_study(name, inp, arms, models)
    (ev / "crossmodel.json").write_text(json.dumps(res, indent=1), encoding="utf-8")

    def f(b):
        if not b or b["pct"] is None:
            return "–"
        ci = b.get("kappa_ci")
        return (f"{b['pct']:5.1f}% κ{b['kappa'] if b['kappa'] is not None else float('nan'):.2f}"
                f"{f' [{ci[0]:.2f},{ci[1]:.2f}]' if ci else ''} n{b['n']}")
    for name, r in res.items():
        tag = "GUIDED (headline)" if name in GUIDED else "no guide (exploratory)"
        print(f"\n== {name} · {r['n_turns']} turns · {tag}")
        for m, w in r["within"].items():
            print(f"  within {m:8s} kind {f(w['kind'])} | item {f(w['item'])} | role {f(w['role'])}")
        for p, w in r["between"].items():
            print(f"  between {p:15s} kind {f(w['kind'])} gap {w['kind'].get('gap_kappa')} "
                  f"{w['kind'].get('gap_ci')} {w['kind'].get('equivalence')} | item {f(w['item'])} | "
                  f"role {f(w['role'])}")
        for p, w in r["modal_between"].items():
            print(f"  modal {p:17s} kind {f(w['kind'])} | item {f(w['item'])} | section {f(w['section'])}")
        if "majority_split" in r:
            print(f"  majority: {r['majority_split']}")
        print(f"  types: {r['types']}")
        bad = {k: v for k, v in r["compliance"].items() if any(v.values())}
        print(f"  compliance problems: {bad or 'none'}")
        if "gold" in r:
            for k, v in r["gold_modal"].items():
                print(f"  gold modal {k:8s} kind {v['kind_pct']}% κ{v['kind_kappa']} target {v['target_pct']}%")
            print("  gold per run: " + ", ".join(f"{k} {v['kind_pct']}/{v['target_pct']}"
                                                  for k, v in r["gold"].items()))


if __name__ == "__main__":
    main()
