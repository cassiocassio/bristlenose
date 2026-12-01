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


def test_push_refuses_until_it_is_built(capsys):
    assert asc.main(["push", "--apply"]) == 3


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


def test_the_tool_has_no_write_verb():
    src = SCRIPT.read_text(encoding="utf-8")
    for verb in ('method="POST"', 'method="PATCH"', 'method="DELETE"'):
        assert verb not in src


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
