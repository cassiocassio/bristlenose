"""scripts/backlog-atlas-build.py: re-runs the owner's own extractor as of today into a scratch folder."""

from __future__ import annotations

import importlib.util
import json
import os
import stat
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("atlas_build", ROOT / "scripts" / "backlog-atlas-build.py")
ab = importlib.util.module_from_spec(spec)
sys.modules["atlas_build"] = ab
spec.loader.exec_module(ab)

EXTRACT = '''
import json
from datetime import date
from pathlib import Path
HERE = Path(__file__).parent
PRIV = HERE.parent.parent
TODAY = date(2026, 11, 14)
def main():
    items = [{"id": "b0", "title": "x </script><b>y"}] if (PRIV / "100days.md").read_text(encoding="utf-8").strip() else []
    (HERE / "atlas-data.json").write_text(json.dumps({"items": items, "today": TODAY.isoformat()}), encoding="utf-8")
'''
TEMPLATE = "<html><p>Real data from <code>100days.md</code> (14 Nov 2026) and backups.</p><script>const DATA = /*DATA*/;</script></html>"


@pytest.fixture()
def private(tmp_path):
    p = tmp_path / "private"
    (p / "backlog-viz" / "mockups").mkdir(parents=True)
    (p / "backlog-viz" / "mockups" / "extract.py").write_text(EXTRACT, encoding="utf-8")
    (p / "backlog-viz" / "mockups" / "atlas-mockups.template.html").write_text(TEMPLATE, encoding="utf-8")
    (p / "100days.md").write_text("- an item\n", encoding="utf-8")
    return p


def test_it_rebuilds_the_atlas_as_of_today_and_updates_the_date_note(private, tmp_path):
    out = tmp_path / "out"
    assert ab.build(private, out, today=date(2026, 12, 1)) == 0
    html = (out / "atlas.html").read_text(encoding="utf-8")
    assert '"today": "2026-12-01"' in html and "(1 Dec 2026)" in html and "14 Nov" not in html


@pytest.mark.skipif(os.name != "posix", reason="owner-only mode bits")
def test_the_output_is_private_and_nothing_of_the_owners_is_touched(private, tmp_path):
    before = {p: p.read_bytes() for p in private.rglob("*") if p.is_file()}
    out = tmp_path / "out"
    assert ab.build(private, out, today=date(2026, 12, 1)) == 0
    assert stat.S_IMODE((out / "atlas.html").stat().st_mode) == 0o600
    assert {p: p.read_bytes() for p in private.rglob("*") if p.is_file()} == before          # even the scratch data file is not left in their folder
    assert stat.S_IMODE((out / "backlog.html").stat().st_mode) == 0o600
    assert stat.S_IMODE((out / "wave.html").stat().st_mode) == 0o600
    assert sorted(p.name for p in out.iterdir()) == ["atlas.html", "backlog.html", "wave.html"]       # and no scratch folder is left in ours


def test_the_bugs_table_carries_the_data_once_and_renders_only_text(private, tmp_path):
    out = tmp_path / "out"
    assert ab.build(private, out, today=date(2026, 12, 1)) == 0
    html = (out / "backlog.html").read_text(encoding="utf-8")
    assert "/*DATA*/" not in html and html.count('id="data"') == 1
    assert "innerHTML" not in html and "insertAdjacentHTML" not in html and "document.write" not in html   # items are the owner's words: text nodes only


def test_a_script_end_tag_inside_an_item_cannot_end_the_data_block(private, tmp_path):
    out = tmp_path / "out"
    assert ab.build(private, out, today=date(2026, 12, 1)) == 0
    html = (out / "atlas.html").read_text(encoding="utf-8")
    assert html.count("</script>") == 1 and "<\\/script>" not in html and "\\u003c/script>" in html
    assert json.loads(html.split("const DATA = ")[1].split(";</script>")[0])["items"][0]["title"] == "x </script><b>y"


def test_a_failure_leaves_the_previous_atlas_exactly_as_it_was(private, tmp_path):
    out = tmp_path / "out"
    assert ab.build(private, out, today=date(2026, 12, 1)) == 0
    first = (out / "atlas.html").read_bytes()
    (private / "backlog-viz" / "mockups" / "extract.py").write_text("raise RuntimeError('boom')\n", encoding="utf-8")
    assert ab.build(private, out, today=date(2026, 12, 2)) == 1
    (private / "100days.md").write_text("", encoding="utf-8")                    # parsed to nothing: not a real backlog
    (private / "backlog-viz" / "mockups" / "extract.py").write_text(EXTRACT, encoding="utf-8")
    assert ab.build(private, out, today=date(2026, 12, 3)) == 3
    assert (out / "atlas.html").read_bytes() == first


def test_missing_sources_are_a_clean_exit_not_a_crash(tmp_path):
    assert ab.build(tmp_path / "nowhere", tmp_path / "out") == 2


def test_it_takes_exactly_the_two_arguments_and_nothing_else():
    assert ab.main([]) == 2 and ab.main(["--private", "x"]) == 2 and ab.main(["--out", "a", "--private", "b"]) == 2


FLAG_BYTES = "⚑".encode()


def test_wave_state_and_hash_attach_only_when_every_item_lines_up():
    import wave_api
    log = b"## 2. Broken\n\n### Must\n\n- **One** first " + FLAG_BYTES + b"w1\xe2\x80\xba\n- **Two** second\n"
    items = [{"title": "One ⚑w1›", "excerpt": "- **One** first ⚑w1›", "status": "open"},
             {"title": "Two", "excerpt": "- **Two** second", "status": "open"}]
    out = json.loads(ab.attach_wave(json.dumps({"items": items}), log))["items"]
    assert (out[0]["w"], out[0]["card"], out[1]["w"]) == ("doing", 1, None)
    assert out[0]["h"] == wave_api.item_hash(b"- **One** first") and "⚑" not in out[0]["title"] + out[0]["excerpt"]
    done = json.loads(ab.attach_wave(json.dumps({"items": items[:1]}), log.replace(b"\xe2\x80\xba", b"\xe2\x9c\x93").split(b"- **Two**")[0]))
    assert done["items"][0]["status"] == "done"
    # one item more or different on either side: nobody gets a hash
    for bad in (items[:1], [items[0], {"title": "Two", "excerpt": "- **Other** x", "status": "open"}]):
        assert all("h" not in i for i in json.loads(ab.attach_wave(json.dumps({"items": bad}), log))["items"])


EXTRACT_LINES = '''
import json
from datetime import date
from pathlib import Path
HERE = Path(__file__).parent
PRIV = HERE.parent.parent
def main():
    lines = [ln for ln in (PRIV / "100days.md").read_text(encoding="utf-8").splitlines() if ln.startswith("- ")]
    items = [{"id": "b%d" % i, "title": ln[2:], "excerpt": ln, "status": "open", "len": len(ln)} for i, ln in enumerate(lines)]
    (HERE / "atlas-data.json").write_text(json.dumps({"items": items, "today": "2026-12-01"}), encoding="utf-8")
'''


def _wave_private(tmp_path, lines):
    p = tmp_path / "wprivate"
    (p / "backlog-viz" / "mockups").mkdir(parents=True)
    (p / "backlog-viz" / "mockups" / "extract.py").write_text(EXTRACT_LINES, encoding="utf-8")
    (p / "backlog-viz" / "mockups" / "atlas-mockups.template.html").write_text(TEMPLATE, encoding="utf-8")
    (p / "100days.md").write_bytes(lines)
    return p


def _table_data(out):
    html = (out / "backlog.html").read_text(encoding="utf-8")
    return json.loads(html.split('id="data">')[1].split("</script>")[0])


def test_the_build_puts_the_hash_and_wave_state_in_the_table_it_writes(tmp_path):
    """The caller, not only the helper: unhooking attach_wave from build() once left every page flagless, silently."""
    private = _wave_private(tmp_path, b"## 2. Broken\n\n- **One** first\n- **Two** second " + FLAG_BYTES + b"w1\xe2\x9c\x93\n")
    out = tmp_path / "out"
    assert ab.build(private, out, today=date(2026, 12, 1)) == 0
    data = _table_data(out)
    one, two = data["items"]
    assert len(one["h"]) == 64 and one["w"] is None
    assert (two["w"], two["card"], two["status"], two["status0"]) == ("done", 1, "done", "open") and "wave" not in data


def test_when_the_items_do_not_line_up_the_page_is_told_so_and_no_item_gets_a_hash(tmp_path):
    private = _wave_private(tmp_path, b"- **One** first\n- **Two** line\xe2\x80\xa8separator inside\n")   # U+2028: splitlines() splits, we do not
    out = tmp_path / "out"
    assert ab.build(private, out, today=date(2026, 12, 1)) == 0
    data = _table_data(out)
    assert data["wave"] == "off" and all("h" not in i for i in data["items"])


def _wave_page_data(out):
    html = (out / "wave.html").read_text(encoding="utf-8")
    assert html.count('id="data">') == 1 and "<script>" in html
    return json.loads(html.split('id="data">')[1].split("</script>")[0])


def test_the_wave_page_carries_each_items_hash_and_state_and_the_launch_cards_as_history(tmp_path):
    private = _wave_private(tmp_path, b"## 2. Broken\n\n- **One** first\n- **Two** second " + FLAG_BYTES + b"w1\n")
    launch = private / "app-store-launch"
    launch.mkdir()
    (launch / "launch-tracker.data.json").write_text(json.dumps({
        "workstreams": ["Decisions"], "sessions": {"orch": {"id": "local_x", "name": "App store submission work"}},
        "items": [{"id": "a", "ws": "Decisions", "title": "Pick stores", "who": "owner", "status": "done", "size": "S", "deps": [],
                   "links": [{"label": "pricing", "path": "docs/private/pricing.md"}], "session": "orch", "note": "n" * 5000},
                  {"id": "b", "ws": "Decisions", "title": "Upload", "status": "todo", "deps": ["a"]}]}), encoding="utf-8")
    out = tmp_path / "out"
    assert ab.build(private, out, today=date(2026, 12, 1)) == 0
    data = _wave_page_data(out)
    one, two = data["items"]
    assert len(one["h"]) == 64 and one["w"] is None and (two["w"], two["card"]) == ("todo", 1)
    assert "excerpt" not in one and "len" not in one                                   # only what the page draws
    a, b = data["launch"]["items"]
    assert a["session"] == "App store submission work" and len(a["note"]) == 4000 and a["links"] == [{"label": "pricing"}]
    assert b["deps"] == ["a"] and data["launch"]["workstreams"] == ["Decisions"]


def test_the_wave_page_without_a_launch_tracker_still_builds_and_without_alignment_says_off(tmp_path):
    out = tmp_path / "out"
    private = _wave_private(tmp_path, b"- **One** first\n- **Two** line\xe2\x80\xa8separator inside\n")
    assert ab.build(private, out, today=date(2026, 12, 1)) == 0
    data = _wave_page_data(out)
    assert data["wave"] == "off" and data["items"] == [] and "launch" not in data


# ---- the Wave page: what it says against what the server says, and the page's own script run for real

import re as _re  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402

import wave_api as _api  # noqa: E402


def _page_words(name):
    src = (ROOT / "scripts" / name).read_text(encoding="utf-8")
    block = src.split("var WORDS = {")[1].split("\n  };")[0]
    return set(_re.findall(r"^\s+([a-z_]+):", block, _re.M))


# codes the server sends that the page deliberately has no sentence for: the generic one is true for them
_NO_SENTENCE = {"bad_request", "bad_state", "backup_failed", "card_numbers_exhausted", "file_missing", "file_too_large",
                "forbidden_target", "not_a_file", "unreadable", "no_match", "wave_off"}


def _server_codes():
    codes = set()
    for f in ("wave_lib.py", "wave_io.py", "wave_api.py"):
        codes |= set(_re.findall(r'Refusal\("([a-z_]+)"\)', (ROOT / "scripts" / f).read_text(encoding="utf-8")))
    codes |= {"file_changed_late", "file_changed_late_lost"}                  # returned by _save_late, not spelt as Refusal("…")
    return {c for c in codes if not c.startswith("internal")}


@pytest.mark.parametrize("name", ["wave-board.template.html", "backlog-table.template.html"])
def test_every_sentence_the_page_has_is_for_a_code_the_server_can_send(name):
    """A typo in a page's table of words falls through to the generic line, which is false for the one code that means
    'your change IS written'. Parity read from the other language's source, like the other seams."""
    sendable = _server_codes() | {"bad_reply", "forbidden", "wave_off", "busy"}
    assert _page_words(name) <= sendable, _page_words(name) - sendable


@pytest.mark.parametrize("name", ["wave-board.template.html", "backlog-table.template.html"])
def test_every_code_the_server_can_send_has_a_sentence_unless_the_generic_one_is_true(name):
    missing = _server_codes() - _page_words(name) - _NO_SENTENCE
    assert not missing, missing


def test_a_code_after_which_the_change_is_written_is_never_left_to_the_generic_line():
    for name in ("wave-board.template.html", "backlog-table.template.html"):
        w = _page_words(name)
        assert {"file_changed_late", "file_changed_late_lost"} <= w


def _wave_flagged(tmp_path):
    return _wave_private(tmp_path, b"## 2. Broken\n\n- **One** first " + FLAG_BYTES + b"w1\n- **Two** second " + FLAG_BYTES
                         + b"w2\xe2\x80\xba\n- **Three** third\n")


def _node_env():
    env = dict(os.environ)
    main_jsdom = Path("/Users/cassio/Code/bristlenose/frontend/node_modules/jsdom")
    if main_jsdom.is_dir():
        env.setdefault("JSDOM_DIR", str(main_jsdom))
    return env


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_wave_page_run_in_jsdom_sends_what_the_server_parses_and_shows_what_it_should(tmp_path):
    out = tmp_path / "out"
    assert ab.build(_wave_flagged(tmp_path), out, today=date(2026, 12, 1)) == 0
    r = subprocess.run(["node", str(ROOT / "tests" / "wave_board_dom.js"), str(out / "wave.html")],
                       capture_output=True, text=True, timeout=120, env=_node_env())
    if r.returncode == 3:
        pytest.skip("jsdom is absent: " + r.stderr.strip())
    assert r.returncode == 0 and r.stdout.strip().endswith("ok"), r.stdout + r.stderr
    posts = [ln[5:] for ln in r.stdout.splitlines() if ln.startswith("POST ")]
    assert posts                                                            # it sent something
    for body in posts:                                                      # and every command is one the server's own parser accepts
        _api.parse(body.encode())


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_bugs_table_dropdowns_run_in_jsdom_send_what_the_server_parses_and_show_what_it_should(tmp_path):
    out = tmp_path / "out"
    assert ab.build(_wave_flagged(tmp_path), out, today=date(2026, 12, 1)) == 0
    r = subprocess.run(["node", str(ROOT / "tests" / "backlog_table_dom.js"), str(out / "backlog.html")],
                       capture_output=True, text=True, timeout=120, env=_node_env())
    if r.returncode == 3:
        pytest.skip("jsdom is absent: " + r.stderr.strip())
    assert r.returncode == 0 and r.stdout.strip().endswith("ok"), r.stdout + r.stderr
    posts = [ln[5:] for ln in r.stdout.splitlines() if ln.startswith("POST ")]
    assert posts
    for body in posts:
        _api.parse(body.encode())


def test_a_hostile_title_or_note_cannot_change_which_scripts_the_wave_page_may_run(tmp_path):
    import importlib.util as iu
    spec2 = iu.spec_from_file_location("home_serve_for_wave_page", ROOT / "scripts" / "home-serve.py")
    hs = iu.module_from_spec(spec2)
    sys.modules["home_serve_for_wave_page"] = hs
    spec2.loader.exec_module(hs)
    private = _wave_private(tmp_path, b"- **A** </script><script>evil()</script> " + FLAG_BYTES + b"w1\n")
    launch = private / "app-store-launch"
    launch.mkdir()
    (launch / "launch-tracker.data.json").write_text(json.dumps({
        "workstreams": ["</script><script>evil()</script>"],
        "items": [{"id": "a", "ws": "</script><script>evil()</script>", "title": "</script><script>evil()</script>",
                   "status": "todo", "note": "</script><script>evil()</script>"}]}), encoding="utf-8")
    out = tmp_path / "out"
    assert ab.build(private, out, today=date(2026, 12, 1)) == 0
    page = (out / "wave.html").read_bytes()
    template = (ROOT / "scripts" / "wave-board.template.html").read_bytes()
    assert b"evil()</script>" not in page and hs.script_hashes(page) == hs.script_hashes(template)


@pytest.mark.parametrize("tracker", [
    "{not json", "[]", '{"items": null}', '{"items": 5}', '{"items": [5, null, "x"]}',
    '{"items": [{"note": 5, "links": 7, "session": ["x"], "deps": "abc", "title": ["t"]}], "workstreams": 5, "sessions": []}',
    '{"items": [{"title": "a\\ud83d"}]}',
])
def test_a_launch_tracker_that_is_wrong_never_stops_the_pages_and_the_page_says_so(tmp_path, tracker, capsys):
    private = _wave_private(tmp_path, b"- **One** first\n")
    launch = private / "app-store-launch"
    launch.mkdir()
    (launch / "launch-tracker.data.json").write_text(tracker, encoding="utf-8")
    out = tmp_path / "out"
    assert ab.build(private, out, today=date(2026, 12, 1)) == 0                  # the other pages still refresh
    data = _wave_page_data(out)
    assert data["items"] and all(isinstance(i.get("title"), str) for i in data.get("launch", {}).get("items", []))
    if tracker.startswith(("{not", "[]", '{"items": null', '{"items": 5')):
        assert data["launch"] == {"error": True} and "launch tracker" in capsys.readouterr().err


def test_a_long_launch_note_says_it_was_cut(tmp_path):
    private = _wave_private(tmp_path, b"- **One** first\n")
    launch = private / "app-store-launch"
    launch.mkdir()
    (launch / "launch-tracker.data.json").write_text(json.dumps({"workstreams": ["W"], "items": [
        {"id": "a", "ws": "W", "title": "t", "status": "done", "note": "n" * 4500}]}), encoding="utf-8")
    out = tmp_path / "out"
    assert ab.build(private, out, today=date(2026, 12, 1)) == 0
    a = _wave_page_data(out)["launch"]["items"][0]
    assert len(a["note"]) == 4000 and a["cut"] is True


def test_a_marker_slip_made_by_hand_stays_visible_in_the_table(tmp_path):
    """The display used to strip anything marker-shaped anywhere, so a slip the library refuses looked like a clean row."""
    private = _wave_private(tmp_path, b"- **One** first " + FLAG_BYTES + b"w3 \n- **Two** says \xe2\x9a\x91w9 in prose\n- **Ok** x " + FLAG_BYTES + b"w4\n")
    out = tmp_path / "out"
    assert ab.build(private, out, today=date(2026, 12, 1)) == 0
    one, two, ok_ = _table_data(out)["items"]
    assert "⚑w3" in one["title"] and "⚑w9" in two["title"] and "⚑" not in ok_["title"]


def test_the_page_build_writes_nothing_when_a_character_cannot_be_written(tmp_path, monkeypatch):
    private = _wave_private(tmp_path, b"- **One** first\n")
    out = tmp_path / "out"
    assert ab.build(private, out, today=date(2026, 12, 1)) == 0
    before = {p.name: p.read_bytes() for p in out.iterdir()}
    monkeypatch.setattr(ab, "wave_data", lambda data, p: data + "\ud83d")      # a lone surrogate cannot be encoded
    assert ab.build(private, out, today=date(2026, 12, 2)) == 1
    assert {p.name: p.read_bytes() for p in out.iterdir()} == before            # none of the three pages was half-replaced
