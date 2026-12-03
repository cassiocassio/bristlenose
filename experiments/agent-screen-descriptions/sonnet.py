"""Claude Sonnet describing each screen: from the still (vision) and from the OCR lines alone.

Model: the project's Claude default (``PROVIDERS["anthropic"].default_model``). Key from the
project's credential store. ``--count`` asks the free count_tokens endpoint and prints the estimate;
``--run`` makes the paid calls and writes sonnet-results.json with each call's usage.
"""

from __future__ import annotations

import base64
import json
import sys
import time
from pathlib import Path

import anthropic

from bristlenose.config import PROVIDERS
from bristlenose.credentials import get_credential
from bristlenose.llm.pricing import PRICING

HERE = Path(__file__).resolve().parent
MODEL = PROVIDERS["anthropic"].default_model
IN_RATE, OUT_RATE = PRICING[MODEL]
SYSTEM = (HERE / "instructions.txt").read_text(encoding="utf-8").strip()
MAX_OUT = 120
screens = json.loads((HERE / "screens.json").read_text(encoding="utf-8"))
client = anthropic.Anthropic(api_key=get_credential("anthropic"), base_url="https://api.anthropic.com")


def vision_msg(s: dict) -> list[dict]:
    b64 = base64.b64encode((HERE / "stills" / f"{s['n']:02d}.jpg").read_bytes()).decode("ascii")
    return [{"role": "user", "content": [
        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b64}},
        {"type": "text", "text": "Describe this screen."}]}]


def text_msg(s: dict) -> list[dict]:
    return [{"role": "user", "content":
             "Describe this screen from the text read off it (OCR, top to bottom):\n" + "\n".join(s["ocr"])}]


mode = sys.argv[1]
if mode == "--count":
    tv = tt = 0
    for s in screens:
        tv += client.messages.count_tokens(model=MODEL, system=SYSTEM, messages=vision_msg(s)).input_tokens
        tt += client.messages.count_tokens(model=MODEL, system=SYSTEM, messages=text_msg(s)).input_tokens
    n = len(screens)
    worst = (tv + tt) * IN_RATE / 1e6 + 2 * n * MAX_OUT * OUT_RATE / 1e6
    print(f"{MODEL} ${IN_RATE}/${OUT_RATE} per MTok; {n} screens")
    print(f"vision input {tv} ({tv / n:.0f}/screen); text input {tt} ({tt / n:.0f}/screen)")
    print(f"worst case (every reply {MAX_OUT} tokens): ${worst:.4f}")
elif mode == "--run":
    out = []
    for s in screens:
        row = {"n": s["n"]}
        for kind, msgs in (("vision", vision_msg(s)), ("text", text_msg(s))):
            t0 = time.time()
            r = client.messages.create(model=MODEL, system=SYSTEM, messages=msgs, max_tokens=MAX_OUT)
            row[kind] = "".join(b.text for b in r.content if b.type == "text").strip()
            row[f"{kind}_in"], row[f"{kind}_out"] = r.usage.input_tokens, r.usage.output_tokens
            row[f"{kind}_seconds"] = round(time.time() - t0, 2)
        print(s["n"], "V:", row["vision"], "| T:", row["text"], flush=True)
        out.append(row)
    usd = sum(r[f"{k}_in"] * IN_RATE / 1e6 + r[f"{k}_out"] * OUT_RATE / 1e6 for r in out for k in ("vision", "text"))
    (HERE / "sonnet-results.json").write_text(json.dumps({"model": MODEL, "usd": usd, "screens": out},
                                                         indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"spent ${usd:.4f}")
