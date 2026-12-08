"""Python side of the notebook writers contract (docs/design-notebook.md §9.4).

The notebook's copy writes the clipboard in the page, from the editor's live
selection (``frontend/src/islands/notebook/notebookWriters.ts``); the exports
write files on the server (``notebook_render.py``). Both read
``tests/fixtures/notebook-writers-contract.json``: each case is a document and
its block rows, and the Markdown and rich HTML the export writes for them. This
file holds the server to it, ``notebookWriters.test.ts`` the page. A rule
changed on one side fails the other's suite.

The expectations are the server's output. After a deliberate change to a
writer, rewrite them with ``BN_REGEN_NOTEBOOK_CONTRACT=1`` and read the diff.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from bristlenose.server.notebook_render import build, to_markdown, to_rich_html

FIXTURE = Path(__file__).parent / "fixtures" / "notebook-writers-contract.json"
CONTRACT = json.loads(FIXTURE.read_text(encoding="utf-8"))


def _render(case: dict[str, Any]) -> tuple[str, str]:
    names = {(s, c): n for s, c, n in CONTRACT["names"]}
    tags = {int(k): v for k, v in CONTRACT["tags"].items()}
    r = build(
        case["doc"], case["rows"], names=names, tags=tags,
        anonymise=case["anonymise"], include_clips=False,
    )
    return to_markdown(r), to_rich_html(r)


def test_regenerate_when_asked() -> None:
    if not os.environ.get("BN_REGEN_NOTEBOOK_CONTRACT"):
        pytest.skip("set BN_REGEN_NOTEBOOK_CONTRACT=1 to rewrite the expectations")
    for case in CONTRACT["cases"]:
        case["markdown"], case["html"] = _render(case)
    FIXTURE.write_text(json.dumps(CONTRACT, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


@pytest.mark.parametrize("case", CONTRACT["cases"], ids=lambda c: c["name"])
def test_server_writers_match_the_contract(case: dict[str, Any]) -> None:
    markdown, html = _render(case)
    assert markdown == case["markdown"]
    assert html == case["html"]


def test_every_case_writes_something() -> None:
    """A case whose expectations are empty pins nothing."""
    for case in CONTRACT["cases"]:
        assert case["markdown"].strip() and case["html"], case["name"]
