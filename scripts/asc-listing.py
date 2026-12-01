#!/usr/bin/env python3
"""The App Store listing as files: pull it, check it per locale, show what a push would change.

Usage:
  scripts/asc-listing.py pull   [--live DIR]                    read-only GETs into DIR/<locale>/
  scripts/asc-listing.py status [--dir DIR]                     stale translations per locale
  scripts/asc-listing.py check  [--dir DIR] [--only LOCALE]     mechanical gates, per locale
  scripts/asc-listing.py diff   [--dir DIR] [--live DIR] [--only LOCALE]
                                                                what a push would change
  scripts/asc-listing.py stamp LOCALE [--dir DIR]              record that LOCALE was translated
                                                                from the reference as it is now

There is no write path yet, on purpose: a push needs a version in an editable state and a
key whose role may edit App Store details, and neither exists on 1 Dec 2026. When it is
built it writes only fields whose live value still equals the last pull, never deletes a
locale, never submits for review (docs/private/app-store-launch/listing-localisation-plan.md).

Layout (fastlane `deliver` names, so the format is a known one):
  <dir>/<locale>/{name,subtitle,privacy_url,description,keywords,promotional_text,
                  marketing_url,support_url,release_notes,subscription_group_name,
                  subscription_name,subscription_description}.txt
  <dir>/<locale>/source.json   {field: sha256 of the reference-locale field it was translated from}
  <dir>/<locale>/fixed.txt     owner-approved sentences that must appear verbatim, one per line
  <dir>/aliases.json           {"en-US": "en-GB"}: the alias carries the reference text, and
                               may override keywords.txt only
  <dir>/listing.json           {"reference": "en-GB", "verbatim": [...], "marks": [...]}

Exit codes: 0 clean, 1 something to fix (or a difference to push), 3 could not look.
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LISTING = ROOT / "docs/private/app-store-launch/listing"
DEFAULT_DIR = LISTING / "metadata"
DEFAULT_LIVE = LISTING / "live"
CONF = ROOT / "desktop/scripts/.ship-local.conf"
API = "https://api.appstoreconnect.apple.com"

APP_INFO_FIELDS = {"name": "name", "subtitle": "subtitle", "privacyPolicyUrl": "privacy_url"}
VERSION_FIELDS = {
    "description": "description",
    "keywords": "keywords",
    "promotionalText": "promotional_text",
    "marketingUrl": "marketing_url",
    "supportUrl": "support_url",
    "whatsNew": "release_notes",
}
FIELDS = [
    "name",
    "subtitle",
    "privacy_url",
    "description",
    "keywords",
    "promotional_text",
    "marketing_url",
    "support_url",
    "release_notes",
    "subscription_group_name",
    "subscription_name",
    "subscription_description",
]
SHARED_URLS = ["privacy_url", "support_url", "marketing_url"]
# Fields translated from the reference, so a change there makes the translation stale.
# Keywords are not among them: each market's set is researched, not translated, and a
# change to the English keywords says nothing about the Japanese ones.
TRANSLATED = [k for k in FIELDS if k not in ("keywords", *SHARED_URLS)]
REQUIRED = ["name", "subtitle", "description", "keywords"]  # the two that never fall back
# + name/subtitle, which a locale must carry to be created at all
CHAR_LIMITS = {
    "name": 30,
    "subtitle": 30,
    "promotional_text": 170,
    "description": 4000,
    "release_notes": 4000,
    "subscription_name": 35,
    "subscription_description": 55,
}
KEYWORD_BYTES = 100
# CJK, kana, hangul: a two-character keyword is an ordinary word there.
CJK = re.compile(r"[぀-ヿ㐀-䶿一-鿿가-힯豈-﫿]")
NON_LATIN_SCRIPT = re.compile(r"[Ѐ-ӿ]|" + CJK.pattern)
PRICE = re.compile(r"(?:[$£€¥₩₺₹]|R\$|zł|kr\.?|Kč)\s?\d|\d\s?(?:€|zł|kr|Kč|₺|円|원)")
HTML = re.compile(r"<\s*/?[a-z][^>]*>", re.I)


# ---------------------------------------------------------------------------- files


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def read_locale(d: Path) -> dict[str, str]:
    out = {}
    for f in FIELDS:
        p = d / f"{f}.txt"
        if p.exists():
            out[f] = p.read_text(encoding="utf-8").rstrip("\n")
    return out


def load_json(p: Path, default):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def locales(d: Path) -> list[str]:
    return sorted(p.name for p in d.iterdir() if p.is_dir() and not p.name.startswith("."))


def resolved(d: Path) -> dict[str, dict[str, str]]:
    """Every locale's fields, aliases expanded to their source (keywords may override)."""
    out = {loc: read_locale(d / loc) for loc in locales(d)}
    # The URLs are the same pages in every locale: carry the reference's into any locale
    # that has none, rather than rely on App Store Connect's fallback for a new locale.
    ref = out.get(load_json(d / "listing.json", {}).get("reference", "en-GB"), {})
    aliases = load_json(d / "aliases.json", {})
    for loc, fields in out.items():
        if loc in aliases:
            continue  # an alias takes its URLs from its source, below
        for k in SHARED_URLS:
            if k in ref and k not in fields:
                fields[k] = ref[k]
    for alias, src in aliases.items():
        own = out.get(alias, {})
        bad = sorted(set(own) - {"keywords"})
        if bad:
            raise SystemExit(f"alias {alias} may override keywords only, not {', '.join(bad)}")
        out[alias] = {**out.get(src, {}), **own}
    return out


# ---------------------------------------------------------------------------- check


def check_locale(
    loc: str,
    f: dict[str, str],
    ref: dict[str, str],
    cfg: dict,
    source: dict[str, str],
    fixed: list[str],
    is_ref: bool,
) -> list[tuple[str, str]]:
    """Language-neutral gates for one locale. Returns [(level, message)]."""
    out: list[tuple[str, str]] = []

    def fail(m: str) -> None:
        out.append(("FAIL", m))

    def warn(m: str) -> None:
        out.append(("WARN", m))

    for k in REQUIRED:
        if not f.get(k, "").strip():
            fail(f"{k} is missing (description and keywords never fall back to the primary)")
    for k, n in CHAR_LIMITS.items():
        if len(f.get(k, "")) > n:
            fail(f"{k} is {len(f[k])}/{n} characters")
    for k, v in f.items():
        if re.search(r"\bTODO\b|\{\{|\}\}", v):
            fail(f"{k} has a placeholder")
        if HTML.search(v):
            fail(f"{k} contains HTML; the store shows plain text")

    kw = f.get("keywords", "")
    if len(kw.encode("utf-8")) > KEYWORD_BYTES:
        fail(f"keywords are {len(kw.encode('utf-8'))}/{KEYWORD_BYTES} bytes")
    if re.search(r",\s", kw):
        warn("keywords have a space after a comma: it spends a byte for nothing")
    words = [w.strip() for w in kw.split(",")]
    if any(not w for w in words) and kw:
        fail("keywords have an empty entry")
    for w in filter(None, words):
        if len(w) <= 2 and not (CJK.search(w) and len(w) == 2):
            fail(f"keyword '{w}' must be longer than two characters")
    low = [w.lower() for w in words if w]
    if len(set(low)) != len(low):
        fail("duplicate keywords")
    name_words = set(re.findall(r"\w+", f.get("name", "").lower()))
    for w in low:
        if w in name_words | {"app"}:
            fail(f"keyword '{w}' repeats the app name or is the word 'app'")
    # Apple counts plurals and other forms of a word already in the name or subtitle as
    # duplicates: the bytes are spent for nothing. A shared stem is a cheap proxy
    # (it intervista ~ interviste). Alphabetic scripts only; CJK has no such stems.
    shown = set(re.findall(r"\w+", (f.get("name", "") + " " + f.get("subtitle", "")).lower()))
    for w in low:
        if CJK.search(w) or " " in w:
            continue
        # An inflection shares most of the shorter word; a compound shares only its first
        # element (da brugertest / brugerinterviews), which is a different word.
        twin = next((x for x in shown if x != w and _inflection(w, x)), None)
        if twin:
            warn(
                f"keyword '{w}' shares a stem with '{twin}' in the name or subtitle: Apple may count it as a duplicate"
            )

    for k in ("name", "subtitle", "keywords"):
        hit = [
            m for m in cfg.get("marks", []) if re.search(rf"\b{re.escape(m)}\b", f.get(k, ""), re.I)
        ]
        if hit:
            fail(f"{k} names a third party: {', '.join(hit)}")
    for k in ("name", "subtitle", "keywords", "promotional_text", "description"):
        if PRICE.search(f.get(k, "")):
            fail(f"{k} contains a specific price (prices differ by storefront)")

    desc = f.get("description", "")
    ref_desc = ref.get("description", "")
    for tok in cfg.get("verbatim", []):
        if tok in ref_desc and tok not in desc:
            fail(f"description lacks '{tok}' verbatim (it is in the reference)")
    for s in fixed:
        if s and s not in desc:
            fail(f"description lacks the approved fixed sentence: {s[:50]}...")

    if not is_ref:
        for k, h in source.items():
            if k in TRANSLATED and k in ref and sha(ref[k]) != h:
                fail(f"{k} is stale: the reference changed after it was translated")
        for k in ("name", "subtitle", "description", "promotional_text"):
            if k in f and k not in source and k in ref and f[k] != ref[k]:
                warn(f"{k} has no source hash: cannot tell when it goes stale")
        paras = {p.strip() for p in ref_desc.split("\n\n") if len(p.strip()) > 40}
        same = [p for p in desc.split("\n\n") if p.strip() in paras and not _verbatim_only(p, cfg)]
        for p in same:
            fail(f"description paragraph left in the reference language: {p.strip()[:50]}...")
        if NON_LATIN_SCRIPT.search(desc):
            stripped = desc
            for tok in cfg.get("verbatim", []) + cfg.get("marks_display", []):
                stripped = stripped.replace(tok, "")
            stripped = re.sub(r"https?://\S+|\S+@\S+", "", stripped)
            latin = len(re.findall(r"[A-Za-z]", stripped))
            if latin / max(1, len(stripped)) > 0.15:
                warn(
                    f"description is {latin * 100 // max(1, len(stripped))}% Latin letters: leftover English?"
                )
    return out


def _inflection(a: str, b: str) -> bool:
    n = 0
    for x, y in zip(a, b, strict=False):
        if x != y:
            break
        n += 1
    return n >= 5 and n / min(len(a), len(b)) >= 0.8


def _verbatim_only(p: str, cfg: dict) -> bool:
    rest = p
    for tok in cfg.get("verbatim", []):
        rest = rest.replace(tok, "")
    return not re.sub(r"https?://\S+|\S+@\S+|[\s\W]", "", rest)


def cmd_check(d: Path, only: str | None) -> int:
    cfg = load_json(d / "listing.json", {})
    refloc = cfg.get("reference", "en-GB")
    allf = resolved(d)
    if refloc not in allf:
        print(f"no reference locale {refloc} in {d}")
        return 3
    ref = allf[refloc]
    aliases = load_json(d / "aliases.json", {})
    nfail = nwarn = 0
    for loc in sorted(allf):
        if only and loc != only:
            continue
        base = loc if loc not in aliases else aliases[loc]
        res = check_locale(
            loc,
            allf[loc],
            ref,
            cfg,
            load_json(d / base / "source.json", {}),
            _lines(d / base / "fixed.txt"),
            is_ref=(base == refloc),
        )
        if loc in aliases:
            for k in ("name", "subtitle", "description", "promotional_text"):
                if allf[loc].get(k) != allf[aliases[loc]].get(k):
                    res.append(("FAIL", f"alias {loc} differs from {aliases[loc]} in {k}"))
        tag = "PASS" if not any(lv == "FAIL" for lv, _ in res) else "FAIL"
        print(f"{tag}  {loc}" + (f"  (alias of {aliases[loc]})" if loc in aliases else ""))
        for lv, m in res:
            print(f"      {lv}  {m}")
        nfail += sum(lv == "FAIL" for lv, _ in res)
        nwarn += sum(lv == "WARN" for lv, _ in res)
    print(f"\n{nfail} fail, {nwarn} warn")
    return 1 if nfail else 0


def _lines(p: Path) -> list[str]:
    return (
        [ln.strip() for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if p.exists()
        else []
    )


# ---------------------------------------------------------------------------- status


def cmd_status(d: Path) -> int:
    cfg = load_json(d / "listing.json", {})
    refloc = cfg.get("reference", "en-GB")
    ref = read_locale(d / refloc)
    stale = 0
    for loc in locales(d):
        if loc == refloc:
            continue
        src = load_json(d / loc / "source.json", {})
        bad = [k for k, h in src.items() if k in TRANSLATED and k in ref and sha(ref[k]) != h]
        missing = [k for k in REQUIRED if not (d / loc / f"{k}.txt").exists()]
        state = "stale: " + ", ".join(bad) if bad else "current"
        if missing:
            state += "; missing: " + ", ".join(missing)
        print(f"{loc:8} {state}")
        stale += bool(bad or missing)
    return 1 if stale else 0


def stamp_sources(d: Path, loc: str, fields: list[str]) -> None:
    """Record that `loc`'s fields were translated from the reference as it is now."""
    cfg = load_json(d / "listing.json", {})
    ref = read_locale(d / cfg.get("reference", "en-GB"))
    p = d / loc / "source.json"
    src = load_json(p, {})
    for k in fields:
        if k in TRANSLATED and k in ref:
            src[k] = sha(ref[k])
    for k in [k for k in src if k not in TRANSLATED]:
        del src[k]
    p.write_text(json.dumps(src, indent=1, sort_keys=True) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------- diff


def cmd_diff(d: Path, live: Path, only: str | None) -> int:
    want = resolved(d)
    have = {loc: read_locale(live / loc) for loc in locales(live)} if live.exists() else {}
    if not have:
        print(f"no live snapshot in {live}: run `pull` first")
        return 3
    changes = 0
    for loc in sorted(set(want) | set(have)):
        if only and loc != only:
            continue
        if loc not in want:
            print(f"  {loc:8} live only: kept (a push never deletes a locale)")
            continue
        verb = "UPDATE" if loc in have else "CREATE"
        lines = []
        for k in FIELDS:
            new, old = want[loc].get(k), have.get(loc, {}).get(k)
            if new is None or new == old:
                continue
            lines.append(f"      {k}: {_brief(old)} -> {_brief(new)}")
        if lines:
            changes += 1
            print(f"  {loc:8} {verb}")
            print("\n".join(lines))
    print(f"\n{changes} locale(s) would change. Nothing was written.")
    return 1 if changes else 0


def _brief(v: str | None) -> str:
    if v is None:
        return "(none)"
    one = v.replace("\n", " ⏎ ")
    return f"{len(v)}ch '{one[:40]}{'…' if len(one) > 40 else ''}'"


# ---------------------------------------------------------------------------- pull


def conf() -> dict[str, str]:
    vals = {}
    if CONF.exists():
        for ln in CONF.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\s*(BRISTLENOSE_ASC_[A-Z_]+)=\"?([^\"#\s]*)", ln)
            if m:
                vals[m.group(1)] = m.group(2)
    for k in ("BRISTLENOSE_ASC_KEY_ID", "BRISTLENOSE_ASC_ISSUER_ID", "BRISTLENOSE_ASC_APPLE_ID"):
        if os.environ.get(k):
            vals[k] = os.environ[k]
    return vals


def token(key_id: str, issuer: str, keyfile: Path) -> str:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec, utils

    def b64u(b: bytes) -> bytes:
        return base64.urlsafe_b64encode(b).rstrip(b"=")

    key = serialization.load_pem_private_key(keyfile.read_bytes(), password=None)
    now = int(time.time())
    h = b64u(json.dumps({"alg": "ES256", "kid": key_id, "typ": "JWT"}).encode())
    p = b64u(
        json.dumps(
            {"iss": issuer, "iat": now, "exp": now + 900, "aud": "appstoreconnect-v1"}
        ).encode()
    )
    r, s = utils.decode_dss_signature(key.sign(h + b"." + p, ec.ECDSA(hashes.SHA256())))  # type: ignore[call-arg,union-attr]
    return (h + b"." + p + b"." + b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))).decode()


Getter = Callable[[str], dict]


def http_getter(jwt: str) -> Getter:
    def get(path: str) -> dict:
        req = urllib.request.Request(
            API + path, headers={"Authorization": "Bearer " + jwt}, method="GET"
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp)

    return get


STATE_RANK = {
    "PREPARE_FOR_SUBMISSION": 0,
    "DEVELOPER_REJECTED": 1,
    "REJECTED": 1,
    "METADATA_REJECTED": 1,
}


def fetch(get: Getter, app_id: str) -> tuple[dict[str, dict[str, str]], dict]:
    """Read the listing. Returns ({locale: {field: value}}, raw snapshot with ids and states)."""
    snap: dict = {"app": get(f"/v1/apps/{app_id}?fields[apps]=primaryLocale,bundleId")["data"]}
    out: dict[str, dict[str, str]] = {}
    infos = get(f"/v1/apps/{app_id}/appInfos")["data"]
    # The appInfo being edited, else the newest: the one a push would write.
    info = sorted(infos, key=lambda i: STATE_RANK.get(i["attributes"].get("state", ""), 9))[0]
    snap["appInfo"] = {"id": info["id"], "state": info["attributes"].get("state")}
    for loc in get(f"/v1/appInfos/{info['id']}/appInfoLocalizations")["data"]:
        a = loc["attributes"]
        f = out.setdefault(a["locale"], {})
        for api, name in APP_INFO_FIELDS.items():
            if a.get(api):
                f[name] = a[api]
    versions = get(f"/v1/apps/{app_id}/appStoreVersions?filter[platform]=MAC_OS&limit=5")["data"]
    ver = sorted(
        versions, key=lambda v: STATE_RANK.get(v["attributes"].get("appVersionState", ""), 9)
    )[0]
    snap["version"] = {
        "id": ver["id"],
        "versionString": ver["attributes"].get("versionString"),
        "state": ver["attributes"].get("appVersionState"),
    }
    for loc in get(f"/v1/appStoreVersions/{ver['id']}/appStoreVersionLocalizations")["data"]:
        a = loc["attributes"]
        f = out.setdefault(a["locale"], {})
        for api, name in VERSION_FIELDS.items():
            if a.get(api):
                f[name] = a[api]
    groups = get(f"/v1/apps/{app_id}/subscriptionGroups")["data"]
    snap["subscriptionGroups"] = []
    for g in groups:
        snap["subscriptionGroups"].append(
            {"id": g["id"], "ref": g["attributes"].get("referenceName")}
        )
        for loc in get(f"/v1/subscriptionGroups/{g['id']}/subscriptionGroupLocalizations")["data"]:
            a = loc["attributes"]
            out.setdefault(a["locale"], {})["subscription_group_name"] = a.get("name", "")
        for sub in get(f"/v1/subscriptionGroups/{g['id']}/subscriptions")["data"]:
            for loc in get(f"/v1/subscriptions/{sub['id']}/subscriptionLocalizations")["data"]:
                a = loc["attributes"]
                f = out.setdefault(a["locale"], {})
                f["subscription_name"] = a.get("name", "")
                f["subscription_description"] = a.get("description", "")
    snap["listing"] = out
    return out, snap


def write_tree(live: Path, data: dict[str, dict[str, str]]) -> None:
    for loc, fields in data.items():
        dd = live / loc
        dd.mkdir(parents=True, exist_ok=True)
        for old in dd.glob("*.txt"):
            old.unlink()
        for k, v in fields.items():
            (dd / f"{k}.txt").write_text(v + "\n", encoding="utf-8")


def cmd_pull(live: Path, get: Getter | None = None) -> int:
    c = conf()
    if get is None:
        need = ("BRISTLENOSE_ASC_KEY_ID", "BRISTLENOSE_ASC_ISSUER_ID", "BRISTLENOSE_ASC_APPLE_ID")
        miss = [k for k in need if not c.get(k)]
        if miss:
            print(f"pull: {', '.join(miss)} not configured: cannot look")
            return 3
        kf = Path.home() / ".private_keys" / f"AuthKey_{c['BRISTLENOSE_ASC_KEY_ID']}.p8"
        if not kf.exists():
            print("pull: no API key file in ~/.private_keys: cannot look")
            return 3
        get = http_getter(token(c["BRISTLENOSE_ASC_KEY_ID"], c["BRISTLENOSE_ASC_ISSUER_ID"], kf))
    try:
        data, snap = fetch(get, c.get("BRISTLENOSE_ASC_APPLE_ID", "APP"))
    except urllib.error.HTTPError as e:
        print(f"pull: App Store Connect refused ({e.code}): cannot look")
        return 3
    except urllib.error.URLError as e:
        print(f"pull: App Store Connect unreachable ({e.reason}): cannot look")
        return 3
    write_tree(live, data)
    snaps = live.parent / "snapshots"
    snaps.mkdir(parents=True, exist_ok=True)
    when = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    (snaps / f"pull-{when}.json").write_text(
        json.dumps(snap, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    v = snap["version"]
    print(
        f"pulled {len(data)} locale(s) ({', '.join(sorted(data))}); version {v['versionString']} {v['state']}"
    )
    print(f"live tree: {live}\nsnapshot:  {snaps / f'pull-{when}.json'}")
    return 0


# ---------------------------------------------------------------------------- main


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd, rest = argv[0], argv[1:]

    def opt(name: str, default):
        if name in rest:
            i = rest.index(name)
            return type(default)(rest[i + 1]) if default is not None else rest[i + 1]
        return default

    d = opt("--dir", DEFAULT_DIR)
    live = opt("--live", DEFAULT_LIVE)
    only = opt("--only", None)
    if cmd == "pull":
        return cmd_pull(Path(live))
    if cmd == "status":
        return cmd_status(Path(d))
    if cmd == "check":
        return cmd_check(Path(d), only)
    if cmd == "diff":
        return cmd_diff(Path(d), Path(live), only)
    if cmd == "stamp":
        if not rest or rest[0].startswith("--"):
            print("usage: asc-listing.py stamp <locale> [--dir DIR]")
            return 3
        loc = rest[0]
        fields = [k for k in FIELDS if (Path(d) / loc / f"{k}.txt").exists()]
        stamp_sources(Path(d), loc, fields)
        print(f"{loc}: recorded the reference hash for {', '.join(fields)}")
        return 0
    if cmd == "push":
        print(
            "push is not built yet: it needs an editable version and an App Manager key. Use `diff`."
        )
        return 3
    print(f"unknown command {cmd}")
    return 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
