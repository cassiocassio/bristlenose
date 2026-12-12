"""What a build says when a newer Bristlenose has updated a study (plan step 6, R8).

Two facts make the message: who last changed the study's format (its ``study_format``
record, carried on ``StudyIsNewerError``) and how this build was installed. The words
are the owner's, approved 12 Dec 2026 in ``docs/mockups/newer-study-refusal.html``:

- A release names itself and says to update; the terminal gives this install's own
  command. Why a build is behind is never guessed.
- A ``.dmg`` beta's says only that beta or a later version can open it.
- A development build (``debug``, ``source``) names its build, and points at the copy
  it left from before its update when one is still there.
- The other side's kind ("for Mac", "for the command line") is named only when it
  differs from the reader's. The App Store and TestFlight are never named.

The terminal is English by design (CLI chrome); the Mac app has its own words, keyed by
the facts ``desktop_facts`` sends it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from bristlenose.server.db import StudyIsNewerError
    from bristlenose.server.study_format import LastWriter

MAC_CHANNELS = frozenset({"store", "dmg", "debug"})
DEVELOPMENT_CHANNELS = frozenset({"debug", "source"})

#: This install's own update command (the doctor's, fully qualified for Homebrew 6.0).
UPDATE_COMMANDS = {
    "brew": "brew upgrade cassiocassio/bristlenose/bristlenose",
    "pipx": "pipx upgrade bristlenose",
    "uv": "uv tool upgrade bristlenose",
    "snap": "sudo snap refresh bristlenose",
    "rpm": "sudo dnf upgrade bristlenose",
    "pip": "pip install --upgrade bristlenose",
}


def _short(version: str, ours: str) -> str:
    """``0.52`` for a release, unless that is this build's own minor too."""
    parts = version.split(".")
    if len(parts) == 3 and parts[:2] != ours.split(".")[:2]:
        return ".".join(parts[:2])
    return version


def kind(writer: LastWriter | None) -> str:
    """``release``, ``beta``, ``development`` or ``unknown``: what decides the words."""
    if writer is None or not writer.version:
        return "unknown"
    if writer.channel in DEVELOPMENT_CHANNELS:
        return "development"
    if writer.channel == "dmg":
        return "beta"
    return "release"


def terminal_lines(exc: StudyIsNewerError, reader_channel: str, ours: str) -> list[str]:
    """The refusal for the terminal: the fact, then what to do, if anything."""
    writer = exc.last_writer
    what = kind(writer)
    if writer is not None and what == "development":
        build = f", {writer.build}" if writer.build else ""
        lines = [f"A development build ({writer.version}{build}) last updated this project, "
                 "and no released Bristlenose can open it yet."]
        if exc.copy is not None:
            lines.append("Its pre-upgrade copy is in .bristlenose.")
        return lines
    mac = writer is not None and writer.channel in MAC_CHANNELS
    side = " for Mac" if mac else ""
    if writer is not None and what == "beta":
        return [f"A beta of Bristlenose {_short(writer.version, ours)}{side} updated this "
                "project, so only that beta or a later version can open it."]
    name = (f"Bristlenose {_short(writer.version, ours)}{side}" if writer is not None
            and what == "release" else "A newer Bristlenose")
    lines = [f"{name} last updated this project, and this version ({ours}) can’t open it."]
    command = UPDATE_COMMANDS.get(reader_channel)
    if command:
        lines.append(f"Update with: {command}")
    return lines


def desktop_facts(exc: StudyIsNewerError) -> dict[str, object]:
    """What the Mac app needs to say it in its own words (``@study-startup-refused``)."""
    writer = exc.last_writer
    return {
        "reason": "newer_study",
        "writer_kind": kind(writer),
        "writer_version": writer.version if writer else None,
        "writer_build": writer.build if writer else None,
        "writer_on_mac": bool(writer and writer.channel in MAC_CHANNELS),
        "copy": exc.copy.name if exc.copy is not None else None,
    }
