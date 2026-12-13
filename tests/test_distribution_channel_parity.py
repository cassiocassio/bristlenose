"""The Mac tells its sidecar which build it is, in the names Python reads.

`DistributionChannel.wireName` (Swift) must name each of the Mac's builds with the
value `install_channel.DESKTOP_CHANNELS` (Python) expects, and `childEnvironment` must
send it. The mapping, not just the set, is the contract: a `.dmg` beta that said
"store" would never ask before an upgrade no release opens, and a store build that said
"dmg" would ask every App Store user (docs/design-schema-evolution.md plan step 6).
"""

from __future__ import annotations

import re
from pathlib import Path

from bristlenose.utils.install_channel import DESKTOP_CHANNEL_ENV, DESKTOP_CHANNELS

APP = Path(__file__).resolve().parents[1] / "desktop/Bristlenose/Bristlenose"


def _wire_names() -> dict[str, str]:
    source = (APP / "DistributionChannel.swift").read_text(encoding="utf-8")
    body = source[source.index("var wireName: String"):]
    body = body[: body.index("\n    }\n")]
    return dict(re.findall(r'case \.(\w+): return "(\w+)"', body))


def test_each_build_names_itself_as_python_expects() -> None:
    assert _wire_names() == {"debug": "debug", "developerID": "dmg",
                             "appStoreOrTestFlight": "store"}
    assert set(_wire_names().values()) == DESKTOP_CHANNELS


def test_every_spawn_is_told() -> None:
    source = (APP / "BristlenoseShared.swift").read_text(encoding="utf-8")
    assert f'env["{DESKTOP_CHANNEL_ENV}"] = DistributionChannel.current.wireName' in source
