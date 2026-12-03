"""Whose name an anonymised output leaves out (docs/design-notebook.md §12.2).

One rule for every output that can remove names: a participant's name is blank,
their code is kept, and moderators' and observers' names stay. The boundary is
the participant line, not team membership: anonymisation protects research
subjects, not colleagues (docs/design-people.md §E decision 2).

The report export (``routes/export.py``), the notebook's renderer and its name
check call this. MCP's stricter rule (every name withheld,
``grounding._mcp_anonymise_active``) is the documented exception.
"""

from __future__ import annotations


def name_withheld(speaker_code: str) -> bool:
    """Is this speaker's name left out of an anonymised output? Participants' are."""
    return speaker_code.startswith("p")


def shown_name(speaker_code: str, name: str, *, anonymise: bool) -> str:
    """The name an output shows for a speaker: blank for a participant when anonymised."""
    return "" if anonymise and name_withheld(speaker_code) else name
