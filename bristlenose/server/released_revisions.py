"""The migrations a release has shipped. Written by ``scripts/build-study-corpus.py``.

Derived from ``tests/fixtures/released-migrations.json``: a revision whose entry names a
release tag (``v…``), not only an uploaded beta. A ``.dmg`` beta or a Debug build asks
before an upgrade that includes any other revision, because no release could then open
the study (docs/design-schema-evolution.md plan step 6). The register is not shipped in
the package, so the fact travels here; ``tests/test_upgrade_consent.py`` fails if the two
disagree. Do not edit by hand.
"""

RELEASED = frozenset({
    "001",
    "002",
    "003",
    "004",
    "005",
    "006",
    "007",
    "008",
    "009",
    "010",
    "011",
    "012",
    "013",
    "014",
    "015",
    "016",
    "017",
    "018",
    "019",
    "020",
    "021",
    "022",
    "023",
    "024",
    "025",
    "026",
    "027",
    "028",
    "029",
    "3ad923b8d287",
    "4ea9999212a0",
})
