"""A tag name means one tag however its accents are spelt (22 Dec 2026).

macOS file names and text pasted from other apps often spell "é" as "e" plus a
combining accent (U+0301), where a keyboard types one character (U+00E9). The two
look identical and Python compares them as different strings, so a script that
tagged a quote "Café" made a second "Café" beside the researcher's. Names are
matched by ``tag_name_key`` (lower-cased, composed) and new ones stored composed;
rows already stored decomposed are matched, never rewritten.
"""

from __future__ import annotations

import unicodedata
from pathlib import Path

from bristlenose.server.app import create_app
from bristlenose.server.grounding import quote_dom_id
from bristlenose.server.models import (
    UNCATEGORISED_GROUP_NAME,
    CodebookGroup,
    Quote,
    QuoteTag,
    TagDefinition,
)
from tests.conftest import AuthTestClient

_FIXTURE_DIR = Path(__file__).parent / "fixtures" / "smoke-test" / "input"

COMPOSED = "Caf\u00e9"
DECOMPOSED = "Cafe\u0301"


def _app():
    app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
    tc = AuthTestClient(app)
    tc.get("/api/projects/1/codebook")
    return app, tc


def _two_quotes(app) -> list[tuple[int, str]]:
    db = app.state.db_factory()
    try:
        qs = db.query(Quote).filter_by(project_id=1).order_by(Quote.id).limit(2).all()
        return [(q.id, quote_dom_id(q.participant_id, q.start_timecode, q.ordinal)) for q in qs]
    finally:
        db.close()


def _cafe_defs(app) -> list[tuple[int, str]]:
    """Every definition that reads as "café", in whichever spelling."""
    db = app.state.db_factory()
    try:
        return [
            (td.id, td.name)
            for td in db.query(TagDefinition).order_by(TagDefinition.id).all()
            if unicodedata.normalize("NFC", td.name).lower() == "caf\u00e9"
        ]
    finally:
        db.close()


def _tag_ids_on(app, quote_id: int) -> set[int]:
    db = app.state.db_factory()
    try:
        return {qt.tag_definition_id for qt in db.query(QuoteTag).filter_by(quote_id=quote_id)}
    finally:
        db.close()


def test_the_two_spellings_differ_as_strings() -> None:
    # The premise: without normalising, these are two names.
    assert COMPOSED != DECOMPOSED
    assert unicodedata.normalize("NFC", DECOMPOSED) == COMPOSED


def test_patch_composed_then_decomposed_makes_one_tag() -> None:
    app, tc = _app()
    (q1, d1), (q2, d2) = _two_quotes(app)
    assert tc.patch("/api/projects/1/tags", json={d1: {"add": [COMPOSED]}}).status_code == 200
    assert tc.patch("/api/projects/1/tags", json={d2: {"add": [DECOMPOSED]}}).status_code == 200
    defs = _cafe_defs(app)
    assert len(defs) == 1, defs
    (td_id, _), = defs
    assert td_id in _tag_ids_on(app, q1)
    assert td_id in _tag_ids_on(app, q2)


def test_a_decomposed_new_name_is_stored_composed() -> None:
    app, tc = _app()
    (_, d1), _ = _two_quotes(app)
    tc.patch("/api/projects/1/tags", json={d1: {"add": [DECOMPOSED]}})
    assert [name for _, name in _cafe_defs(app)] == [COMPOSED]


def test_put_composed_then_decomposed_makes_one_tag() -> None:
    app, tc = _app()
    (q1, d1), (q2, d2) = _two_quotes(app)
    assert tc.put("/api/projects/1/tags", json={d1: [COMPOSED]}).status_code == 200
    assert tc.put(
        "/api/projects/1/tags", json={d1: [COMPOSED], d2: [DECOMPOSED]},
    ).status_code == 200
    defs = _cafe_defs(app)
    assert len(defs) == 1, defs
    (td_id, _), = defs
    assert td_id in _tag_ids_on(app, q2)


def test_remove_by_the_other_spelling_takes_the_tag_off() -> None:
    app, tc = _app()
    (q1, d1), _ = _two_quotes(app)
    tc.patch("/api/projects/1/tags", json={d1: {"add": [COMPOSED]}})
    (td_id, _), = _cafe_defs(app)
    tc.patch("/api/projects/1/tags", json={d1: {"remove": [DECOMPOSED]}})
    assert td_id not in _tag_ids_on(app, q1)


def test_an_old_decomposed_row_is_matched_and_left_as_it_is() -> None:
    app, tc = _app()
    db = app.state.db_factory()
    try:
        floor = db.query(CodebookGroup).filter_by(name=UNCATEGORISED_GROUP_NAME).one()
        old = TagDefinition(name=DECOMPOSED, codebook_group_id=floor.id)
        db.add(old)
        db.commit()
        old_id = old.id
    finally:
        db.close()
    (q1, d1), _ = _two_quotes(app)
    tc.patch("/api/projects/1/tags", json={d1: {"add": [COMPOSED]}})
    assert _cafe_defs(app) == [(old_id, DECOMPOSED)]
    assert old_id in _tag_ids_on(app, q1)


def test_codebook_create_refuses_the_other_spelling_of_an_existing_name() -> None:
    app, tc = _app()
    assert tc.post(
        "/api/projects/1/codebook/tags", json={"name": COMPOSED},
    ).status_code == 200
    assert tc.post(
        "/api/projects/1/codebook/tags", json={"name": DECOMPOSED},
    ).status_code == 409
    assert len(_cafe_defs(app)) == 1


def _store_an_old_decomposed_row(app) -> int:
    """A "Café" written decomposed before names were composed on write, in a group
    the project uses: the row the codebook's 409 compared in SQL and missed."""
    from bristlenose.server.models import ProjectCodebookGroup

    db = app.state.db_factory()
    try:
        floor = db.query(CodebookGroup).filter_by(name=UNCATEGORISED_GROUP_NAME).one()
        if not db.query(ProjectCodebookGroup).filter_by(
                project_id=1, codebook_group_id=floor.id).first():
            db.add(ProjectCodebookGroup(project_id=1, codebook_group_id=floor.id))
        old = TagDefinition(name=DECOMPOSED, codebook_group_id=floor.id)
        db.add(old)
        db.commit()
        return old.id
    finally:
        db.close()


def test_codebook_create_refuses_a_twin_of_an_old_decomposed_row() -> None:
    app, tc = _app()
    old_id = _store_an_old_decomposed_row(app)
    for name in (COMPOSED, "CAF\u00c9"):  # composed, and upper-cased past ASCII
        assert tc.post("/api/projects/1/codebook/tags", json={"name": name}).status_code == 409
    assert _cafe_defs(app) == [(old_id, DECOMPOSED)]


def test_codebook_rename_refuses_a_twin_of_an_old_decomposed_row() -> None:
    app, tc = _app()
    old_id = _store_an_old_decomposed_row(app)
    tea = tc.post("/api/projects/1/codebook/tags", json={"name": "Tea"}).json()["id"]
    resp = tc.patch(f"/api/projects/1/codebook/tags/{tea}", json={"name": COMPOSED})
    assert resp.status_code == 409
    assert _cafe_defs(app) == [(old_id, DECOMPOSED)]
    # Renaming a tag to its own name in the other spelling is not a twin of itself.
    resp = tc.patch(f"/api/projects/1/codebook/tags/{old_id}", json={"name": COMPOSED})
    assert resp.status_code == 200
