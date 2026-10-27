"""Explicit owned server lifetime adapter; not a default workspace launcher."""
from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from fastapi import FastAPI

from bristlenose import study_checkpoint as cp
from bristlenose.output_paths import project_output_dir
from bristlenose.study_workspace import CheckpointWorkspace
from bristlenose.study_workspace_owner import own_workspace


@contextmanager
def workspace_application(project_dir: Path, workspace: CheckpointWorkspace, *,
                          dev: bool = False, verbose: bool = False) -> Iterator[FastAPI]:
    """Hold ownership before factory writes until server/lifespan fully returns.

    Uvicorn may log lifespan failure and return normally. Require positive
    lifespan completion before publishing a clean lifetime in that case too.
    Reload/workers are unsupported: their independently created factories must
    never escape this owner. The caller uses the prepared app, not an import string.
    """
    from bristlenose.server.app import create_app

    if dev or os.environ.get("_BRISTLENOSE_DEV") == "1":
        raise ValueError("workspace pilot does not support reload/dev mode")
    if project_output_dir(project_dir).resolve() != workspace.root.resolve():
        raise ValueError("workspace must match the served output folder")
    with own_workspace(workspace) as boundary:
        app = create_app(project_dir=project_dir, dev=False, verbose=verbose,
                         producer_boundary=boundary, workspace=workspace)
        yield app
        if (not app.state.producer_lifespan_started
                or not app.state.producer_lifespan_finished):
            raise cp.CheckpointError("workspace_server_unclean")
