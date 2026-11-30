#!/usr/bin/env python3
"""Rebuild the 100 days backlog atlas from the current backlog file, for the home page's "100 days" tab.

    python3 scripts/backlog-atlas-build.py --private <private docs dir> --out <home output dir>

Nothing is designed here. The atlas is the owner's existing one (backlog-viz/mockups: extract.py reads the backlog and
writes the data, atlas-mockups.template.html draws it). This script only re-runs that extractor as of today, in a scratch
folder so none of the owner's files is touched, puts the data into the template, and writes <out>/atlas.html and <out>/backlog.html (the sortable, filterable table the Bugs tab opens; 0600,
atomically). The page's own date note is updated to today; its flow panels use invented series and say so on the page.
Exit 0 and a new file, or non-zero and the previous atlas.html left exactly as it was.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wave_api  # noqa: E402
import wave_lib  # noqa: E402

DATE_NOTE = re.compile(r"(<code>100days\.md</code> \()\d{1,2} [A-Z][a-z]{2} \d{4}(\))")


def write_private(dest: Path, text: str) -> None:
    tmp = dest.parent / f".{dest.name}.{os.getpid()}.tmp"
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(str(tmp), str(dest))


MARKER_TEXT = re.compile(r"\s?\u2691w\d+[\u203a\u2713]?")


def attach_wave(data: str, backlog: bytes) -> str:
    """Give each item its wave state and the hash the server knows it by, and take the marker out of the words shown.
    The extractor and the wave library each split the file their own way: every item must line up (same count, same first
    line) or no item gets a hash, and the table stays read-only. Never matched by guesswork."""
    obj = json.loads(data)
    items = obj.get("items", [])
    try:
        found = wave_lib.items(backlog)
        ok = len(found) == len(items) and all(
            str(it.get("excerpt", "")).startswith(f.clean.decode("utf-8")[:550]) for it, f in zip(items, found, strict=True))
    except (wave_lib.Refusal, UnicodeDecodeError):
        ok = False
    if not ok:
        print("atlas: wave flags off (the backlog's items do not line up with the extractor's)", file=sys.stderr)
        obj["wave"] = "off"                       # the page says so, instead of the flags quietly not being there
    for i, it in enumerate(items):
        for k in ("title", "excerpt"):
            if isinstance(it.get(k), str):
                it[k] = MARKER_TEXT.sub("", it[k])
        if ok:
            f = found[i]
            it["h"] = wave_api.item_hash(f.clean)
            it["w"] = f.marker.state if f.marker else None
            it["card"] = f.marker.card if f.marker else None
            it["status0"] = it.get("status")          # before a done mark changes it: the page undoes a done by moving the card back
            if it["w"] == "done":
                it["status"] = "done"
    return json.dumps(obj, ensure_ascii=False)


def wave_data(data: str, private: Path) -> str:
    """What the Wave page needs: every item's hash, words and state (so a card sent after the page was built can still be
    drawn), and Wave 0, the App Store launch tracker's cards, as read-only history. Nothing else from the backlog."""
    obj = json.loads(data)
    keep = ("h", "title", "cat", "mos", "last", "w", "card")
    out: dict = {"items": [{k: it.get(k) for k in keep} for it in obj.get("items", []) if it.get("h")],
                 "today": obj.get("today")}
    if obj.get("wave") == "off":
        out["wave"] = "off"
    src = private / "app-store-launch" / "launch-tracker.data.json"
    try:
        launch = json.loads(src.read_text(encoding="utf-8"))
        sessions = {k: v.get("name") for k, v in launch.get("sessions", {}).items() if isinstance(v, dict)}
        out["launch"] = {
            "workstreams": launch.get("workstreams", []),
            "items": [{"id": i.get("id"), "ws": i.get("ws"), "title": i.get("title"), "who": i.get("who"),
                       "status": i.get("status"), "size": i.get("size"), "deps": i.get("deps") or [],
                       "links": [{"label": link.get("label")} for link in i.get("links") or []],
                       "session": sessions.get(i.get("session")), "note": (i.get("note") or "")[:4000]}
                      for i in launch.get("items", [])]}
    except (OSError, ValueError, AttributeError):
        pass                                          # no launch history here: the page says "No earlier waves"
    return json.dumps(out, ensure_ascii=False)


def build(private: Path, out: Path, today: date | None = None) -> int:
    today = today or date.today()
    src = private / "backlog-viz" / "mockups"
    extractor, template = src / "extract.py", src / "atlas-mockups.template.html"
    if not extractor.is_file() or not template.is_file() or not (private / "100days.md").is_file():
        print("atlas: the backlog atlas sources are not there", file=sys.stderr)
        return 2
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=".atlas-", dir=str(out)))
    try:
        spec = importlib.util.spec_from_file_location("atlas_extract", extractor)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["atlas_extract"] = mod
        spec.loader.exec_module(mod)
        mod.TODAY = today                     # the extractor hard-codes the day it was written
        mod.HERE = work                       # its output goes to the scratch folder; PRIV (the backlog) was fixed at import
        mod.main()
        data = (work / "atlas-data.json").read_text(encoding="utf-8")
        if not json.loads(data).get("items"):
            print("atlas: the backlog parsed to no items; keeping the previous atlas", file=sys.stderr)
            return 3
        data = attach_wave(data, (private / "100days.md").read_bytes())
        html = template.read_text(encoding="utf-8")
        if html.count("/*DATA*/") != 1:
            print("atlas: the template has no single data slot", file=sys.stderr)
            return 4
        html = DATE_NOTE.sub(lambda m: f"{m.group(1)}{today.day} {today.strftime('%b %Y')}{m.group(2)}", html, count=1)
        html = html.replace("/*DATA*/", data.replace("<", "\\u003c"), 1)          # no < in the data at all (\u003c is the same character in JSON): nothing inside an item can end or confuse the block
        table = (Path(__file__).resolve().parent / "backlog-table.template.html").read_text(encoding="utf-8")
        if table.count("/*DATA*/") != 1:
            print("atlas: the table template has no single data slot", file=sys.stderr)
            return 4
        table = table.replace("/*DATA*/", data.replace("<", "\\u003c"), 1)
        board = (Path(__file__).resolve().parent / "wave-board.template.html").read_text(encoding="utf-8")
        if board.count("/*DATA*/") != 1:
            print("atlas: the wave template has no single data slot", file=sys.stderr)
            return 4
        board = board.replace("/*DATA*/", wave_data(data, private).replace("<", "\\u003c"), 1)
        write_private(out / "backlog.html", table)       # the table first: if the atlas write then fails, neither page is half-new
        write_private(out / "wave.html", board)
        write_private(out / "atlas.html", html)
        return 0
    except Exception as e:  # noqa: BLE001 - any failure leaves the previous file alone and says why on one line
        print(f"atlas: {type(e).__name__}", file=sys.stderr)
        return 1
    finally:
        shutil.rmtree(work, ignore_errors=True)
        sys.modules.pop("atlas_extract", None)


def main(argv: list[str]) -> int:
    if len(argv) != 4 or argv[0] != "--private" or argv[2] != "--out":
        print(__doc__)
        return 2
    return build(Path(argv[1]), Path(argv[3]))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
