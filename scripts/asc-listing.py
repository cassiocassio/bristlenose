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

  scripts/asc-listing.py push   [--dir DIR] [--live DIR] [--only LOCALE] [--subscriptions]
                                [--apply --version X.Y.Z]       dry run by default; --apply writes
                                                                to the version you name, no other
  scripts/asc-listing.py shots  [--shots DIR] [--only LOCALE] [--replace] [--apply --version X.Y.Z]
                                                                upload submission-screenshots/<locale>/
                                                                as each locale's Mac screenshot set;
                                                                --replace swaps a set that already holds
                                                                other frames (deletes them first, after
                                                                saving their names and checksums to a
                                                                receipt); never without --apply

push writes on top of the last pull only (it stops if the version or any live field changed
since), refuses what App Store Connect's version state forbids (in review: promotional text
only; new languages only on an editable version; What's New required on an update), never
deletes a locale and never submits for review. After writing it reads everything back and
compares. Subscription strings go only with --subscriptions: Apple reviews them separately.
Plan: docs/private/app-store-launch/listing-localisation-plan.md, "Upload sequence".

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
Sender = Callable[[str, str, dict], dict]  # (method, path, body) -> response JSON


class Api:
    """App Store Connect over HTTP: a fresh token every ten minutes (they live twenty), and
    patient retries on 429 and 5xx, which Apple sends under load. Raises on anything else."""

    def __init__(self, key_id: str, issuer: str, keyfile: Path, sleep=time.sleep):
        self.key_id, self.issuer, self.keyfile, self.sleep = key_id, issuer, keyfile, sleep
        self._jwt, self._minted = "", 0.0

    def _token(self) -> str:
        if time.time() - self._minted > 600:
            self._jwt, self._minted = token(self.key_id, self.issuer, self.keyfile), time.time()
        return self._jwt

    def request(self, method: str, path: str, body: dict | None = None) -> dict:
        data = json.dumps(body).encode() if body is not None else None
        for attempt in range(5):
            req = urllib.request.Request(
                API + path,
                data=data,
                method=method,
                headers={
                    "Authorization": "Bearer " + self._token(),
                    "Content-Type": "application/json",
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    raw = resp.read()
                    return json.loads(raw) if raw else {}
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503, 504) and attempt < 4:
                    wait = int(e.headers.get("Retry-After") or 0) or 2 ** (attempt + 1)
                    self.sleep(wait)
                    continue
                raise
        raise RuntimeError("unreachable")

    def get(self, path: str) -> dict:
        return self.request("GET", path)

    def send(self, method: str, path: str, body: dict | None) -> dict:
        return self.request(method, path, body)


# States in which App Store Connect lets a version's (or app info's) listing be edited.
EDITABLE = {
    "PREPARE_FOR_SUBMISSION",
    "DEVELOPER_REJECTED",
    "REJECTED",
    "METADATA_REJECTED",
    "INVALID_BINARY",
}
LIVE_STATES = {"READY_FOR_DISTRIBUTION", "READY_FOR_SALE", "PROCESSING_FOR_DISTRIBUTION"}
STATE_RANK = {s: (0 if s == "PREPARE_FOR_SUBMISSION" else 1) for s in EDITABLE}


def fetch(get: Getter, app_id: str) -> tuple[dict[str, dict[str, str]], dict]:
    """Read the listing. Returns ({locale: {field: value}}, snapshot with ids and states).

    The snapshot is what a push needs to write: the app info and version it would edit
    (the one being prepared, else the newest), their states, every localisation's id, and
    whether an earlier version is already live (then What's New is required)."""
    snap: dict = {"app": get(f"/v1/apps/{app_id}?fields[apps]=primaryLocale,bundleId")["data"]}
    out: dict[str, dict[str, str]] = {}
    ids: dict[str, dict] = {}
    infos = get(f"/v1/apps/{app_id}/appInfos")["data"]
    info = sorted(infos, key=lambda i: STATE_RANK.get(i["attributes"].get("state", ""), 9))[0]
    snap["appInfo"] = {"id": info["id"], "state": info["attributes"].get("state")}
    for loc in get(f"/v1/appInfos/{info['id']}/appInfoLocalizations")["data"]:
        a = loc["attributes"]
        ids.setdefault(a["locale"], {})["appInfoLocalization"] = loc.get("id")
        f = out.setdefault(a["locale"], {})
        for api, name in APP_INFO_FIELDS.items():
            if a.get(api):
                f[name] = a[api]
    versions = get(f"/v1/apps/{app_id}/appStoreVersions?filter[platform]=MAC_OS&limit=10")["data"]
    ver = sorted(
        versions, key=lambda v: STATE_RANK.get(v["attributes"].get("appVersionState", ""), 9)
    )[0]
    snap["version"] = {
        "id": ver["id"],
        "versionString": ver["attributes"].get("versionString"),
        "state": ver["attributes"].get("appVersionState"),
    }
    snap["hasLiveVersion"] = any(
        v["id"] != ver["id"]
        and (
            v["attributes"].get("appVersionState") in LIVE_STATES
            or v["attributes"].get("appStoreState") in LIVE_STATES
        )
        for v in versions
    )
    for loc in get(f"/v1/appStoreVersions/{ver['id']}/appStoreVersionLocalizations")["data"]:
        a = loc["attributes"]
        ids.setdefault(a["locale"], {})["versionLocalization"] = loc.get("id")
        f = out.setdefault(a["locale"], {})
        for api, name in VERSION_FIELDS.items():
            if a.get(api):
                f[name] = a[api]
    groups = get(f"/v1/apps/{app_id}/subscriptionGroups")["data"]
    snap["subscriptionGroups"] = []
    for g in groups:
        entry = {"id": g["id"], "ref": g["attributes"].get("referenceName"), "subscriptions": []}
        snap["subscriptionGroups"].append(entry)
        for loc in get(f"/v1/subscriptionGroups/{g['id']}/subscriptionGroupLocalizations")["data"]:
            a = loc["attributes"]
            ids.setdefault(a["locale"], {})["groupLocalization"] = loc.get("id")
            out.setdefault(a["locale"], {})["subscription_group_name"] = a.get("name", "")
        for sub in get(f"/v1/subscriptionGroups/{g['id']}/subscriptions")["data"]:
            entry["subscriptions"].append(sub["id"])
            for loc in get(f"/v1/subscriptions/{sub['id']}/subscriptionLocalizations")["data"]:
                a = loc["attributes"]
                ids.setdefault(a["locale"], {})["subscriptionLocalization"] = loc.get("id")
                f = out.setdefault(a["locale"], {})
                f["subscription_name"] = a.get("name", "")
                f["subscription_description"] = a.get("description", "")
    snap["ids"] = ids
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
        get = Api(c["BRISTLENOSE_ASC_KEY_ID"], c["BRISTLENOSE_ASC_ISSUER_ID"], kf).get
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


# ---------------------------------------------------------------------------- push

SUB_FIELDS = ["subscription_group_name", "subscription_name", "subscription_description"]
# [U] The subscription write paths are Apple's v1 resources as read back by pull; verify
# against the API reference before the first `push --subscriptions`.
RESOURCES = {
    "appInfoLocalization": ("/v1/appInfoLocalizations", "appInfoLocalizations"),
    "versionLocalization": ("/v1/appStoreVersionLocalizations", "appStoreVersionLocalizations"),
    "groupLocalization": ("/v1/subscriptionGroupLocalizations", "subscriptionGroupLocalizations"),
    "subscriptionLocalization": ("/v1/subscriptionLocalizations", "subscriptionLocalizations"),
}


def _changed(want: dict, have: dict, keys: list[str]) -> list[str]:
    return [k for k in keys if k in want and want[k] != have.get(k)]


def plan_push(
    want: dict[str, dict[str, str]],
    have: dict[str, dict[str, str]],
    snap: dict,
    only: str | None = None,
    subscriptions: bool = False,
) -> tuple[list[dict], list[str]]:
    """What a push would send, and what it refuses to send, with the reason in words.

    Refusals follow App Store Connect's own rules so the push never asks for what Apple
    will reject: a version's listing is editable only while it is being prepared or after a
    rejection; while it is in review or on sale only promotional text may change; a new
    language can be added only to an editable version; an update needs What's New in
    every language. Nothing is ever deleted and nothing is submitted."""
    ops: list[dict] = []
    refused: list[str] = []
    ids = snap.get("ids", {})
    v_state = snap["version"]["state"]
    v_edit = v_state in EDITABLE
    i_edit = snap["appInfo"]["state"] in EDITABLE
    ver = snap["version"]["versionString"]
    info_keys = list(APP_INFO_FIELDS.values())
    ver_keys = list(VERSION_FIELDS.values())
    for loc in sorted(want):
        if only and loc != only:
            continue
        w, h, i = want[loc], have.get(loc, {}), ids.get(loc, {})
        # App info: name, subtitle, privacy URL.
        keys = _changed(w, h, info_keys)
        if keys:
            if not i_edit:
                refused.append(
                    f"{loc}: {', '.join(keys)} can only change while the app info is being "
                    f"prepared (it is {snap['appInfo']['state']})"
                )
            else:
                ops.append(_op("appInfoLocalization", loc, w, keys, i, APP_INFO_FIELDS, snap))
        # Version: description, keywords, promotional text, URLs, What's New.
        if v_edit and snap.get("hasLiveVersion") and not w.get("release_notes"):
            refused.append(
                f"{loc}: What's New is empty; {ver} is an update, and App Store Connect "
                "requires it in every language"
            )
        keys = _changed(w, h, ver_keys)
        if keys:
            if v_edit:
                ops.append(_op("versionLocalization", loc, w, keys, i, VERSION_FIELDS, snap))
            elif keys == ["promotional_text"] and i.get("versionLocalization"):
                ops.append(_op("versionLocalization", loc, w, keys, i, VERSION_FIELDS, snap))
            else:
                other = [k for k in keys if k != "promotional_text"] or keys
                refused.append(
                    f"{loc}: {', '.join(other)} cannot change while {ver} is {v_state}; "
                    "only promotional text can (a new language needs an editable version)"
                )
        # Subscription strings: their own step, reviewed separately by Apple.
        if subscriptions:
            groups = snap.get("subscriptionGroups", [])
            subs = [x for g in groups for x in g.get("subscriptions", [])]
            if len(groups) != 1 or len(subs) != 1:
                refused.append(f"{loc}: expected one subscription group with one subscription")
                continue
            keys = _changed(w, h, ["subscription_group_name"])
            if keys:
                ops.append(
                    _op(
                        "groupLocalization",
                        loc,
                        w,
                        keys,
                        i,
                        {"name": "subscription_group_name"},
                        snap,
                        parent=("subscriptionGroup", "subscriptionGroups", groups[0]["id"]),
                    )
                )
            keys = _changed(w, h, ["subscription_name", "subscription_description"])
            if keys:
                ops.append(
                    _op(
                        "subscriptionLocalization",
                        loc,
                        w,
                        keys,
                        i,
                        {"name": "subscription_name", "description": "subscription_description"},
                        snap,
                        parent=("subscription", "subscriptions", subs[0]),
                    )
                )
    return ops, refused


def _op(kind, loc, want, keys, ids, field_map, snap, parent=None) -> dict:
    path, rtype = RESOURCES[kind]
    attrs = {api: want[name] for api, name in field_map.items() if name in keys}
    existing = ids.get(kind)
    if existing:
        body = {"data": {"type": rtype, "id": existing, "attributes": attrs}}
        return {
            "method": "PATCH",
            "path": f"{path}/{existing}",
            "body": body,
            "locale": loc,
            "kind": kind,
            "fields": keys,
        }
    # A new language: send every field this resource holds, not only the changed ones.
    attrs = {api: want[name] for api, name in field_map.items() if name in want}
    attrs["locale"] = loc
    if parent is None:
        parent = {
            "appInfoLocalization": ("appInfo", "appInfos", snap["appInfo"]["id"]),
            "versionLocalization": ("appStoreVersion", "appStoreVersions", snap["version"]["id"]),
        }[kind]
    rel, ptype, pid = parent
    body = {
        "data": {
            "type": rtype,
            "attributes": attrs,
            "relationships": {rel: {"data": {"type": ptype, "id": pid}}},
        }
    }
    return {
        "method": "POST",
        "path": path,
        "body": body,
        "locale": loc,
        "kind": kind,
        "fields": [name for name in field_map.values() if name in want],
    }


class WriteRefusedError(Exception):
    """App Store Connect refused a write; keeps its status and its whole message (an
    HTTPError rebuilt without a body silently reads back as empty)."""

    def __init__(self, code: int, body: str):
        super().__init__(f"HTTP {code}")
        self.code, self.body = code, body


def _existing_id(api, op: dict, snap: dict) -> str | None:
    """The id of the localization `op` tried to create, found under its parent by locale."""
    parent = {
        "appInfoLocalization": f"/v1/appInfos/{snap['appInfo']['id']}/appInfoLocalizations",
        "versionLocalization": f"/v1/appStoreVersions/{snap['version']['id']}"
        "/appStoreVersionLocalizations",
    }.get(op["kind"])
    if parent is None:
        rel = op["body"]["data"].get("relationships", {})
        for name, path in (
            ("subscriptionGroup", "/v1/subscriptionGroups/{}/subscriptionGroupLocalizations"),
            ("subscription", "/v1/subscriptions/{}/subscriptionLocalizations"),
        ):
            if name in rel:
                parent = path.format(rel[name]["data"]["id"])
    if parent is None:
        return None
    for item in api.get(parent)["data"]:
        if item["attributes"].get("locale") == op["locale"]:
            return item["id"]
    return None


def _latest_snapshot(live: Path) -> dict | None:
    snaps = sorted((live.parent / "snapshots").glob("pull-*.json"))
    return load_json(snaps[-1], None) if snaps else None


def cmd_push(
    d: Path,
    live: Path,
    only: str | None,
    apply: bool,
    subscriptions: bool = False,
    api=None,
    version: str | None = None,
) -> int:
    """Dry run by default. With --apply, writes, then reads back and compares.

    --apply also needs --version naming the version being written to: a rejected version
    is editable, so without it a push could fold the whole localisation into a
    resubmission nobody meant to change (1 Dec 2026, a test reached the real API this way
    and only the key's lack of write permission stopped it)."""
    last = _latest_snapshot(live)
    if last is None or not live.exists():
        print("push: no earlier pull to compare against; run `pull` and `diff` first")
        return 1
    c = conf()
    if api is None:
        need = ("BRISTLENOSE_ASC_KEY_ID", "BRISTLENOSE_ASC_ISSUER_ID", "BRISTLENOSE_ASC_APPLE_ID")
        if any(not c.get(k) for k in need):
            print("push: App Store Connect key not configured: cannot look")
            return 3
        kf = Path.home() / ".private_keys" / f"AuthKey_{c['BRISTLENOSE_ASC_KEY_ID']}.p8"
        api = Api(c["BRISTLENOSE_ASC_KEY_ID"], c["BRISTLENOSE_ASC_ISSUER_ID"], kf)
    app_id = c.get("BRISTLENOSE_ASC_APPLE_ID", "APP")
    try:
        have, snap = fetch(api.get, app_id)
    except (urllib.error.HTTPError, urllib.error.URLError) as e:
        print(f"push: could not read App Store Connect ({e}): cannot look")
        return 3
    # Write only on top of what was last reviewed: if the version moved on, or someone
    # edited the listing in the web page since the pull, stop.
    if last.get("version", {}).get("id") != snap["version"]["id"]:
        print(
            f"push: the version changed since the last pull (now {snap['version']['versionString']}"
            f" {snap['version']['state']}); run `pull` and `diff` again"
        )
        return 1
    pulled = last.get("listing", {})
    drift = [
        f"{loc}.{k}"
        for loc in sorted(set(pulled) | set(have))
        for k in FIELDS
        if pulled.get(loc, {}).get(k) != have.get(loc, {}).get(k)
    ]
    if drift:
        print("push: the live listing changed since the last pull, so nothing was written:")
        print("  " + ", ".join(drift[:20]) + (" …" if len(drift) > 20 else ""))
        print("  run `pull`, check `diff`, then push again")
        return 1
    want = resolved(d)
    if not subscriptions:
        want = {loc: {k: v for k, v in f.items() if k not in SUB_FIELDS} for loc, f in want.items()}
    ops, refused = plan_push(want, have, snap, only, subscriptions)
    v = snap["version"]
    print(f"version {v['versionString']} {v['state']}; app info {snap['appInfo']['state']}")
    for op in ops:
        print(f"  {op['method']:5} {op['locale']:8} {op['kind']:24} {', '.join(op['fields'])}")
    for r in refused:
        print(f"  REFUSED {r}")
    if refused:
        print(f"\n{len(refused)} refused: nothing was written. Fix them, or narrow with --only.")
        return 1
    if not ops:
        print("\nnothing to write")
        return 0
    if not apply:
        print(
            f"\n{len(ops)} write(s) planned. Dry run: nothing was written. To write: "
            f"--apply --version {v['versionString']}"
        )
        return 0
    if version != v["versionString"]:
        print(
            f"\npush: --apply writes to {v['versionString']} ({v['state']}); name it to confirm: "
            f"--apply --version {v['versionString']}. Nothing was written."
        )
        return 1
    receipt = {"version": v, "ops": [], "when": dt.datetime.now().isoformat(timespec="seconds")}
    snaps = live.parent / "snapshots"
    snaps.mkdir(parents=True, exist_ok=True)
    out = snaps / f"push-{dt.datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    failed = None
    for op in ops:
        try:
            try:
                api.send(op["method"], op["path"], op["body"])
            except urllib.error.HTTPError as e:
                body = e.read().decode("utf-8", "replace") if hasattr(e, "read") else ""
                # Adding a language to the app info makes Apple create that language's
                # version localization too (1 Dec 2026: POST ca versionLocalization -> 409
                # "Entity with locale: ca already exist"). It exists, so write into it.
                if not (op["method"] == "POST" and e.code == 409 and "DUPLICATE" in body):
                    raise WriteRefusedError(e.code, body) from e
                existing = _existing_id(api, op, snap)
                if not existing:
                    raise WriteRefusedError(e.code, body) from e
                attrs = {k: v for k, v in op["body"]["data"]["attributes"].items() if k != "locale"}
                rtype = op["body"]["data"]["type"]
                path = f"{RESOURCES[op['kind']][0]}/{existing}"
                api.send(
                    "PATCH", path, {"data": {"type": rtype, "id": existing, "attributes": attrs}}
                )
                op = {**op, "method": "PATCH", "path": path, "note": "existed (Apple created it)"}
            receipt["ops"].append(
                {
                    k: op[k]
                    for k in ("method", "path", "locale", "kind", "fields", "note")
                    if k in op
                }
            )
        except WriteRefusedError as e:
            failed = f"{op['method']} {op['locale']} {op['kind']}: HTTP {e.code} {e.body[:600]}"
            break
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:600] if e.fp is not None else ""
            failed = f"{op['method']} {op['locale']} {op['kind']}: HTTP {e.code} {detail}"
            break
    receipt["failed"] = failed
    out.write_text(json.dumps(receipt, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    done = len(receipt["ops"])
    if failed:
        print(f"\nstopped after {done} of {len(ops)} writes: {failed}\nreceipt: {out}")
        return 1
    # Read back and compare: a 2xx is not proof the text landed as sent.
    after, snap2 = fetch(api.get, app_id)
    write_tree(live, after)
    (snaps / f"pull-{dt.datetime.now().strftime('%Y%m%d-%H%M%S')}.json").write_text(
        json.dumps(snap2, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    wrong = [
        f"{op['locale']}.{k}"
        for op in ops
        for k in op["fields"]
        if after.get(op["locale"], {}).get(k) != want[op["locale"]].get(k)
    ]
    if wrong:
        print(f"\nwrote {done}, but these read back different: {', '.join(wrong)}\nreceipt: {out}")
        return 1
    print(f"\nwrote {done} and read every field back as sent. receipt: {out}")
    return 0


# ---------------------------------------------------------------------------- shots

SHOTS = LISTING.parent / "submission-screenshots"
DISPLAY = "APP_DESKTOP"  # Mac App Store screenshots
Putter = Callable[[str, str, list, bytes], None]  # (method, url, headers, data)


def _http_put(method: str, url: str, headers: list, data: bytes) -> None:
    """Upload one part to Apple's blob store. The URL is signed and time-limited: no JWT."""
    req = urllib.request.Request(url, data=data, method=method)
    for h in headers:
        req.add_header(h["name"], h["value"])
    with urllib.request.urlopen(req, timeout=120) as resp:
        resp.read()


def upload_name(loc: str, f: Path) -> str:
    """The name App Store Connect stores for a frame: ASCII, so Unicode normalisation on
    Apple's side cannot make the order check misread an accented or CJK file name."""
    return f"{loc}-{f.name[:2]}.png"


def local_shots(shots: Path, loc: str) -> list[Path]:
    return sorted((shots / loc).glob("[0-9][0-9]-*.png"))


def plan_shots(
    api, snap: dict, shots: Path, locs: list[str], replace: bool = False
) -> tuple[list[dict], list[str], list[str]]:
    """Per locale: upload the frames into a new Mac screenshot set, skip a locale whose set
    already holds exactly these files, refuse anything that would need a delete."""
    plans, refused, skipped = [], [], []
    ids = snap.get("ids", {})
    if snap["version"]["state"] not in EDITABLE:
        v = snap["version"]
        return (
            [],
            [
                f"screenshots can only change while {v['versionString']} is editable "
                f"(it is {v['state']})"
            ],
            [],
        )
    for loc in locs:
        files = local_shots(shots, loc)
        if not files:
            continue
        if len(files) > 10:
            refused.append(f"{loc}: {len(files)} frames; the store takes at most 10")
            continue
        vl = ids.get(loc, {}).get("versionLocalization")
        if not vl:
            refused.append(
                f"{loc}: no version localization on App Store Connect yet: push the text first"
            )
            continue
        sets = api.get(f"/v1/appStoreVersionLocalizations/{vl}/appScreenshotSets")["data"]
        mac = [x for x in sets if x["attributes"].get("screenshotDisplayType") == DISPLAY]
        if mac:
            have = api.get(f"/v1/appScreenshotSets/{mac[0]['id']}/appScreenshots")["data"]
            names = [x["attributes"].get("fileName") for x in have]
            sums = [x["attributes"].get("sourceFileChecksum") for x in have]
            want = [upload_name(loc, f) for f in files]
            md5s = [hashlib.md5(f.read_bytes()).hexdigest() for f in files]
            if names == want and sums == md5s:
                skipped.append(loc)
            elif not have:
                plans.append({"locale": loc, "set": mac[0]["id"], "vl": vl, "files": files})
            elif replace:
                old = [
                    {
                        "id": x["id"],
                        "fileName": x["attributes"].get("fileName"),
                        "sourceFileChecksum": x["attributes"].get("sourceFileChecksum"),
                    }
                    for x in have
                ]
                plans.append(
                    {"locale": loc, "set": mac[0]["id"], "vl": vl, "files": files, "replace": old}
                )
            else:
                refused.append(
                    f"{loc}: its Mac screenshot set already holds {len(have)} other screenshot(s); "
                    "replacing them needs a delete, which this tool never does (remove them in "
                    "App Store Connect first)"
                )
            continue
        plans.append({"locale": loc, "set": None, "vl": vl, "files": files})
    return plans, refused, skipped


def upload_set(api, put: Putter, plan: dict, sleep=None, wait_s: int = 300) -> list[str]:
    """Create the set if needed, then reserve, upload, commit and confirm each frame in
    order. Returns problems (empty when every frame reached COMPLETE)."""
    set_id = plan["set"]
    if set_id is None:
        body = {
            "data": {
                "type": "appScreenshotSets",
                "attributes": {"screenshotDisplayType": DISPLAY},
                "relationships": {
                    "appStoreVersionLocalization": {
                        "data": {"type": "appStoreVersionLocalizations", "id": plan["vl"]}
                    }
                },
            }
        }
        set_id = api.send("POST", "/v1/appScreenshotSets", body)["data"]["id"]
    shot_ids = []
    for f in plan["files"]:
        data = f.read_bytes()
        body = {
            "data": {
                "type": "appScreenshots",
                "attributes": {"fileName": upload_name(plan["locale"], f), "fileSize": len(data)},
                "relationships": {
                    "appScreenshotSet": {"data": {"type": "appScreenshotSets", "id": set_id}}
                },
            }
        }
        res = api.send("POST", "/v1/appScreenshots", body)["data"]
        for op in res["attributes"]["uploadOperations"]:
            part = data[op["offset"] : op["offset"] + op["length"]]
            put(op["method"], op["url"], op.get("requestHeaders", []), part)
        commit = {
            "data": {
                "type": "appScreenshots",
                "id": res["id"],
                "attributes": {
                    "uploaded": True,
                    "sourceFileChecksum": hashlib.md5(data).hexdigest(),
                },
            }
        }
        api.send("PATCH", f"/v1/appScreenshots/{res['id']}", commit)
        shot_ids.append((res["id"], upload_name(plan["locale"], f)))
    # Processing is asynchronous: wait for every frame to reach a final state.
    problems, waited = [], 0
    pending = dict(shot_ids)
    while pending and waited <= wait_s:
        for sid in list(pending):
            st = api.get(f"/v1/appScreenshots/{sid}")["data"]["attributes"]["assetDeliveryState"]
            if st["state"] == "COMPLETE":
                del pending[sid]
            elif st["state"] == "FAILED":
                problems.append(f"{plan['locale']} {pending.pop(sid)}: FAILED {st.get('errors')}")
        if pending:
            (sleep or time.sleep)(5)
            waited += 5
    problems += [
        f"{plan['locale']} {n}: still processing after {wait_s}s" for n in pending.values()
    ]
    got = [
        x["attributes"].get("fileName")
        for x in api.get(f"/v1/appScreenshotSets/{set_id}/appScreenshots")["data"]
    ]
    if got != [upload_name(plan["locale"], f) for f in plan["files"]]:
        problems.append(f"{plan['locale']}: order on App Store Connect is {got}")
    return problems


def cmd_shots(
    shots: Path,
    only: str | None,
    apply: bool,
    version: str | None = None,
    api=None,
    put: Putter | None = None,
    live: Path | None = None,
    replace: bool = False,
) -> int:
    """Upload each locale's frames from submission-screenshots/<locale>/ as its Mac set.

    Dry run by default; --apply --version X.Y.Z uploads to that version only. en-GB (the
    submitted set) and locales without frames are left alone; nothing is deleted unless --replace
    is given, which swaps a locale's existing frames for these (and then only with --apply)."""
    c = conf()
    if api is None:
        need = ("BRISTLENOSE_ASC_KEY_ID", "BRISTLENOSE_ASC_ISSUER_ID", "BRISTLENOSE_ASC_APPLE_ID")
        if any(not c.get(k) for k in need):
            print("shots: App Store Connect key not configured: cannot look")
            return 3
        kf = Path.home() / ".private_keys" / f"AuthKey_{c['BRISTLENOSE_ASC_KEY_ID']}.p8"
        api = Api(c["BRISTLENOSE_ASC_KEY_ID"], c["BRISTLENOSE_ASC_ISSUER_ID"], kf)
    put = put or _http_put
    try:
        _, snap = fetch(api.get, c.get("BRISTLENOSE_ASC_APPLE_ID", "APP"))
    except (urllib.error.HTTPError, urllib.error.URLError) as e:
        print(f"shots: could not read App Store Connect ({e}): cannot look")
        return 3
    locs = (
        sorted(
            p.name
            for p in shots.iterdir()
            if p.is_dir()
            and (p.name != "en-GB" or (replace and only == "en-GB"))
            and (not only or p.name == only)
        )
        if shots.exists()
        else []
    )
    plans, refused, skipped = plan_shots(api, snap, shots, locs, replace)
    v = snap["version"]
    print(f"version {v['versionString']} {v['state']}")
    for pl in plans:
        how = "new set" if pl["set"] is None else "empty set"
        if pl.get("replace"):
            gone = ", ".join(str(o["fileName"]) for o in pl["replace"])
            print(
                f"  REPLACE {pl['locale']:8} delete {len(pl['replace'])} ({gone}), "
                f"then upload {len(pl['files'])} frames"
            )
        else:
            print(f"  UPLOAD {pl['locale']:8} {how}: {len(pl['files'])} frames")
    for loc in skipped:
        print(f"  same   {loc:8} already holds these frames")
    for r in refused:
        print(f"  REFUSED {r}")
    if refused:
        print(f"\n{len(refused)} refused: nothing was uploaded.")
        return 1
    if not plans:
        print("\nnothing to upload")
        return 0
    n = sum(len(pl["files"]) for pl in plans)
    if not apply:
        print(
            f"\n{n} frame(s) in {len(plans)} locale(s) planned. Dry run: nothing was uploaded. "
            f"To upload: --apply --version {v['versionString']}"
        )
        return 0
    if version != v["versionString"]:
        print(
            f"\nshots: --apply uploads to {v['versionString']} ({v['state']}); name it to confirm: "
            f"--apply --version {v['versionString']}. Nothing was uploaded."
        )
        return 1
    receipt = {
        "version": v,
        "locales": [],
        "problems": [],
        "when": dt.datetime.now().isoformat(timespec="seconds"),
    }
    out_dir = (live or DEFAULT_LIVE).parent / "snapshots"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"shots-{dt.datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    for pl in plans:
        try:
            if pl.get("replace"):
                # Save what is about to go, then delete, then upload. The receipt records what was
                # removed (names and checksums); it cannot restore it. A failed upload after the
                # delete leaves this locale with no frames: re-run the upload.
                receipt["locales"].append({"locale": pl["locale"], "removed": pl["replace"]})
                out.write_text(json.dumps(receipt, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
                for o in pl["replace"]:
                    api.send("DELETE", f"/v1/appScreenshots/{o['id']}", None)
            probs = upload_set(api, put, pl)
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300] if hasattr(e, "read") else ""
            probs = [f"{pl['locale']}: HTTP {e.code} {detail}"]
        receipt["locales"].append(
            {"locale": pl["locale"], "frames": [f.name for f in pl["files"]], "problems": probs}
        )
        receipt["problems"] += probs
        print(f"  {pl['locale']:8} {'ok' if not probs else 'PROBLEM: ' + '; '.join(probs)}")
        if probs:
            break
    out.write_text(json.dumps(receipt, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    if receipt["problems"]:
        print(f"\nstopped: {len(receipt['problems'])} problem(s). receipt: {out}")
        return 1
    print(f"\nuploaded {n} frames; every one reached COMPLETE in order. receipt: {out}")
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
    if cmd == "shots":
        return cmd_shots(
            Path(opt("--shots", str(SHOTS))),
            only,
            apply="--apply" in rest,
            version=opt("--version", None),
            live=Path(live),
            replace="--replace" in rest,
        )
    if cmd == "push":
        return cmd_push(
            Path(d),
            Path(live),
            only,
            apply="--apply" in rest,
            subscriptions="--subscriptions" in rest,
            version=opt("--version", None),
        )
    print(f"unknown command {cmd}")
    return 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
