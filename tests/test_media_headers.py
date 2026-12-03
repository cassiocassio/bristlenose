"""What /media/ sends with a recording (docs/design-notebook.md §10).

The notebook plays clips in place from /media/, which carries no token (a
<video> can't send one). Only this origin may embed a recording, and a seek
must come back as a range, or a long recording loads whole before it plays.
"""

from __future__ import annotations

from pathlib import Path

from bristlenose.server.app import create_app
from tests.conftest import AuthTestClient
from tests.server_fixtures import cluster, quote, write_intermediate


def test_a_recording_is_for_this_origin_only_and_seeks_by_range(tmp_path: Path) -> None:
    write_intermediate(tmp_path, [cluster("S", [quote("p1", 10, "x")])])
    (tmp_path / "s1.mp4").write_bytes(b"\x00" * 4096)
    client = AuthTestClient(create_app(project_dir=tmp_path, dev=True, db_url="sqlite://"))
    r = client.get("/media/s1.mp4", headers={"Range": "bytes=100-199"})
    assert r.status_code == 206
    assert len(r.content) == 100
    assert r.headers["cross-origin-resource-policy"] == "same-origin"
