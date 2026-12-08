"""The notebook's outputs, server side (docs/design-notebook.md §12): each
format in ``tests/fixtures/notebook-formats-contract.json`` has its route, and
the route answers with the format's type and a file of its extension. The page
(``notebookFormats.test.ts``) and the Mac (``NotebookFormatContractTests``) read
the same fixture, so a format renamed or retyped on one side fails the others.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.test_notebook_page import bundle  # noqa: F401  (the export bundle stand-in)
from tests.test_notebook_render import _study

CONTRACT = json.loads(
    (Path(__file__).parent / "fixtures" / "notebook-formats-contract.json").read_text(encoding="utf-8")
)


@pytest.mark.parametrize("fmt", CONTRACT["formats"], ids=lambda f: f["id"])
def test_each_format_downloads_as_its_type_and_extension(
    fmt: dict[str, Any], tmp_path: Path, bundle: Path  # noqa: F811
) -> None:
    _app, client = _study(tmp_path)
    r = client.get(f"/api/projects/1/notebook/{fmt['route']}")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].split(";")[0].strip() == fmt["mime"]
    disposition = r.headers["content-disposition"]
    assert "attachment" in disposition
    assert f".{fmt['extension']}" in disposition


def test_every_notebook_export_route_is_a_format() -> None:
    """A new export route not in the list is a format no menu offers."""
    from bristlenose.server.app import create_app

    paths = create_app(dev=True).openapi()["paths"]
    routes = {p.rsplit("/", 1)[1] for p in paths if "/notebook/export." in p}
    assert routes == {f["route"] for f in CONTRACT["formats"]}
