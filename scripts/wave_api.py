"""The wave endpoint's brain: a request body in, a status and a small JSON answer out. No sockets here, so it can be tested
to destruction without a server; scripts/home-serve.py does the HTTP checks (host, origin, secret, size) and calls this.

What may be asked (anything else is refused, never guessed at):

    {"op": "send",   "h": "<64 hex: sha256 of the item's first line with its marker removed>"}
    {"op": "state",  "card": N, "h": "<64 hex>", "state": "todo" | "doing" | "done"}
    {"op": "unsend", "card": N, "h": "<64 hex>"}
    {"op": "delete", "card": N, "h": "<64 hex>"}      the item's lines are removed from the file (never existed, not done)
    {"op": "size",   "card": N, "h": "<64 hex>", "size": "XS" | "S" | "M" | "L" | "none"}
    {"op": "field",  "h": "<64 hex>", "field": "cat" | "mos" | "status", "value": "<label>"}
        cat: a category label as the table shows it; mos: Must, Should, Could, Won't, Icebox or none; status: open or done.
        The item's lines are moved to the end of that list, or its title is struck through or not; nothing is typed into
        the file from the request. The page gets the item's new hash back (striking changes the first line).

A card number is reused once it is free, so a stale page's number can name a different item by now: state and unsend
therefore also carry the hash of the item the page believes it is changing, and are refused when the card holds another.

The page never sends text. An item is named by the hash of its identity line, the server finds it in the file itself, and
every answer is built here from numbers and fixed words. A refusal is a short code, never a piece of the file.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import stat
import sys
from datetime import datetime
from pathlib import Path

import wave_io
import wave_lib as wl

KEY_NAME = "wave.key"
_HEX64 = re.compile(r"\A[0-9a-f]{64}\Z")
_STATUS = {
    "bad_request": 400, "forbidden": 403, "no_such_card": 404, "no_such_item": 404,
    "ambiguous": 409, "duplicate_card": 409, "marker_moved": 409, "file_changed": 409, "done_locked": 409,
    "status_unsupported": 409, "odd_layout": 409, "too_big_to_delete": 409, "no_place": 409, "ambiguous_target": 409, "bad_target": 400,
    "wave_off": 503, "file_missing": 503, "busy": 503, "write_failed": 500, "file_changed_late_lost": 500,
}


def item_hash(clean: bytes) -> str:
    return hashlib.sha256(clean).hexdigest()


def ensure_key(page_dir: Path) -> str:
    """The per-install secret the page must send. Created once, 0600, never a symlink; a bad file is replaced."""
    target = page_dir / KEY_NAME
    try:
        st = os.lstat(target)
        if stat.S_ISREG(st.st_mode) and not (st.st_mode & 0o077) and st.st_size == 64:
            val = target.read_text(encoding="ascii")
            if _HEX64.match(val):
                return val
    except (OSError, UnicodeDecodeError):
        pass
    val = secrets.token_hex(32)
    tmp = page_dir / f".{KEY_NAME}.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as fh:
        fh.write(val)
    os.replace(tmp, target)
    return val


def key_ok(sent: str | None, expected: str) -> bool:
    return bool(sent) and hmac.compare_digest(sent.encode("utf-8", "replace"), expected.encode("ascii"))


def _no_duplicates(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise ValueError("duplicate key")
        d[k] = v
    return d


def _bad_constant(_name):
    raise ValueError("not a number")


def parse(body: bytes) -> dict:
    """A request body as a validated command, or Refusal('bad_request'). Strict on purpose: unknown keys, a bool for a
    number, a negative or fractional number, a repeated key, NaN, extra text after the JSON: all refused."""
    try:
        obj = json.loads(body.decode("utf-8"), object_pairs_hook=_no_duplicates, parse_constant=_bad_constant)
    except (ValueError, UnicodeDecodeError, RecursionError):
        raise wl.Refusal("bad_request") from None
    if not isinstance(obj, dict):
        raise wl.Refusal("bad_request")
    op = obj.get("op")

    def card_of() -> int:
        c = obj.get("card")
        if type(c) is not int or not 1 <= c <= wl.MAX_CARD:
            raise wl.Refusal("bad_request")
        return c

    if op == "send" and set(obj) == {"op", "h"} and isinstance(obj["h"], str) and _HEX64.match(obj["h"]):
        return {"op": "send", "h": obj["h"]}
    hash_ok = isinstance(obj.get("h"), str) and _HEX64.match(obj["h"])
    if op == "state" and set(obj) == {"op", "card", "h", "state"} and obj["state"] in wl.STATES and hash_ok:
        return {"op": "state", "card": card_of(), "h": obj["h"], "state": obj["state"]}
    if op == "size" and set(obj) == {"op", "card", "h", "size"} and obj["size"] in (*wl.SIZES, "none") and hash_ok:
        return {"op": "size", "card": card_of(), "h": obj["h"], "size": obj["size"]}
    if op == "delete" and set(obj) == {"op", "card", "h"} and hash_ok:
        return {"op": "delete", "card": card_of(), "h": obj["h"]}
    if op == "unsend" and set(obj) == {"op", "card", "h"} and hash_ok:
        return {"op": "unsend", "card": card_of(), "h": obj["h"]}
    if op == "field" and set(obj) == {"op", "h", "field", "value"} and hash_ok and obj["field"] in ("cat", "mos", "status"):
        v = obj["value"]
        if not isinstance(v, str) or not 1 <= len(v) <= 120 or any(ord(ch) < 32 or ord(ch) == 127 for ch in v):
            raise wl.Refusal("bad_request")
        if (obj["field"] == "mos" and v not in wl.PRIORITIES) or (obj["field"] == "status" and v not in ("open", "done")):
            raise wl.Refusal("bad_request")
        return {"op": "field", "h": obj["h"], "field": obj["field"], "value": v}
    raise wl.Refusal("bad_request")


def board(path: Path) -> tuple[int, dict]:
    """The wave as the file says it: for each marked item its card, state and hash. No text from the file."""
    try:
        data, _ = wave_io._read(Path(path))
        wl.check_input(data)
        marked = [{"card": it.marker.card, "state": it.marker.state, "size": it.marker.size, "h": item_hash(it.clean)}
                  for it in wl.items(data) if it.marker is not None]
    except wl.Refusal as e:
        return _STATUS.get(e.code, 409), {"ok": False, "code": e.code}
    except Exception as e:  # noqa: BLE001 - a fixed code, never the reason
        print(f"wave: {type(e).__name__}", file=sys.stderr)
        return 500, {"ok": False, "code": "internal"}
    return 200, {"ok": True, "board": marked}


MAX_TEXT = 20_000


def text(path: Path, h: str) -> tuple[int, dict]:
    """The whole of one item as written (its first line without the marker, and the lines under it), for the table's
    click-to-read row. Found by hash, never by a name from the request; refused if the hash is not exactly one item."""
    if not isinstance(h, str) or not _HEX64.match(h):
        return 400, {"ok": False, "code": "bad_request"}
    try:
        data, _ = wave_io._read(Path(path))
        wl.check_input(data)
        found = [it for it in wl.items(data) if item_hash(it.clean) == h]
        if not found:
            return 404, {"ok": False, "code": "no_such_item"}
        if len(found) > 1:
            return 409, {"ok": False, "code": "ambiguous"}
        lines = wl._split(data)
        out = [found[0].clean]
        for ln in lines[found[0].index + 1:]:
            c, _eol = wl._eol(ln)
            if c.strip() and not c[:1].isspace():         # the item's own lines are indented; the next block is not
                break
            out.append(c)
        full = b"\n".join(out).rstrip(b"\n")
        body = full[:MAX_TEXT].decode("utf-8", "ignore")
    except wl.Refusal as e:
        return _STATUS.get(e.code, 409), {"ok": False, "code": e.code}
    except Exception as e:  # noqa: BLE001 - a fixed code, never the reason
        print(f"wave: {type(e).__name__}", file=sys.stderr)
        return 500, {"ok": False, "code": "internal"}
    return 200, {"ok": True, "text": body, "truncated": len(full) > MAX_TEXT}


def apply(path: Path, body: bytes, *, backup_dir: Path, now: datetime | None = None) -> tuple[int, dict]:
    try:
        cmd = parse(body)
        out: dict = {"card": cmd.get("card")}

        def mutate(data: bytes) -> bytes:
            if cmd["op"] == "send":
                found = [it for it in wl.items(data) if item_hash(it.clean) == cmd["h"]]
                if not found:
                    raise wl.Refusal("no_such_item")
                if len(found) > 1:
                    raise wl.Refusal("ambiguous")
                new = wl.send(data, found[0].clean)
                again = [it for it in wl.items(new) if it.clean == found[0].clean and it.marker is not None]
                if len(again) != 1:
                    raise wl.Refusal("internal_changed_lines")
                out["card"], out["state"] = again[0].marker.card, again[0].marker.state
                return new
            if cmd["op"] == "field":
                found = [it for it in wl.items(data) if item_hash(it.clean) == cmd["h"]]
                if not found:
                    raise wl.Refusal("no_such_item")
                if len(found) > 1:
                    raise wl.Refusal("ambiguous")
                key = found[0].clean
                if cmd["field"] == "status":
                    new, nkey = wl.set_status(data, key, cmd["value"])
                else:
                    now_at = wl.describe(data, key)
                    new, nkey = wl.move_item(data, key,
                                             cmd["value"] if cmd["field"] == "cat" else now_at["cat"],
                                             cmd["value"] if cmd["field"] == "mos" else now_at["mos"])
                out.update(wl.describe(new, nkey), h=item_hash(nkey))
                return new
            holder = [it for it in wl.items(data) if it.marker is not None and it.marker.card == cmd["card"]]
            if len(holder) == 1 and item_hash(holder[0].clean) != cmd["h"]:
                raise wl.Refusal("marker_moved")          # the card now holds a different item than the page thinks
            if cmd["op"] == "size":
                out["size"] = None if cmd["size"] == "none" else cmd["size"]
                return wl.set_size(data, cmd["card"], out["size"])
            if cmd["op"] == "delete":
                out["state"] = None
                return wl.delete_item(data, cmd["card"])
            if cmd["op"] == "state":
                out["state"] = cmd["state"]
                return wl.set_state(data, cmd["card"], cmd["state"])
            out["state"] = None
            return wl.unsend(data, cmd["card"])

        # a delete removes a whole item (many bytes) where every other change moves a few: it gets its own, still bounded, limit
        res = wave_io.safe_write(Path(path), mutate, backup_dir=backup_dir, now=now,
                                 max_delta=wl.MAX_DELETE_BYTES if cmd["op"] == "delete" else 64)
        return 200, {"ok": True, "changed": res.changed, **out}
    except wl.Refusal as e:
        return _STATUS.get(e.code, 409 if not e.code.startswith("internal") else 500), {"ok": False, "code": e.code}
    except Exception as e:  # noqa: BLE001 - whatever went wrong, the answer is a fixed code and nothing from the file
        print(f"wave: {type(e).__name__}", file=sys.stderr)           # the type only, so a stuck 500 can be traced
        return 500, {"ok": False, "code": "internal"}
