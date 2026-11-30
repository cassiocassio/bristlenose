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
