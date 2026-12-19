"""``/api/preferences``: the researcher-wide preferences a serve resolves.

docs/design-user-preferences.md. One preference today, Anonymise. Not under
``/projects/{id}``: it is the same for every study on the machine.

- **GET** returns the value this serve resolves now, which is what its next export or
  agent call will use, and whether this serve can store a change.
- **PUT** on the CLI's serve stores the choice in ``preferences.json``, where every other
  serve reads it on its next call. On a serve the Mac app hosts it records the value the
  app pushed (the app's UserDefaults is the truth there; the SPA in the app's web view
  asks the app through the bridge, never here). Either way it answers with the value it
  now resolves, so the caller can check its write landed.
"""

from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from bristlenose.preferences import (
    PreferencesNotWritableError,
    carrier_overrides_file,
    resolve_anonymise,
    set_host_anonymise,
    write_preference,
)

router = APIRouter(prefix="/api")


class PreferencesBody(BaseModel):
    anonymise: bool
    #: The Mac app's push number: a later push always has a higher one.
    revision: int | None = None


def _hosted() -> bool:
    return os.environ.get("_BRISTLENOSE_HOSTED_BY_DESKTOP") == "1"


@router.get("/preferences")
def get_preferences() -> dict[str, bool]:
    return {"anonymise": resolve_anonymise(), "hosted": _hosted()}


@router.put("/preferences")
def put_preferences(body: PreferencesBody) -> dict[str, bool]:
    if _hosted():
        if not set_host_anonymise(body.anonymise, body.revision):
            raise HTTPException(status_code=409, detail="a newer push has already arrived")
    elif carrier_overrides_file():
        # A write here would not apply: say so rather than echo a switch that stays put.
        raise HTTPException(status_code=409, detail="BRISTLENOSE_MCP_ANONYMISE is set where this server started, and it decides Anonymise")
    else:
        try:
            write_preference("anonymise", body.anonymise)
        except PreferencesNotWritableError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from None
    return {"anonymise": resolve_anonymise(), "hosted": _hosted()}
