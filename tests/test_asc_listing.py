"""scripts/asc-listing.py: each gate rejects what it claims to, and pull/diff never write upstream.

A gate that cannot fail is not a gate, so every rule is shown failing on a mutated locale
and passing on the clean one.
"""

import importlib.util
import json
import re
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "asc-listing.py"
spec = importlib.util.spec_from_file_location("asc_listing", SCRIPT)
assert spec and spec.loader
asc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(asc)


@pytest.fixture(autouse=True)
def no_real_app_store_connect(monkeypatch):
    """No test may reach App Store Connect. On 1 Dec 2026 a test that called
    main(["push", "--apply"]) without a fake did, and only the key's missing write
    permission stopped 49 writes. Credentials are blanked and the network refuses."""

    def refuse(*a, **k):
        raise AssertionError("a test tried to reach the network")

    monkeypatch.setattr(asc, "conf", dict)
    monkeypatch.setattr(asc.urllib.request, "urlopen", refuse)
    monkeypatch.setattr(asc, "DEFAULT_DIR", Path("/nonexistent/metadata"))
    monkeypatch.setattr(asc, "DEFAULT_LIVE", Path("/nonexistent/live"))


REF = {
    "name": "Bristlenose",
    "subtitle": "User Research Analysis",
    "keywords": "interview,transcript,quote",
    "promotional_text": "Drop in user interviews.",
    "description": (
        "Bristlenose is for people who run user research interviews, every week.\n\n"
        "Bring your own AI provider: Claude, ChatGPT or Gemini, billed to you separately.\n\n"
        "Terms of Use: https://bristlenose.app/terms.html"
    ),
}
DE = {
    "name": "Bristlenose",
    "subtitle": "Analyse von Nutzerforschung",
    "keywords": "Interview,Transkript,Zitat",
    "promotional_text": "Interviews hineinziehen.",
    "description": (
        "Bristlenose ist für alle, die regelmäßig Interviews in der Nutzerforschung führen.\n\n"
        "Bringen Sie Ihren eigenen KI-Anbieter mit: Claude, ChatGPT oder Gemini.\n\n"
        "Nutzungsbedingungen: https://bristlenose.app/terms.html"
    ),
}
CFG = {
    "reference": "en-GB",
    "verbatim": ["Claude", "ChatGPT", "Gemini", "https://bristlenose.app/terms.html"],
    "marks": ["claude", "chatgpt", "gemini", "zoom"],
}


def tree(tmp_path: Path, locs: dict, aliases=None, sources=True, fixed=None) -> Path:
    d = tmp_path / "metadata"
    for loc, fields in locs.items():
        (d / loc).mkdir(parents=True)
        for k, v in fields.items():
            (d / loc / f"{k}.txt").write_text(v + "\n", encoding="utf-8")
    (d / "listing.json").write_text(json.dumps(CFG), encoding="utf-8")
    if aliases:
        (d / "aliases.json").write_text(json.dumps(aliases), encoding="utf-8")
    if sources:
        for loc in locs:
            if loc != "en-GB":
                asc.stamp_sources(d, loc, list(REF))
    for loc, lines in (fixed or {}).items():
        (d / loc / "fixed.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return d


def gates(loc_fields: dict, *, is_ref=False, fixed=(), source=None, ref=REF) -> list[str]:
    src = source if source is not None else {k: asc.sha(v) for k, v in ref.items()}
    return [
        m
        for lv, m in asc.check_locale("x", loc_fields, ref, CFG, src, list(fixed), is_ref)
        if lv == "FAIL"
    ]


def test_clean_reference_and_translation_pass():
    assert gates(REF, is_ref=True) == []
    assert gates(DE) == []


@pytest.mark.parametrize(
    "field,value,expect",
    [
        ("description", "", "description is missing"),
        ("keywords", "", "keywords is missing"),
        ("subtitle", "x" * 31, "subtitle is 31/30"),
        ("promotional_text", "x" * 171, "promotional_text is 171/170"),
        ("keywords", ",".join(["abcdefghi"] * 11), "/100 bytes"),
        ("keywords", "ab,Interview", "keyword 'ab' must be longer"),
        ("keywords", "Interview,interview", "duplicate keywords"),
        ("keywords", "Bristlenose,Interview", "repeats the app name"),
        ("subtitle", "Für Zoom-Interviews", "subtitle names a third party: zoom"),
        ("keywords", "Interview,ChatGPT", "keywords names a third party"),
        ("promotional_text", "Nur 9,99 € im Monat", "contains a specific price"),
        ("description", DE["description"] + "\n<b>neu</b>", "contains HTML"),
        ("subtitle", "Analyse {{size}}", "placeholder"),
    ],
)
def test_each_gate_fails_its_mutation(field, value, expect):
    assert any(expect in m for m in gates({**DE, field: value})), gates({**DE, field: value})


def test_two_character_cjk_keyword_is_a_word_not_a_fault():
    ja = {**DE, "keywords": "取材,インタビュー,文字起こし"}
    assert not any("keyword" in m for m in gates(ja))
    assert any("'UX'" in m for m in gates({**DE, "keywords": "UX,Interview"}))


def test_cjk_keywords_are_counted_in_bytes():
    ja = {**DE, "keywords": ",".join(["インタビュー"] * 6)}  # 6 x 18 bytes + 5 commas = 113
    assert any("113/100 bytes" in m for m in gates(ja))


def test_a_verbatim_token_must_survive_translation():
    de = {**DE, "description": DE["description"].replace("ChatGPT", "Chat-GPT")}
    assert any("lacks 'ChatGPT' verbatim" in m for m in gates(de))


def test_a_url_must_survive_translation():
    de = {**DE, "description": DE["description"].replace("terms.html", "agb.html")}
    assert any("terms.html" in m for m in gates(de))


def test_the_approved_fixed_sentence_must_be_present_exactly():
    s = "Das Abonnement verlängert sich automatisch."
    assert gates({**DE, "description": DE["description"] + "\n\n" + s}, fixed=[s]) == []
    assert any("fixed sentence" in m for m in gates(DE, fixed=[s]))


def test_a_paragraph_left_in_english_fails():
    de = {**DE, "description": REF["description"].split("\n\n")[0] + "\n\n" + DE["description"]}
    assert any("left in the reference language" in m for m in gates(de))


def test_a_changed_reference_marks_the_translation_stale():
    ref2 = {**REF, "promotional_text": "Drop in user interviews today."}
    stale = gates(DE, ref=ref2, source={k: asc.sha(v) for k, v in REF.items()})
    assert any("promotional_text is stale" in m for m in stale)
    assert not any("description is stale" in m for m in stale)  # per field, not per locale


def test_leftover_english_in_a_non_latin_script_is_flagged():
    ja = {
        **DE,
        "description": "Bristlenose は便利です。\n\nThis whole sentence was never translated at all, sadly.",
    }
    res = asc.check_locale("ja", ja, REF, CFG, {}, [], False)
    assert any(lv == "WARN" and "Latin letters" in m for lv, m in res)


def test_check_command_passes_a_clean_tree_and_fails_a_bad_alias(tmp_path, capsys):
    d = tree(tmp_path, {"en-GB": REF, "de-DE": DE}, aliases={"en-US": "en-GB"})
    assert asc.cmd_check(d, None) == 0
    (d / "en-US").mkdir()
    (d / "en-US" / "subtitle.txt").write_text("Something else\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="keywords only"):
        asc.cmd_check(d, None)


def test_alias_may_override_keywords_only(tmp_path):
    d = tree(tmp_path, {"en-GB": REF}, aliases={"en-US": "en-GB"})
    (d / "en-US").mkdir()
    (d / "en-US" / "keywords.txt").write_text("interview,transcript,usability\n", encoding="utf-8")
    got = asc.resolved(d)
    assert got["en-US"]["keywords"] == "interview,transcript,usability"
    assert got["en-US"]["description"] == REF["description"]


def test_status_reports_stale_fields(tmp_path, capsys):
    d = tree(tmp_path, {"en-GB": REF, "de-DE": DE})
    assert asc.cmd_status(d) == 0
    (d / "en-GB" / "subtitle.txt").write_text("Interview analysis\n", encoding="utf-8")
    assert asc.cmd_status(d) == 1
    assert "stale: subtitle" in capsys.readouterr().out


def test_diff_creates_updates_and_never_deletes(tmp_path, capsys):
    d = tree(tmp_path, {"en-GB": REF, "de-DE": DE})
    live = tmp_path / "live"
    asc.write_tree(
        live, {"en-GB": {**REF, "subtitle": "Old subtitle"}, "fr-FR": {"name": "Bristlenose"}}
    )
    assert asc.cmd_diff(d, live, None) == 1
    out = capsys.readouterr().out
    assert "de-DE    CREATE" in out
    en_gb = re.split(r"\n  \S", out.split("en-GB    UPDATE")[1])[0]
    assert "subtitle:" in en_gb and "description:" not in en_gb  # only what changed
    assert "fr-FR    live only: kept" in out
    assert "Nothing was written" in out


def test_diff_with_nothing_to_change_exits_clean(tmp_path, capsys):
    d = tree(tmp_path, {"en-GB": REF})
    live = tmp_path / "live"
    asc.write_tree(live, {"en-GB": REF})
    assert asc.cmd_diff(d, live, None) == 0


def fake_api(version_state="WAITING_FOR_REVIEW"):
    seen = []

    def get(path):
        seen.append(path)
        if path.startswith("/v1/apps/APP?"):
            return {"data": {"id": "APP", "attributes": {"primaryLocale": "en-GB"}}}
        if path.endswith("/appInfos"):
            return {
                "data": [
                    {"id": "I1", "attributes": {"state": "READY_FOR_DISTRIBUTION"}},
                    {"id": "I2", "attributes": {"state": "PREPARE_FOR_SUBMISSION"}},
                ]
            }
        if "/appInfos/" in path:
            return {
                "data": [
                    {
                        "attributes": {
                            "locale": "en-GB",
                            "name": "Bristlenose",
                            "subtitle": "S",
                            "privacyPolicyUrl": "https://x/p",
                        }
                    }
                ]
            }
        if "/appStoreVersions?" in path:
            return {
                "data": [
                    {
                        "id": "V1",
                        "attributes": {"versionString": "0.49.0", "appVersionState": version_state},
                    }
                ]
            }
        if "/appStoreVersions/" in path:
            return {
                "data": [
                    {
                        "attributes": {
                            "locale": "en-GB",
                            "description": "D",
                            "keywords": "k1,k2",
                            "promotionalText": "P",
                            "whatsNew": None,
                        }
                    }
                ]
            }
        if path.endswith("/subscriptionGroups"):
            return {"data": [{"id": "G1", "attributes": {"referenceName": "Bristlenose"}}]}
        if path.endswith("/subscriptionGroupLocalizations"):
            return {"data": [{"attributes": {"locale": "en-GB", "name": "Bristlenose"}}]}
        if path.endswith("/subscriptions"):
            return {"data": [{"id": "S1", "attributes": {}}]}
        if path.endswith("/subscriptionLocalizations"):
            return {
                "data": [
                    {"attributes": {"locale": "en-GB", "name": "Monthly", "description": "Analyse"}}
                ]
            }
        raise AssertionError(path)

    return get, seen


def test_fetch_maps_fields_and_prefers_the_appinfo_being_edited():
    get, seen = fake_api()
    data, snap = asc.fetch(get, "APP")
    assert snap["appInfo"]["id"] == "I2"
    assert data["en-GB"] == {
        "name": "Bristlenose",
        "subtitle": "S",
        "privacy_url": "https://x/p",
        "description": "D",
        "keywords": "k1,k2",
        "promotional_text": "P",
        "subscription_group_name": "Bristlenose",
        "subscription_name": "Monthly",
        "subscription_description": "Analyse",
    }
    assert "release_notes" not in data["en-GB"]


def test_pull_writes_only_the_live_tree_and_a_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(asc, "conf", lambda: {"BRISTLENOSE_ASC_APPLE_ID": "APP"})
    get, seen = fake_api()
    assert asc.cmd_pull(tmp_path / "live", get) == 0
    assert (tmp_path / "live" / "en-GB" / "keywords.txt").read_text(encoding="utf-8") == "k1,k2\n"
    assert list((tmp_path / "snapshots").glob("pull-*.json"))
    assert all(p.startswith("/v") for p in seen)  # GETs only: the getter has no other verb


def test_urls_are_carried_from_the_reference_into_every_locale(tmp_path):
    d = tree(tmp_path, {"en-GB": {**REF, "support_url": "https://x/support"}, "de-DE": DE})
    assert asc.resolved(d)["de-DE"]["support_url"] == "https://x/support"
    (d / "de-DE" / "support_url.txt").write_text("https://x/de/support\n", encoding="utf-8")
    assert asc.resolved(d)["de-DE"]["support_url"] == "https://x/de/support"  # its own wins


def test_a_keyword_sharing_a_stem_with_the_subtitle_is_flagged():
    it = {**DE, "subtitle": "Analisi di interviste utente", "keywords": "intervista,trascrizione"}
    res = asc.check_locale("it", it, REF, CFG, {}, [], False)
    assert any(
        lv == "WARN" and "'intervista' shares a stem with 'interviste'" in m for lv, m in res
    )
    assert not any(
        "shares a stem" in m for _, m in asc.check_locale("de", DE, REF, CFG, {}, [], False)
    )


def test_a_compound_sharing_only_its_first_element_is_not_a_duplicate():
    da = {**DE, "subtitle": "Analyse af brugerinterviews", "keywords": "brugertest,kvalitativ"}
    assert not any(
        "shares a stem" in m for _, m in asc.check_locale("da", da, REF, CFG, {}, [], False)
    )


def test_an_alias_with_its_own_keywords_still_takes_its_urls_from_its_source(tmp_path):
    d = tree(tmp_path, {"en-GB": {**REF, "support_url": "https://x/s"}}, aliases={"en-US": "en-GB"})
    (d / "en-US").mkdir()
    (d / "en-US" / "keywords.txt").write_text("interview,synthesis,insights\n", encoding="utf-8")
    got = asc.resolved(d)["en-US"]
    assert got["keywords"] == "interview,synthesis,insights"
    assert got["support_url"] == "https://x/s"


def test_changing_the_reference_keywords_does_not_stale_a_translation(tmp_path, capsys):
    d = tree(tmp_path, {"en-GB": REF, "de-DE": DE})
    # A translation stamped before keywords stopped being tracked still holds their hash.
    src = json.loads((d / "de-DE" / "source.json").read_text(encoding="utf-8"))
    src["keywords"] = asc.sha(REF["keywords"])
    (d / "de-DE" / "source.json").write_text(json.dumps(src), encoding="utf-8")
    (d / "en-GB" / "keywords.txt").write_text("interview,usability,UXR\n", encoding="utf-8")
    assert asc.cmd_status(d) == 0
    assert not any(
        "stale" in m
        for _, m in asc.check_locale("de", DE, {**REF, "keywords": "x,y,z"}, CFG, src, [], False)
    )
    assert "stale" not in capsys.readouterr().out


# ---------------------------------------------------------------------------- push


class FakeASC:
    """An in-memory App Store Connect: enough of the API for fetch and push, and a log of
    every write so a test can say exactly what was sent."""

    def __init__(
        self,
        version_state="PREPARE_FOR_SUBMISSION",
        info_state="PREPARE_FOR_SUBMISSION",
        live_version=False,
        fail_on=None,
    ):
        self.version_state, self.info_state = version_state, info_state
        self.live_version, self.fail_on = live_version, fail_on
        self.sent: list[tuple[str, str, dict]] = []
        self.info = {"en-GB": ("I-en", {"name": "Bristlenose", "subtitle": "S"})}
        self.ver = {
            "en-GB": ("V-en", {"description": "D", "keywords": "k1,k2", "promotionalText": "P"})
        }
        self.sub = {"en-GB": ("SL-en", {"name": "Monthly", "description": "Analyse"})}
        self.n = 0

    def get(self, path):
        if path.startswith("/v1/apps/APP?"):
            return {"data": {"id": "APP", "attributes": {"primaryLocale": "en-GB"}}}
        if path.endswith("/appInfos"):
            return {"data": [{"id": "INFO", "attributes": {"state": self.info_state}}]}
        if path.endswith("/appInfoLocalizations"):
            return {
                "data": [
                    {"id": i, "attributes": {"locale": loc, **a}}
                    for loc, (i, a) in self.info.items()
                ]
            }
        if "/appStoreVersions?" in path:
            vs = [
                {
                    "id": "VER",
                    "attributes": {
                        "versionString": "0.50.0",
                        "appVersionState": self.version_state,
                    },
                }
            ]
            if self.live_version:
                vs.append(
                    {
                        "id": "OLD",
                        "attributes": {
                            "versionString": "0.49.0",
                            "appVersionState": "READY_FOR_DISTRIBUTION",
                        },
                    }
                )
            return {"data": vs}
        if path.endswith("/appStoreVersionLocalizations"):
            return {
                "data": [
                    {"id": i, "attributes": {"locale": loc, **a}}
                    for loc, (i, a) in self.ver.items()
                ]
            }
        if path.endswith("/subscriptionGroups"):
            return {"data": [{"id": "G1", "attributes": {"referenceName": "B"}}]}
        if path.endswith("/subscriptionGroupLocalizations"):
            return {
                "data": [{"id": "GL-en", "attributes": {"locale": "en-GB", "name": "Bristlenose"}}]
            }
        if path.endswith("/subscriptions"):
            return {"data": [{"id": "S1", "attributes": {}}]}
        if path.endswith("/subscriptionLocalizations"):
            return {
                "data": [
                    {"id": i, "attributes": {"locale": loc, **a}}
                    for loc, (i, a) in self.sub.items()
                ]
            }
        raise AssertionError(path)

    def send(self, method, path, body):
        self.n += 1
        if self.fail_on == self.n:
            import io
            import urllib.error

            raise urllib.error.HTTPError(path, 409, "conflict", {}, io.BytesIO(b'{"errors":[]}'))
        self.sent.append((method, path, body))
        data = body["data"]
        store = (
            self.info
            if "appInfoLocalizations" in path
            else self.ver
            if "appStoreVersionLocalizations" in path
            else self.sub
            if "/subscriptionLocalizations" in path
            else None
        )
        if store is None:
            return {}
        if method == "POST":
            loc = data["attributes"]["locale"]
            store[loc] = (
                f"new-{loc}",
                {k: v for k, v in data["attributes"].items() if k != "locale"},
            )
        else:
            loc = next(loc for loc, (i, _) in store.items() if i == data["id"])
            store[loc][1].update(data["attributes"])
        return {"data": data}


def push_setup(tmp_path, monkeypatch, fake, want):
    """A metadata tree holding `want`, and a live tree plus snapshot from pulling `fake`."""
    monkeypatch.setattr(asc, "conf", lambda: {"BRISTLENOSE_ASC_APPLE_ID": "APP"})
    d = tmp_path / "metadata"
    for loc, fields in want.items():
        (d / loc).mkdir(parents=True)
        for k, v in fields.items():
            (d / loc / f"{k}.txt").write_text(v + "\n", encoding="utf-8")
    (d / "listing.json").write_text(json.dumps({"reference": "en-GB"}), encoding="utf-8")
    live = tmp_path / "live"
    assert asc.cmd_pull(live, fake.get) == 0
    return d, live


EN = {
    "name": "Bristlenose",
    "subtitle": "S",
    "description": "D",
    "keywords": "k1,k2",
    "promotional_text": "P",
}
DE_W = {
    "name": "Bristlenose",
    "subtitle": "Nutzerinterviews auswerten",
    "description": "Beschreibung",
    "keywords": "Interview,Transkription",
    "promotional_text": "Werbetext",
}


def test_push_is_a_dry_run_without_apply(tmp_path, monkeypatch, capsys):
    fake = FakeASC()
    d, live = push_setup(tmp_path, monkeypatch, fake, {"en-GB": EN, "de-DE": DE_W})
    assert asc.cmd_push(d, live, None, apply=False, api=fake) == 0
    assert fake.sent == []
    assert "Dry run: nothing was written" in capsys.readouterr().out


def test_push_creates_a_language_and_reads_it_back(tmp_path, monkeypatch, capsys):
    fake = FakeASC()
    d, live = push_setup(tmp_path, monkeypatch, fake, {"en-GB": EN, "de-DE": DE_W})
    assert asc.cmd_push(d, live, None, apply=True, api=fake, version="0.50.0") == 0
    kinds = [(m, p.split("/")[2]) for m, p, _ in fake.sent]
    assert kinds == [("POST", "appInfoLocalizations"), ("POST", "appStoreVersionLocalizations")]
    body = fake.sent[1][2]["data"]
    assert (
        body["attributes"]["locale"] == "de-DE"
        and body["attributes"]["keywords"] == "Interview,Transkription"
    )
    assert body["relationships"]["appStoreVersion"]["data"] == {
        "type": "appStoreVersions",
        "id": "VER",
    }
    assert "read every field back as sent" in capsys.readouterr().out
    assert (live / "de-DE" / "subtitle.txt").read_text(
        encoding="utf-8"
    ) == "Nutzerinterviews auswerten\n"
    assert list((tmp_path / "snapshots").glob("push-*.json"))


def test_push_patches_only_the_field_that_changed(tmp_path, monkeypatch):
    fake = FakeASC()
    d, live = push_setup(
        tmp_path, monkeypatch, fake, {"en-GB": {**EN, "keywords": "interview,usability"}}
    )
    assert asc.cmd_push(d, live, None, apply=True, api=fake, version="0.50.0") == 0
    assert len(fake.sent) == 1
    method, path, body = fake.sent[0]
    assert (method, path) == ("PATCH", "/v1/appStoreVersionLocalizations/V-en")
    assert body["data"]["attributes"] == {"keywords": "interview,usability"}


def test_in_review_only_promotional_text_may_change(tmp_path, monkeypatch, capsys):
    fake = FakeASC(version_state="WAITING_FOR_REVIEW", info_state="WAITING_FOR_REVIEW")
    d, live = push_setup(tmp_path, monkeypatch, fake, {"en-GB": {**EN, "promotional_text": "New"}})
    assert asc.cmd_push(d, live, None, apply=True, api=fake, version="0.50.0") == 0
    assert [p for _, p, _ in fake.sent] == ["/v1/appStoreVersionLocalizations/V-en"]

    fake2 = FakeASC(version_state="WAITING_FOR_REVIEW", info_state="WAITING_FOR_REVIEW")
    d2, live2 = push_setup(tmp_path / "b", monkeypatch, fake2, {"en-GB": EN, "de-DE": DE_W})
    assert asc.cmd_push(d2, live2, None, apply=True, api=fake2) == 1
    assert fake2.sent == []  # refused as a whole, nothing half-written
    assert "cannot change while 0.50.0 is WAITING_FOR_REVIEW" in capsys.readouterr().out


def test_push_stops_when_the_live_listing_changed_since_the_pull(tmp_path, monkeypatch, capsys):
    fake = FakeASC()
    d, live = push_setup(tmp_path, monkeypatch, fake, {"en-GB": {**EN, "keywords": "a,b,c"}})
    fake.ver["en-GB"][1]["description"] = "edited in the web page"
    assert asc.cmd_push(d, live, None, apply=True, api=fake, version="0.50.0") == 1
    assert fake.sent == []
    assert "en-GB.description" in capsys.readouterr().out


def test_push_stops_when_the_version_changed_since_the_pull(tmp_path, monkeypatch):
    fake = FakeASC()
    d, live = push_setup(tmp_path, monkeypatch, fake, {"en-GB": {**EN, "keywords": "a,b,c"}})
    snap = sorted((tmp_path / "snapshots").glob("pull-*.json"))[-1]
    data = json.loads(snap.read_text(encoding="utf-8"))
    data["version"]["id"] = "SOMETHING-ELSE"
    snap.write_text(json.dumps(data), encoding="utf-8")
    assert asc.cmd_push(d, live, None, apply=True, api=fake, version="0.50.0") == 1
    assert fake.sent == []


def test_push_only_touches_the_named_locale(tmp_path, monkeypatch):
    fake = FakeASC()
    fr = {**DE_W, "subtitle": "Analysez vos entretiens"}
    d, live = push_setup(tmp_path, monkeypatch, fake, {"en-GB": EN, "de-DE": DE_W, "fr-FR": fr})
    assert asc.cmd_push(d, live, "fr-FR", apply=True, api=fake, version="0.50.0") == 0
    assert {b["data"]["attributes"]["locale"] for _, _, b in fake.sent} == {"fr-FR"}


def test_an_update_without_whats_new_is_refused(tmp_path, monkeypatch, capsys):
    fake = FakeASC(live_version=True)
    d, live = push_setup(tmp_path, monkeypatch, fake, {"en-GB": {**EN, "keywords": "a,b,c"}})
    assert asc.cmd_push(d, live, None, apply=True, api=fake, version="0.50.0") == 1
    assert fake.sent == []
    assert "What's New is empty" in capsys.readouterr().out
    (d / "en-GB" / "release_notes.txt").write_text("Fixes.\n", encoding="utf-8")
    assert asc.cmd_push(d, live, None, apply=True, api=fake, version="0.50.0") == 0


def test_a_failed_write_stops_and_leaves_a_receipt(tmp_path, monkeypatch, capsys):
    fake = FakeASC(fail_on=2)
    fr = {**DE_W, "subtitle": "Analysez vos entretiens"}
    d, live = push_setup(tmp_path, monkeypatch, fake, {"en-GB": EN, "de-DE": DE_W, "fr-FR": fr})
    assert asc.cmd_push(d, live, None, apply=True, api=fake, version="0.50.0") == 1
    assert len(fake.sent) == 1  # the first write landed, the second failed, nothing after it
    receipt = json.loads(
        sorted((tmp_path / "snapshots").glob("push-*.json"))[-1].read_text(encoding="utf-8")
    )
    assert len(receipt["ops"]) == 1 and "409" in receipt["failed"]
    assert "stopped after 1 of" in capsys.readouterr().out


def test_subscription_strings_go_only_with_their_flag(tmp_path, monkeypatch):
    fake = FakeASC()
    want = {"en-GB": {**EN, "subscription_name": "Bristlenose Monthly"}}
    d, live = push_setup(tmp_path, monkeypatch, fake, want)
    assert asc.cmd_push(d, live, None, apply=True, api=fake, version="0.50.0") == 0
    assert fake.sent == []
    assert (
        asc.cmd_push(d, live, None, apply=True, subscriptions=True, api=fake, version="0.50.0") == 0
    )
    assert [p for _, p, _ in fake.sent] == ["/v1/subscriptionLocalizations/SL-en"]


def test_push_never_deletes_and_never_submits():
    src = SCRIPT.read_text(encoding="utf-8")
    # The one delete is a screenshot, behind `shots --replace --apply --version`.
    dels = [ln for ln in src.splitlines() if '"DELETE"' in ln]
    assert len(dels) == 1 and "/v1/appScreenshots/" in dels[0], dels
    for forbidden in (
        "reviewSubmission",
        "appStoreVersionSubmission",
        "submitForReview",
    ):
        assert forbidden not in src, forbidden


def test_the_api_retries_a_rate_limit_then_succeeds(monkeypatch):
    import io
    import urllib.error

    calls, slept = [], []

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def urlopen(req, timeout):
        calls.append(req.get_method())
        if len(calls) < 3:
            raise urllib.error.HTTPError(
                req.full_url, 429, "slow down", {"Retry-After": "1"}, io.BytesIO()
            )
        return Resp(b'{"data": []}')

    monkeypatch.setattr(asc.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(asc, "token", lambda *a: "jwt")
    api = asc.Api("K", "I", Path("/nonexistent"), sleep=slept.append)
    assert api.get("/v1/x") == {"data": []}
    assert calls == ["GET", "GET", "GET"] and slept == [1, 1]


def test_a_write_that_did_not_land_is_reported(tmp_path, monkeypatch, capsys):
    class Shrugs(FakeASC):  # answers 200 but keeps the old text
        def send(self, method, path, body):
            self.sent.append((method, path, body))
            return {}

    fake = Shrugs()
    d, live = push_setup(tmp_path, monkeypatch, fake, {"en-GB": {**EN, "keywords": "a,b,c"}})
    assert asc.cmd_push(d, live, None, apply=True, api=fake, version="0.50.0") == 1
    assert "read back different: en-GB.keywords" in capsys.readouterr().out


def test_in_review_an_existing_language_cannot_change_its_keywords(tmp_path, monkeypatch, capsys):
    fake = FakeASC(version_state="WAITING_FOR_REVIEW", info_state="WAITING_FOR_REVIEW")
    d, live = push_setup(tmp_path, monkeypatch, fake, {"en-GB": {**EN, "keywords": "a,b,c"}})
    assert asc.cmd_push(d, live, None, apply=True, api=fake, version="0.50.0") == 1
    assert fake.sent == []
    assert (
        "en-GB: keywords cannot change while 0.50.0 is WAITING_FOR_REVIEW"
        in capsys.readouterr().out
    )


def test_apply_writes_only_to_the_version_named(tmp_path, monkeypatch, capsys):
    fake = FakeASC(version_state="REJECTED", info_state="REJECTED")
    d, live = push_setup(tmp_path, monkeypatch, fake, {"en-GB": EN, "de-DE": DE_W})
    assert asc.cmd_push(d, live, None, apply=True, api=fake) == 1
    assert asc.cmd_push(d, live, None, apply=True, api=fake, version="0.49.0") == 1
    assert fake.sent == []
    assert "name it to confirm: --apply --version 0.50.0" in capsys.readouterr().out


def test_the_command_line_push_cannot_reach_the_network():
    # The shape of the 1 Dec near miss: the real entry point, --apply, no fake.
    assert asc.main(["push", "--apply"]) == 1


# ---------------------------------------------------------------------------- shots


class FakeShots(FakeASC):
    """FakeASC plus screenshot sets: reservations split each file into two parts, and
    processing ends in `final` (COMPLETE unless a test says otherwise)."""

    def __init__(self, final="COMPLETE", **kw):
        super().__init__(**kw)
        self.ver["de-DE"] = ("V-de", {"description": "B", "keywords": "x,y"})
        self.sets: dict[str, dict] = {}  # set id -> {"vl": id, "shots": [shot ids]}
        self.shots: dict[str, dict] = {}
        self.final = final
        self.puts: list[tuple[str, bytes]] = []

    def get(self, path):
        if path.endswith("/appScreenshotSets"):
            vl = path.split("/")[3]
            return {
                "data": [
                    {"id": k, "attributes": {"screenshotDisplayType": "APP_DESKTOP"}}
                    for k, v in self.sets.items()
                    if v["vl"] == vl
                ]
            }
        if path.startswith("/v1/appScreenshotSets/"):
            sid = path.split("/")[3]
            return {
                "data": [{"id": x, "attributes": self.shots[x]} for x in self.sets[sid]["shots"]]
            }
        if path.startswith("/v1/appScreenshots/"):
            return {"data": {"attributes": self.shots[path.split("/")[3]]}}
        return super().get(path)

    def send(self, method, path, body):
        self.sent.append((method, path, body))
        if method == "DELETE" and path.startswith("/v1/appScreenshots/"):
            sid = path.split("/")[3]
            del self.shots[sid]
            for st in self.sets.values():
                if sid in st["shots"]:
                    st["shots"].remove(sid)
            return {}
        a = body["data"].get("attributes", {})
        if path == "/v1/appScreenshotSets":
            sid = f"SET{len(self.sets)}"
            vl = body["data"]["relationships"]["appStoreVersionLocalization"]["data"]["id"]
            self.sets[sid] = {"vl": vl, "shots": []}
            return {"data": {"id": sid}}
        if path == "/v1/appScreenshots":
            shot = f"SHOT{len(self.shots)}"
            sid = body["data"]["relationships"]["appScreenshotSet"]["data"]["id"]
            self.sets[sid]["shots"].append(shot)
            half = a["fileSize"] // 2
            ops = [
                {
                    "method": "PUT",
                    "url": f"https://blob/{shot}/1",
                    "offset": 0,
                    "length": half,
                    "requestHeaders": [{"name": "Content-Type", "value": "image/png"}],
                },
                {
                    "method": "PUT",
                    "url": f"https://blob/{shot}/2",
                    "offset": half,
                    "length": a["fileSize"] - half,
                    "requestHeaders": [],
                },
            ]
            self.shots[shot] = {
                "fileName": a["fileName"],
                "sourceFileChecksum": None,
                "assetDeliveryState": {"state": "AWAITING_UPLOAD", "errors": []},
            }
            return {"data": {"id": shot, "attributes": {"uploadOperations": ops}}}
        if path.startswith("/v1/appScreenshots/") and method == "PATCH":
            shot = self.shots[path.split("/")[3]]
            shot["sourceFileChecksum"] = a["sourceFileChecksum"]
            shot["assetDeliveryState"] = {"state": self.final, "errors": []}
            return {}
        return super().send(method, path, body)

    def put(self, method, url, headers, data):
        self.puts.append((url, data))


def shots_setup(tmp_path, monkeypatch, fake, locales=("de-DE",), frames=3):
    monkeypatch.setattr(asc, "conf", lambda: {"BRISTLENOSE_ASC_APPLE_ID": "APP"})
    shots = tmp_path / "shots"
    for loc in (*locales, "en-GB"):
        (shots / loc).mkdir(parents=True)
        for n in range(1, frames + 1):
            (shots / loc / f"{n:02d}-frame-{loc}.png").write_bytes(f"png-{loc}-{n}".encode() * 7)
    return shots


def run_shots(fake, shots, tmp_path, **kw):
    return asc.cmd_shots(
        shots,
        kw.pop("only", None),
        kw.pop("apply", False),
        api=fake,
        put=fake.put,
        live=tmp_path / "live",
        **kw,
    )


def test_shots_dry_run_uploads_nothing(tmp_path, monkeypatch, capsys):
    fake = FakeShots()
    shots = shots_setup(tmp_path, monkeypatch, fake)
    assert run_shots(fake, shots, tmp_path) == 0
    assert fake.sent == [] and fake.puts == []
    out = capsys.readouterr().out
    assert "UPLOAD de-DE    new set: 3 frames" in out and "en-GB" not in out.split("version")[1]


def test_shots_upload_every_part_commit_with_md5_and_keep_order(tmp_path, monkeypatch, capsys):
    import hashlib

    fake = FakeShots()
    shots = shots_setup(tmp_path, monkeypatch, fake)
    monkeypatch.setattr(asc.time, "sleep", lambda s: None)
    assert run_shots(fake, shots, tmp_path, apply=True, version="0.50.0") == 0
    files = sorted((shots / "de-DE").glob("*.png"))
    size = len(files[0].read_bytes())
    assert [(u.rsplit("/", 2)[1], len(b)) for u, b in fake.puts][:2] == [
        ("SHOT0", size // 2),
        ("SHOT0", size - size // 2),
    ]
    for i, f in enumerate(files):  # the two parts put back together are the file, byte for byte
        assert b"".join(b for u, b in fake.puts if f"/SHOT{i}/" in u) == f.read_bytes()
        assert (
            fake.shots[f"SHOT{i}"]["sourceFileChecksum"] == hashlib.md5(f.read_bytes()).hexdigest()
        )
    assert [fake.shots[s]["fileName"] for s in fake.sets["SET0"]["shots"]] == [
        "de-DE-01.png",
        "de-DE-02.png",
        "de-DE-03.png",
    ]
    assert fake.sets["SET0"]["vl"] == "V-de"
    assert "every one reached COMPLETE in order" in capsys.readouterr().out
    assert list((tmp_path / "snapshots").glob("shots-*.json"))


def test_shots_never_replace_existing_screenshots(tmp_path, monkeypatch, capsys):
    fake = FakeShots()
    fake.sets["OLD"] = {"vl": "V-de", "shots": ["S-old"]}
    fake.shots["S-old"] = {
        "fileName": "someone-elses.png",
        "sourceFileChecksum": "x",
        "assetDeliveryState": {"state": "COMPLETE"},
    }
    shots = shots_setup(tmp_path, monkeypatch, fake)
    assert run_shots(fake, shots, tmp_path, apply=True, version="0.50.0") == 1
    assert fake.sent == [] and fake.puts == []
    assert "needs a delete, which this tool never does" in capsys.readouterr().out


def _old_set(fake):
    fake.sets["OLD"] = {"vl": "V-de", "shots": ["S-old"]}
    fake.shots["S-old"] = {
        "fileName": "someone-elses.png",
        "sourceFileChecksum": "x",
        "assetDeliveryState": {"state": "COMPLETE"},
    }


def test_shots_replace_dry_run_plans_and_touches_nothing(tmp_path, monkeypatch, capsys):
    fake = FakeShots()
    _old_set(fake)
    shots = shots_setup(tmp_path, monkeypatch, fake)
    assert run_shots(fake, shots, tmp_path, replace=True) == 0
    assert fake.sent == [] and fake.puts == []
    out = capsys.readouterr().out
    assert "REPLACE de-DE" in out and "someone-elses.png" in out and "Dry run" in out


def test_shots_replace_apply_swaps_without_duplicating(tmp_path, monkeypatch, capsys):
    import json

    fake = FakeShots()
    _old_set(fake)
    shots = shots_setup(tmp_path, monkeypatch, fake)
    monkeypatch.setattr(asc.time, "sleep", lambda s: None)
    assert run_shots(fake, shots, tmp_path, replace=True, apply=True, version="0.50.0") == 0
    assert [fake.shots[s]["fileName"] for s in fake.sets["OLD"]["shots"]] == [
        "de-DE-01.png",
        "de-DE-02.png",
        "de-DE-03.png",
    ]
    assert "S-old" not in fake.shots
    receipt = json.loads(next((tmp_path / "snapshots").glob("shots-*.json")).read_text(encoding="utf-8"))
    assert receipt["locales"][0]["removed"][0]["fileName"] == "someone-elses.png"
    # a second run finds the same frames and does nothing
    n = len(fake.sent)
    assert run_shots(fake, shots, tmp_path, replace=True, apply=True, version="0.50.0") == 0
    assert len(fake.sent) == n


def test_shots_replace_never_deletes_without_apply_and_version(tmp_path, monkeypatch, capsys):
    fake = FakeShots()
    _old_set(fake)
    shots = shots_setup(tmp_path, monkeypatch, fake)
    assert run_shots(fake, shots, tmp_path, replace=True, apply=True) == 1
    assert fake.sent == [] and "S-old" in fake.shots


def test_shots_already_there_are_skipped(tmp_path, monkeypatch, capsys):
    fake = FakeShots()
    shots = shots_setup(tmp_path, monkeypatch, fake)
    monkeypatch.setattr(asc.time, "sleep", lambda s: None)
    assert run_shots(fake, shots, tmp_path, apply=True, version="0.50.0") == 0
    n = len(fake.sent)
    assert run_shots(fake, shots, tmp_path, apply=True, version="0.50.0") == 0
    assert len(fake.sent) == n
    assert "already holds these frames" in capsys.readouterr().out


def test_shots_need_the_text_pushed_first(tmp_path, monkeypatch, capsys):
    fake = FakeShots()
    shots = shots_setup(tmp_path, monkeypatch, fake, locales=("ja",))
    assert run_shots(fake, shots, tmp_path, apply=True, version="0.50.0") == 1
    assert fake.sent == []
    assert "push the text first" in capsys.readouterr().out


def test_shots_only_while_the_version_is_editable(tmp_path, monkeypatch, capsys):
    fake = FakeShots(version_state="WAITING_FOR_REVIEW")
    shots = shots_setup(tmp_path, monkeypatch, fake)
    assert run_shots(fake, shots, tmp_path, apply=True, version="0.50.0") == 1
    assert fake.sent == []


def test_shots_apply_needs_the_version_named(tmp_path, monkeypatch, capsys):
    fake = FakeShots()
    shots = shots_setup(tmp_path, monkeypatch, fake)
    assert run_shots(fake, shots, tmp_path, apply=True) == 1
    assert run_shots(fake, shots, tmp_path, apply=True, version="0.49.0") == 1
    assert fake.sent == []


def test_a_frame_apple_fails_to_process_is_reported(tmp_path, monkeypatch, capsys):
    fake = FakeShots(final="FAILED")
    shots = shots_setup(tmp_path, monkeypatch, fake)
    monkeypatch.setattr(asc.time, "sleep", lambda s: None)
    assert run_shots(fake, shots, tmp_path, apply=True, version="0.50.0") == 1
    assert "FAILED" in capsys.readouterr().out


class AppleLikeASC(FakeASC):
    """Adding a language's app info also creates its version localization, empty, and a
    second create for that locale is a 409 DUPLICATE: what App Store Connect did on
    1 Dec 2026."""

    def send(self, method, path, body):
        import io
        import urllib.error

        data = body["data"]
        if method == "POST" and "appStoreVersionLocalizations" in path:
            if data["attributes"]["locale"] in self.ver:
                msg = b'{"errors":[{"code":"ENTITY_ERROR.ATTRIBUTE.INVALID.DUPLICATE"}]}'
                raise urllib.error.HTTPError(path, 409, "dup", {}, io.BytesIO(msg))
        res = super().send(method, path, body)
        if method == "POST" and "appInfoLocalizations" in path:
            loc = data["attributes"]["locale"]
            self.ver.setdefault(loc, (f"auto-{loc}", {}))
        return res


def test_a_language_apple_created_with_the_app_info_is_written_into(tmp_path, monkeypatch, capsys):
    fake = AppleLikeASC()
    d, live = push_setup(tmp_path, monkeypatch, fake, {"en-GB": EN, "de-DE": DE_W})
    assert asc.cmd_push(d, live, None, apply=True, api=fake, version="0.50.0") == 0
    assert [(m, p) for m, p, _ in fake.sent] == [
        ("POST", "/v1/appInfoLocalizations"),
        ("PATCH", "/v1/appStoreVersionLocalizations/auto-de-DE"),
    ]
    assert fake.ver["de-DE"][1]["keywords"] == "Interview,Transkription"
    assert "read every field back as sent" in capsys.readouterr().out
    receipt = json.loads(
        sorted((tmp_path / "snapshots").glob("push-*.json"))[-1].read_text(encoding="utf-8")
    )
    assert receipt["ops"][1]["note"] == "existed (Apple created it)"


def test_any_other_409_still_stops(tmp_path, monkeypatch):
    fake = FakeASC(fail_on=1)  # a 409 without DUPLICATE
    d, live = push_setup(tmp_path, monkeypatch, fake, {"en-GB": EN, "de-DE": DE_W})
    assert asc.cmd_push(d, live, None, apply=True, api=fake, version="0.50.0") == 1
    assert fake.sent == []


def test_a_refusal_keeps_apples_message(tmp_path, monkeypatch, capsys):
    import io
    import urllib.error

    class Refuses(FakeASC):
        def send(self, method, path, body):
            msg = b'{"errors":[{"code":"STATE_ERROR","detail":"not in this state"}]}'
            raise urllib.error.HTTPError(path, 409, "conflict", {}, io.BytesIO(msg))

    fake = Refuses()
    d, live = push_setup(tmp_path, monkeypatch, fake, {"en-GB": EN, "de-DE": DE_W})
    assert asc.cmd_push(d, live, None, apply=True, api=fake, version="0.50.0") == 1
    assert "STATE_ERROR" in capsys.readouterr().out
