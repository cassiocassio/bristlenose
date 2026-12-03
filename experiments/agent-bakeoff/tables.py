"""Print the per-prompt markdown tables for RESULTS.md from results/*.json."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Manual review overrides of the mechanical grade (reason in RESULTS.md).
OVERRIDE = {
    ("apple-ondevice-tools", "B2"): False,
    ("apple-ondevice-prefetched", "B2"): False,
    ("apple-ondevice-prefetched", "B3"): False,
    ("apple-ondevice-prefetched", "B1"): False,
    ("apple-ondevice-prefetched", "8"): False,
    ("apple-ondevice-tools", "8"): False,
}


def short(calls):
    out = []
    for c in calls:
        a = c["args"] if isinstance(c["args"], dict) else {}
        a = {k: v for k, v in a.items() if k not in ("limit",)}
        out.append(c["tool"] + ("(" + json.dumps(a, ensure_ascii=False)[1:-1] + ")" if a else "()"))
    s = "; ".join(out)
    return s if len(s) < 260 else s[:257] + "..."


c = json.loads((HERE / "results/claude.json").read_text())
print("| # | Prompt | Pass | Tools called (args) | In / cache write / cache read / out tokens | Latency | Cost |")
print("|---|---|---|---|---|---|---|")
for t in c["turns"]:
    print(f"| {t['n']} | {t['prompt']} | {'pass' if t['grade']['pass'] else 'FAIL'} | {short(t['tool_calls']).replace('|','/')} | "
          f"{t['input_tokens']} / {t['cache_creation_input_tokens']:,} / {t['cache_read_input_tokens']:,} / {t['output_tokens']} | "
          f"{t['latency_s']:.1f} s | ${t['cost_usd']:.4f} |")
print()
for name in ("apple-ondevice-tools", "apple-ondevice-prefetched"):
    a = json.loads((HERE / f"results/{name}.json").read_text())
    print(f"#### {name}\n")
    print("| # | Pass (mechanical) | After review | Tools called (args) | Input / output tokens | Latency | Error |")
    print("|---|---|---|---|---|---|---|")
    for t in a["turns"]:
        mech = t["grade"]["pass"]
        rev = OVERRIDE.get((name, t["n"]), mech)
        err = (t.get("error") or "")
        err = "context exceeded: " + err.split("::")[0] if "maximum allowed" in err else err[:60]
        print(f"| {t['n']} | {'pass' if mech else 'FAIL'} | {'pass' if rev else 'FAIL'} | {short(t['tool_calls']).replace('|','/') or '(none)'} | "
              f"{t['input_tokens']:,} / {t['output_tokens']} | {t['latency_s']:.1f} s | {err} |")
    lat = [t["latency_s"] for t in a["turns"]]
    print(f"\nmean latency {sum(lat)/len(lat):.1f} s; passes mechanical {sum(t['grade']['pass'] for t in a['turns'])}/{len(a['turns'])}, "
          f"after review {sum(OVERRIDE.get((name, t['n']), t['grade']['pass']) for t in a['turns'])}/{len(a['turns'])}\n")
