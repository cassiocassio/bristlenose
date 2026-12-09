"""Export endpoint — self-contained HTML report download.

Gathers all API data, embeds it as JSON in a self-contained HTML file
with the React SPA bundle inlined, and returns it as a file download.
Recipients can open the HTML in any modern browser without Bristlenose.
"""

from __future__ import annotations

import base64
import json
import logging
from datetime import datetime, timezone
from html import escape as html_escape
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from starlette.responses import Response

from bristlenose.i18n import canonical_locale, locale_resources
from bristlenose.server import speaker_slots
from bristlenose.server.anonymise import name_withheld
from bristlenose.server.routes.health import build_health_payload

logger = logging.getLogger(__name__)

#: Mirrors ``featureFlags.moderatorQuestionPill`` in the SPA, which gates the only reader of
#: the embedded moderator-question data. A seam: ``tests/test_serve_export_moderator_questions.py``
#: reads the frontend default and fails if the two disagree, so turning the pill on cannot
#: leave an export with no data for it.
MODERATOR_QUESTION_PILL_ENABLED = False

router = APIRouter(prefix="/api")

# Dedicated single-file export build (frontend/vite.export.config.ts) — one JS
# chunk + one CSS, inlined by _build_export_html so the artifact renders from
# file://.  Separate from the code-split serve build the SPA uses at runtime.
_EXPORT_STATIC_DIR = Path(__file__).resolve().parent.parent / "static-export"

# ---------------------------------------------------------------------------
# Offline coverage contract
# ---------------------------------------------------------------------------
#
# Every GET read endpoint under /projects/{project_id}/… must be EITHER embedded
# in the export (listed here, and produced by export_report below) OR explicitly
# annotated ``openapi_extra={"x-bn-offline": "server-only"}`` on its route.  The
# coverage gate (tests/test_serve_export_coverage.py) fails the build on any GET
# read path that is neither — so a new feature is offline-by-default and dropping
# it from the export is a deliberate, reviewed act, not silent drift.
#
# These are OpenAPI path templates (with {project_id} etc.), matched directly
# against ``app.openapi()["paths"]``.  Dynamic per-item paths (transcripts,
# moderator-question) are templated here and expanded to one embed key per item
# at build time.
EMBED_PATH_TEMPLATES: frozenset[str] = frozenset(
    {
        "/projects/{project_id}/info",
        "/projects/{project_id}/dashboard",
        "/projects/{project_id}/sessions",
        "/projects/{project_id}/tapestry",
        "/projects/{project_id}/quotes",
        "/projects/{project_id}/codebook",
        "/projects/{project_id}/people",
        "/projects/{project_id}/video-map",
        "/projects/{project_id}/signals/sentiment",
        "/projects/{project_id}/signals/codebooks",
        "/projects/{project_id}/signals/snapshot",
        "/projects/{project_id}/framework-states",
        "/projects/{project_id}/hidden-tag-groups",
        "/projects/{project_id}/transcripts/{session_id}",
        "/projects/{project_id}/quotes/{dom_id}/moderator-question",
        "/projects/{project_id}/discussion",
    }
)

# GET read paths that are DELIBERATELY not available offline — server-compute
# (LLM/ffmpeg), live integrations, download endpoints, or write-mirror reads whose
# state is already baked into /quotes.  Their UI affordance is hidden offline via
# ``isExportMode()`` guards (see ExportDropdown/MiroExportPanel/AutoCode etc.).
# Adding here is the explicit, reviewed opt-out the coverage gate demands; a new
# GET read that is in NEITHER set fails the gate.
SERVER_ONLY_PATH_TEMPLATES: frozenset[str] = frozenset(
    {
        # The popout player's subtitle track. Export v1 embeds no video, so
        # there is nothing for these subtitles to play over offline.
        "/projects/{project_id}/sessions/{session_id}/subtitles.vtt",
        # The tapestry's hover thumbnail: frames of the participant's screen. An exported
        # report carries no participant screens, as it carries no video; the SPA does not
        # fetch them under isExportMode().
        "/projects/{project_id}/sessions/{session_id}/turn-frames",
        # Transcription diagnostics (numbers about how Whisper heard each recording),
        # shown only with the diagnostics preference on. Not part of a deliverable.
        "/projects/{project_id}/transcription-quality",
        # The Screens lens: participants' screens and what was on them, read from the
        # recordings. Never in a deliverable, as the hover frames are not.
        "/projects/{project_id}/screens",
        # The researcher's notebook: its own door is Export Notebook…, and the report
        # export never carries the working draft (docs/design-notebook.md §12.6).
        "/projects/{project_id}/notebook",
        "/projects/{project_id}/notebook/render",  # the notebook's outputs; same door
        "/projects/{project_id}/notebook/export.docx",
        "/projects/{project_id}/notebook/export.html",
        "/projects/{project_id}/notebook/export.md",
        "/projects/{project_id}/notebook/share",  # the notebook's clip job; never embedded
        "/projects/{project_id}/notebook/share/download",
        "/projects/{project_id}/notebook/share/files",  # the Mac writes the export into a folder
        "/projects/{project_id}/notebook/share/file",
        "/projects/{project_id}/screens/still",
        "/projects/{project_id}/screens/status",  # whether the lens shows; never in an export
        "/projects/{project_id}/screens/arrangements",  # the researcher's board layouts; lens-only
        "/projects/{project_id}/signals/tags",  # no SPA callers; server-compute
        # Progressive delivery of findings while the lens is open. An exported
        # report has no server to stream from, and does not need one: the
        # findings this endpoint writes are already baked into the embedded
        # /signals/codebooks payload by the time an export is taken. The SPA
        # skips opening it under isExportMode().
        "/projects/{project_id}/signals/elaborations",
        "/projects/{project_id}/autocode/{framework_id}/proposals",
        "/projects/{project_id}/autocode/{framework_id}/status",
        "/projects/{project_id}/autocode/jobs",  # runs in flight, for a reload's chips; live only
        # The tag sidebar's AutoCode overview: proposals by confidence, and whether it is
        # open. Proposals never leave the server; the exported sidebar keeps the line alone.
        "/projects/{project_id}/tag-overview",
        "/projects/{project_id}/codebook/remove-framework/{framework_id}/impact",
        "/projects/{project_id}/codebook/tags/{tag_id}/builder",
        "/projects/{project_id}/codebook/templates",
        "/projects/{project_id}/deleted-badges",  # write-mirror; baked into /quotes
        "/projects/{project_id}/edits",  # write-mirror; baked into /quotes
        "/projects/{project_id}/export",  # the export endpoint itself
        "/projects/{project_id}/export/clips/status",
        "/projects/{project_id}/export/screens/status",
        "/projects/{project_id}/export/screens/miro/status",
        "/projects/{project_id}/export/quotes.csv",
        "/projects/{project_id}/export/quotes.xlsx",
        "/projects/{project_id}/export/figjam-board.json",  # a download; no board offline
        "/projects/{project_id}/hidden",  # write-mirror; baked into /quotes
        "/projects/{project_id}/agent-settings",  # MCP-surface switch; no agents offline
        "/projects/{project_id}/last-run",  # live run status
        "/projects/{project_id}/condition",  # live project condition — an export is a snapshot
        # Whether a session needs a paid re-analysis, and its cost: an act, and
        # an exported report cannot start a run (§J7 R3).
        "/projects/{project_id}/sessions/{session_id}/reanalyse",
        "/projects/{project_id}/miro/auth-url",
        "/projects/{project_id}/miro/status",
        "/projects/{project_id}/miro/board/status",  # a board build's progress; live only
        "/projects/{project_id}/starred",  # write-mirror; baked into /quotes
        "/projects/{project_id}/tags",  # write-mirror; baked into /quotes
    }
)


# ---------------------------------------------------------------------------
# Anonymisation (the rule: bristlenose/server/anonymise.py)
# ---------------------------------------------------------------------------

def _anonymise_data(endpoints: dict[str, Any]) -> None:
    """Strip participant names from all embedded data (shallow anonymisation).

    Keeps moderator (m*) and observer (o*) names.  Replaces participant
    (p*) full_name/short_name/role with empty strings.  Mutates ``endpoints``
    in place; keys are relative API paths (see export_report).

    The boundary is the *participant* line, not team membership: the ethics of
    anonymisation apply to research subjects, not to colleagues and
    collaborators, so a client-side observer is named and a participant is not
    (docs/design-people.md §E decision 2).  ``/sessions``' top-level
    ``moderator_names``/``observer_names`` are deliberately untouched for the
    same reason.
    """
    # People map
    people = endpoints.get("/people") or {}
    for code, info in people.items():
        if name_withheld(code):
            info["full_name"] = ""
            info["short_name"] = ""
            # role is the LLM-extracted job title.  SECURITY.md names
            # job-title-plus-employer as the canonical indirect identifier and
            # design-export-html.md decided it is removed when anonymised; it
            # renders nowhere in the SPA, so it was invisible in the UI and
            # present in View Source.
            info["role"] = ""

    # Dashboard sessions — speaker names + featured quotes
    dashboard = endpoints.get("/dashboard") or {}
    for sess in dashboard.get("sessions", []):
        for spk in sess.get("speakers", []):
            if name_withheld(spk.get("speaker_code", "")):
                spk["name"] = ""
    for fq in dashboard.get("featured_quotes", []):
        if name_withheld(fq.get("participant_id", "")):
            fq["speaker_name"] = ""

    # Sessions list — speakers
    sessions = endpoints.get("/sessions") or {}
    for sess in sessions.get("sessions", []):
        for spk in sess.get("speakers", []):
            if name_withheld(spk.get("speaker_code", "")):
                spk["name"] = ""
                # Carried for undo since 4 Oct 2026; blank them with the name.
                for field in ("full_name", "short_name"):
                    if field in spk:
                        spk[field] = ""

    # Quotes — speaker names in sections and themes, and in the two flat buckets
    # the same payload carries: ``uncategorised`` (pinned quotes the analysis files
    # nowhere; the Uncategorised floor draws them) and ``unjoined`` (quotes in no
    # section or theme and not on the floor).  Only the grouped lists were blanked
    # until 25 Oct 2026, so the floor named the participant in an anonymised report.
    quotes = endpoints.get("/quotes") or {}
    for group_key in ("sections", "themes"):
        for group in quotes.get(group_key, []):
            for q in group.get("quotes", []):
                if name_withheld(q.get("participant_id", "")):
                    q["speaker_name"] = ""
    for bucket_key in ("uncategorised", "unjoined"):
        for q in quotes.get(bucket_key, []):
            if name_withheld(q.get("participant_id", "")):
                q["speaker_name"] = ""

    # Transcripts — speaker names (one embed key per session)
    for key, tx in endpoints.items():
        if not key.startswith("/transcripts/") or not isinstance(tx, dict):
            continue
        for spk in tx.get("speakers", []):
            if name_withheld(spk.get("code", "")):
                spk["name"] = ""
        # Word-level timings carry the participant's own speech verbatim, and
        # reach the DB by a route that bypasses redaction entirely (the importer
        # backfills them from the pre-redaction intermediate).  Belt-and-braces
        # to the importer guard: an anonymised export drops them outright rather
        # than trusting that nothing upstream leaked in.  Nothing renders them —
        # the export has no video in v1 — so this costs the reader nothing, and
        # it only fires when the user asked for anonymisation, leaving the v2
        # media apparatus intact in an ordinary export.
        for seg in tx.get("segments", []):
            if isinstance(seg, dict):
                seg.pop("words", None)

    # Source filenames can carry participant names ("jane-doe.mov") — a recording
    # name re-carries the identity we just stripped from the speaker fields, so an
    # "anonymised" export would still name the participant in the Sessions view.
    # Neutralise to "<session_id><ext>" (keeps the media-type signal, drops name).
    def _neutralise_filename(sid: str, fn: str) -> str:
        if not sid:
            return ""
        ext = "." + fn.rsplit(".", 1)[1] if fn and "." in fn else ""
        return f"{sid}{ext}"

    for group in (sessions, dashboard):
        for sess in group.get("sessions", []):
            sid = sess.get("session_id", "")
            for sf in sess.get("source_files", []) or []:
                sf["filename"] = _neutralise_filename(sid, sf.get("filename", ""))
                if "path" in sf:
                    sf["path"] = sf["filename"]
            if "source_filename" in sess:
                sess["source_filename"] = _neutralise_filename(
                    sid, sess.get("source_filename", "")
                )

    # Discussion: codes only, no names (names come from /sessions, blanked
    # above). The guide is the researcher's document, not evidence: keep only
    # the lines that were asked, so its never-asked lines and planned-only
    # items leave with the anonymised report (plan §9.C).
    disc = (endpoints.get("/discussion") or {}).get("record")
    if isinstance(disc, dict):
        asked = {it.get("id") for sec in disc.get("sections", [])
                 for it in sec.get("items", []) if it.get("source") == "both"}
        for sec in disc.get("spine", []):
            sec["items"] = [it for it in sec.get("items", []) if it.get("id") in asked]
        for sec in disc.get("sections", []):
            sec["items"] = [it for it in sec.get("items", []) if it.get("source") != "planned"]
        # A guide section nobody asked about leaves too, title and all — a title
        # alone ("Your divorce and custody arrangements") is the guide talking.
        disc["spine"] = [sec for sec in disc.get("spine", []) if sec.get("items")]
        disc["sections"] = [sec for sec in disc.get("sections", [])
                            if sec.get("items") or sec.get("origin") == "emergent"]
        # The guide's file name can name the client ("Acme renewal guide.docx").
        disc["guide_file"] = ""

    # Project info (/info): project_name, session_count, participant_count are
    # fine — no PII.


def _strip_filesystem_paths(endpoints: dict[str, Any]) -> None:
    """Remove absolute filesystem paths from export data.

    Exported HTML is shared with stakeholders — leaking paths like
    ``/Users/cassio/interviews/sarah.mp4`` reveals the researcher's
    username and directory layout.  Replace ``path`` with ``filename``
    (already present) and blank out ``source_folder_uri``.  Mutates
    ``endpoints`` in place; keys are relative API paths.
    """
    # Sessions list — source_files[].path and source_folder_uri
    sessions = endpoints.get("/sessions") or {}
    for sess in sessions.get("sessions", []):
        for sf in sess.get("source_files", sess.get("sourceFiles", [])):
            if "filename" in sf:
                sf["path"] = sf["filename"]
            elif "path" in sf:
                sf["path"] = sf["path"].rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    # Blank the folder URI (absolute path as file:// URI)
    if "source_folder_uri" in sessions:
        sessions["source_folder_uri"] = ""
    if "sourceFolderUri" in sessions:
        sessions["sourceFolderUri"] = ""

    # Dashboard sessions — same structure
    dashboard = endpoints.get("/dashboard") or {}
    for sess in dashboard.get("sessions", []):
        for sf in sess.get("source_files", sess.get("sourceFiles", [])):
            if "filename" in sf:
                sf["path"] = sf["filename"]
            elif "path" in sf:
                sf["path"] = sf["path"].rsplit("/", 1)[-1].rsplit("\\", 1)[-1]


# ---------------------------------------------------------------------------
# Empty speakers
# ---------------------------------------------------------------------------

def _drop_empty_speakers(endpoints: dict[str, Any]) -> None:
    """Leave out the moderators and observers no paragraph is credited to
    (design-people.md §L4 P1, owner 1 Dec 2026).

    The app keeps them in ``/sessions``' ``empty_speakers`` because a picker
    still needs them: a hidden "Ana" blocks a second "Ana", and a named one is
    a place to put a paragraph back. A file has no picker, so they go, with
    their names. Every other payload already leaves them out at source
    (``Slot.shown``). Mutates ``endpoints`` in place.
    """
    for sess in (endpoints.get("/sessions") or {}).get("sessions", []):
        if isinstance(sess, dict) and "empty_speakers" in sess:
            sess["empty_speakers"] = []


# ---------------------------------------------------------------------------
# Hidden quotes
# ---------------------------------------------------------------------------

def _drop_notebook_fields(endpoints: dict[str, Any]) -> None:
    """Leave out which quotes are in the researcher's notebook. The report export
    never carries the working notebook (docs/design-notebook.md §12.6), and a
    quote's membership is part of it. Mutates ``endpoints`` in place."""
    quotes = endpoints.get("/quotes") or {}
    for group_key in ("sections", "themes"):
        for group in quotes.get(group_key, []):
            for q in group.get("quotes", []):
                q.pop("in_notebook", None)
    for bucket_key in ("uncategorised", "unjoined"):
        for q in quotes.get(bucket_key, []):
            q.pop("in_notebook", None)


def _drop_hidden_quotes(endpoints: dict[str, Any]) -> None:
    """Leave the researcher's hidden quotes out of the file (owner, 25 Nov 2026).

    Every other export (Miro, FigJam, CSV, clips, Screens) chooses its quotes
    through ``export_core``, which leaves hidden ones out. This one embeds the
    lenses' own payloads, and those carry a hidden quote flagged, so the app can
    un-hide it. A file cannot un-hide, and the hidden-quotes counter let its
    reader open every quote the researcher had set aside. So each one is removed
    wherever a payload holds it: the quote lists, the dashboard's featured
    candidates, the discussion record, the parked moderator-question keys, and
    each transcript's annotations and marks. A section or theme left with no
    quote goes, with its dashboard link. The transcript keeps the words, as it
    keeps every other unquoted passage: only the quote mark goes. Signals, the
    codebook counts and the tapestry already count no hidden quote (a signal
    card's written prose stays as it was generated: design-signals-follow-hide.md).
    Coverage and the session journey still count a hidden quote's passage, as
    the app does (owner, 22 Oct 2026: Sessions keeps it as the record).
    Mutates ``endpoints`` in place.
    """
    from bristlenose.server.heading_names import section_anchor, theme_anchor
    from bristlenose.server.routes.transcript import _highlight_quoted_text

    quotes = endpoints.get("/quotes") or {}
    hidden: set[str] = set()
    starred_hidden: set[str] = set()

    def keep(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        kept = []
        for q in rows:
            if q.get("is_hidden"):
                hidden.add(q["dom_id"])
                if q.get("is_starred"):
                    starred_hidden.add(q["dom_id"])
            else:
                kept.append(q)
        return kept

    # A section or theme whose every quote is hidden goes too: the lens would draw nothing
    # there, and its label and description, written over those quotes, would stay in the file.
    emptied: set[str] = set()
    for group_key, id_key, anchor in (
        ("sections", "cluster_id", section_anchor), ("themes", "theme_id", theme_anchor),
    ):
        groups = quotes.get(group_key, [])
        for group in groups:
            had = bool(group.get("quotes"))
            group["quotes"] = keep(group.get("quotes", []))
            if had and not group["quotes"]:
                emptied.add(anchor(group[id_key]))
        if group_key in quotes:
            quotes[group_key] = [
                g for g in groups if g.get("quotes") or anchor(g[id_key]) not in emptied
            ]
    for bucket_key in ("uncategorised", "unjoined"):
        if bucket_key in quotes:
            quotes[bucket_key] = keep(quotes[bucket_key])
    if quotes:
        quotes["total_quotes"] = max(0, quotes.get("total_quotes", 0) - len(hidden))
        quotes["total_starred"] = max(0, quotes.get("total_starred", 0) - len(starred_hidden))
        quotes["total_hidden"] = 0
        quotes["total_uncategorised"] = len(quotes.get("uncategorised", []))

    dashboard = endpoints.get("/dashboard") or {}
    if "featured_quotes" in dashboard:
        dashboard["featured_quotes"] = [
            q for q in dashboard["featured_quotes"]
            if not q.get("is_hidden") and q.get("dom_id") not in hidden
        ]
    stats = dashboard.get("stats") or {}
    for nav_key, count_key in (("sections", "sections_count"), ("themes", "themes_count")):
        if nav_key not in dashboard:
            continue
        before = len(dashboard[nav_key])
        dashboard[nav_key] = [n for n in dashboard[nav_key] if n.get("anchor") not in emptied]
        if count_key in stats:
            stats[count_key] = max(0, stats[count_key] - (before - len(dashboard[nav_key])))

    record = (endpoints.get("/discussion") or {}).get("record")
    if record and "quotes" in record:
        record["quotes"] = [q for q in record["quotes"] if q.get("dom_id") not in hidden]

    for key in [k for k in endpoints if k.startswith("/quotes/") and k.endswith("/moderator-question")]:
        if key.split("/")[2] in hidden:
            del endpoints[key]

    for key, tx in endpoints.items():
        if not key.startswith("/transcripts/") or not tx:
            continue
        annotations: dict[str, Any] = tx.get("annotations", {})
        gone = {qid for qid, ann in annotations.items() if ann.get("is_hidden") or qid in hidden}
        if not gone:
            continue
        for qid in gone:
            del annotations[qid]
        for seg in tx.get("segments", []):
            ids = seg.get("quote_ids", [])
            if not gone.intersection(ids):
                continue
            left = [qid for qid in ids if qid not in gone]
            seg["quote_ids"] = left
            seg["is_quoted"] = bool(left)
            # The marks as the transcript route draws them for these quotes alone.
            seg["html_text"] = _highlight_quoted_text(
                seg.get("text", ""),
                [(qid, annotations[qid].get("verbatim_excerpt", "")) for qid in left if qid in annotations],
            ) if left else None


# ---------------------------------------------------------------------------
# Logo embedding
# ---------------------------------------------------------------------------

_LOGOS_DIR = Path(__file__).resolve().parent.parent.parent / "theme" / "images"


def _build_logo_data_uris() -> dict[str, str]:
    """Return base64 data URIs for the light and dark logos.

    Embedded in the export payload so the footer logo renders when the
    exported HTML is opened from ``file://`` (no server to serve images).
    """
    result: dict[str, str] = {}
    for variant, fname in [("light", "bristlenose.png"), ("dark", "bristlenose-dark.png")]:
        p = _LOGOS_DIR / fname
        if p.is_file():
            b64 = base64.b64encode(p.read_bytes()).decode("ascii")
            result[variant] = f"data:image/png;base64,{b64}"
    return result


# ---------------------------------------------------------------------------
# HTML builder
# ---------------------------------------------------------------------------

# The namespaces the web report actually renders from.  The SPA's own loader
# asks for exactly these three; `desktop`, `cli`, `doctor`, `preflight`,
# `server` and `pipeline` are unreachable from a browser report and used to
# ship anyway — 1,802 KB of a 3.38 MB export, including Czech text for a
# --whisper-model flag.  See docs/design-export-locale.md.
_EXPORT_NAMESPACES = ("common", "settings", "enums")


def _build_export_html(
    export_data: dict[str, Any],
    theme_css: str,
    *,
    title: str | None = None,
) -> str:
    """Build a self-contained HTML file with the SPA + data inlined.

    The SPA is a dedicated single-file build (``static-export/app.js`` +
    ``app.css`` — one module, no cross-chunk imports; see
    ``frontend/vite.export.config.ts``).  Everything is inlined into ONE HTML so
    the artifact renders when opened directly from disk (``file://``): the older
    code-split bundle loaded chunks via ``blob:`` URLs, which browsers block as
    module scripts from an opaque file:// origin, and data: URL modules can't
    resolve their own sub-imports.  One inline ``<script type="module">``
    sidesteps both — and also works when served.
    """
    app_js_path = _EXPORT_STATIC_DIR / "app.js"
    app_css_path = _EXPORT_STATIC_DIR / "app.css"
    # Both are single outputs of the same build — a missing app.css means the
    # build is incomplete, and shipping a styleless-but-200 artifact is worse
    # than failing loud (asymmetric with the app.js check would hide it).
    if not app_js_path.is_file() or not app_css_path.is_file():
        raise HTTPException(
            status_code=500,
            detail=(
                "Export build not found or incomplete — run the single-file export "
                "build (frontend/vite.export.config.ts) first"
            ),
        )
    app_js = app_js_path.read_text(encoding="utf-8")
    app_css = app_css_path.read_text(encoding="utf-8")

    # Inline <script> safety: a literal </script> in the bundle would close the
    # inline element early.
    app_js = app_js.replace("</script>", "<\\/script>")

    # Build the data injection script.
    #
    # SECURITY: the embedded data includes UNTRUSTED content (transcript text from
    # third-party files, participant/tag/project names). ensure_ascii escapes only
    # code points > 127 — '<' '>' '&' are ASCII and pass through UNCHANGED, so a
    # '</script>' inside any embedded string would break out of the data <script>
    # and inject arbitrary markup/JS into the shared leave-behind (stored XSS).
    # Escape the HTML-significant ASCII to their \uXXXX JSON forms — valid inside a
    # JSON string literal and inert inside <script>. (U+2028/U+2029, the JS line
    # separators, are already \u-escaped by ensure_ascii since they are > 127.)
    data_json = json.dumps(export_data, ensure_ascii=True, separators=(",", ":"))
    data_json = (
        data_json.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )

    # Build the full HTML
    html_parts = [
        "<!doctype html>\n",
        '<html lang="en">\n',
        "<head>\n",
        '<meta charset="UTF-8" />\n',
        '<meta name="viewport" content="width=device-width, initial-scale=1.0" />\n',
        '<meta name="color-scheme" content="light dark" />\n',
        # Google Fonts — degrades to system font stack when offline
        '<link rel="preconnect" href="https://fonts.googleapis.com">\n',
        '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n',
        '<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400..700'
        '&display=swap" rel="stylesheet">\n',
        # The notebook's page carries its own title (escaped: it is the
        # researcher's text); the report keeps its own.
        f"<title>{html_escape(title) if title else 'Bristlenose Report'}</title>\n",
        # Theme CSS (tokens/atoms) + the SPA's own bundled CSS, both inlined.
        "<style>\n",
        theme_css,
        "\n</style>\n",
        "<style>\n",
        app_css,
        "\n</style>\n",
        "</head>\n",
        '<body class="bn-export-mode">\n',
        '<div id="bn-app-root" data-project-id="1"></div>\n',
        # Embedded data (before app scripts so it's available at module load)
        "<script>\n",
        "window.BRISTLENOSE_EXPORT=",
        data_json,
        ";\n</script>\n",
    ]

    # The whole SPA as ONE inline module — no external or blob: module scripts,
    # so it loads from a file:// (opaque) origin.  Vite's single-file build has
    # already resolved every cross-chunk import into this one chunk.
    html_parts.append('<script type="module">\n')
    html_parts.append(app_js)
    html_parts.append("\n</script>\n")

    html_parts.append("</body>\n</html>\n")

    return "".join(html_parts)


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------


@router.get("/projects/{project_id}/export")
def export_report(
    project_id: int,
    request: Request,
    anonymise: bool = Query(default=False),
    locale: str = Query(default=""),
) -> Response:
    """Export the project as a self-contained HTML report.

    Gathers all API data, embeds it in the React SPA shell, and returns
    a downloadable HTML file.

    Refused while the database holds a first analysis's partial delivery
    (docs/design-progressive-lenses.md §5.6) — the run is still going, or it
    stopped or failed before the whole report: the file would be a partial
    report, carrying rows for sessions it has no transcripts for.
    """
    progress = getattr(request.app.state, "progress", None)
    if progress is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                "The analysis did not finish; there is no whole report to export."
                if progress.ended
                else "The analysis is still running; export when it has finished."
            ),
        )
    from bristlenose.server.export_core import attachment_disposition
    from bristlenose.server.routes.codebook import get_codebook as _get_codebook_handler
    from bristlenose.server.routes.dashboard import (
        get_dashboard as _get_dashboard_handler,
    )
    from bristlenose.server.routes.dashboard import (
        get_project_info as _get_project_info_handler,
    )
    from bristlenose.server.routes.data import (
        get_framework_states as _get_framework_states_handler,
    )
    from bristlenose.server.routes.data import (
        get_hidden_tag_groups as _get_hidden_tag_groups_handler,
    )
    from bristlenose.server.routes.data import get_people as _get_people_handler
    from bristlenose.server.routes.discussion import get_discussion_payload
    from bristlenose.server.routes.quotes import _quote_dom_id
    from bristlenose.server.routes.quotes import (
        get_moderator_question as _get_moderator_question_handler,
    )
    from bristlenose.server.routes.quotes import get_quotes as _get_quotes_handler
    from bristlenose.server.routes.sessions import get_sessions as _get_sessions_handler
    from bristlenose.server.routes.signals import (
        get_codebook_analysis as _get_codebook_analysis_handler,
    )
    from bristlenose.server.routes.signals import (
        get_sentiment_analysis as _get_sentiment_analysis_handler,
    )
    from bristlenose.server.routes.signals import (
        get_stored_signal_snapshot as _get_stored_signal_snapshot_handler,
    )
    from bristlenose.server.routes.tapestry import get_tapestry as _get_tapestry_handler
    from bristlenose.server.routes.transcript import (
        get_transcript as _get_transcript_handler,
    )
    from bristlenose.utils.text import safe_filename

    # --- Gather data by calling existing route handlers ---
    # Each handler manages its own DB session (opens + closes).  We embed the
    # handlers' OWN return values serialised through FastAPI's jsonable_encoder
    # (the exact serializer the HTTP path uses), so the offline shape can never
    # drift from what the SPA sees over the wire.

    project_info = _get_project_info_handler(project_id, request)
    dashboard = _get_dashboard_handler(project_id, request)
    quotes = _get_quotes_handler(project_id, request)
    codebook = _get_codebook_handler(project_id, request)
    people = _get_people_handler(project_id, request)
    framework_states = _get_framework_states_handler(project_id, request)
    hidden_tag_groups = _get_hidden_tag_groups_handler(project_id, request)

    # get_sessions uses Depends(_get_db) — call with explicit db
    db = request.app.state.db_factory()
    try:
        sessions = _get_sessions_handler(project_id, request, db=db)
    finally:
        db.close()
    # The handler closes the session it is given.
    tapestry = _get_tapestry_handler(project_id, request, db=request.app.state.db_factory())
    # An export taken while serve is still drawing the scene strips would otherwise embed a
    # "working" mark. The file has no server to finish the job and never polls, so the sweep
    # would run for ever (design-motion.md §4.7.2: nothing shimmers forever).
    tapestry.strips_pending = False
    for ts in tapestry.sessions:
        ts.strip_state = None

    disc_db = request.app.state.db_factory()
    try:
        discussion = get_discussion_payload(disc_db, project_id, request.app.state.project_dir)
    finally:
        disc_db.close()

    # Sentiment analysis
    sentiment = _get_sentiment_analysis_handler(project_id, request, top_n=20)

    # Codebook analysis (async handler — call synchronously in this context)
    # The handler is async only because of optional LLM elaboration.
    # For export, we skip elaboration (elaborate=False) and call it in a
    # synchronous context.  FastAPI route handlers can call async functions
    # via asyncio.run() if needed, but get_codebook_analysis without
    # elaborate=True is effectively sync.
    import asyncio

    codebook_analysis = asyncio.run(
        _get_codebook_analysis_handler(project_id, request, top_n=20, elaborate=False)
    )
    signal_snapshot = _get_stored_signal_snapshot_handler(project_id, request)

    # Transcripts — one embed key per session
    transcripts: dict[str, object] = {}
    for sess in dashboard.sessions:
        try:
            transcripts[sess.session_id] = _get_transcript_handler(
                request, project_id, sess.session_id
            )
        except HTTPException as exc:
            # 404 = legitimately no transcript for this session (skip it). Any
            # other status is a real failure — don't swallow it into a session
            # that's silently absent from the embed and RouteErrors when the
            # recipient clicks it offline.
            if exc.status_code != 404:
                raise
            logger.warning("Export: transcript not found for %s", sess.session_id)

    # Moderator questions — one embed key per quote that HAS a preceding
    # moderator utterance.  Absence (404) is legitimate, not a coverage gap.
    # Skipped while the pill is parked: the only reader is gated off in the SPA, and
    # building this was six SQL statements per quote (9,346 at 1,500 quotes, about
    # 8 s at 3,000 — measured 4 Nov 2026) for data nothing opens.
    moderator_questions: dict[str, Any] = {}
    if MODERATOR_QUESTION_PILL_ENABLED:
        mod_db = request.app.state.db_factory()
        try:
            dom_ids = [
                _quote_dom_id(q)
                for q in speaker_slots.evidence_quotes(mod_db, project_id)
            ]
        finally:
            mod_db.close()
        for dom_id in dom_ids:
            try:
                moderator_questions[dom_id] = _get_moderator_question_handler(
                    project_id, dom_id, request
                )
            except HTTPException:
                pass  # no preceding moderator segment — normal, skip

    # --- Assemble the path-keyed embed (keys = relative API paths the SPA calls) ---
    endpoints: dict[str, Any] = {
        "/info": jsonable_encoder(project_info),
        "/dashboard": jsonable_encoder(dashboard),
        "/sessions": jsonable_encoder(sessions),
        "/tapestry": jsonable_encoder(tapestry),
        "/quotes": jsonable_encoder(quotes),
        "/codebook": jsonable_encoder(codebook),
        "/people": jsonable_encoder(people),
        "/video-map": None,
        "/signals/sentiment": jsonable_encoder(sentiment),
        "/signals/codebooks": jsonable_encoder(codebook_analysis),
        "/signals/snapshot": jsonable_encoder(signal_snapshot),
        "/framework-states": jsonable_encoder(framework_states),
        "/hidden-tag-groups": jsonable_encoder(hidden_tag_groups),
        "/discussion": jsonable_encoder(discussion),
    }
    for sid, tx in transcripts.items():
        endpoints[f"/transcripts/{sid}"] = jsonable_encoder(tx)
    for dom_id, mq in moderator_questions.items():
        endpoints[f"/quotes/{dom_id}/moderator-question"] = jsonable_encoder(mq)

    # --- Strip absolute filesystem paths (security: leaks username/dir structure) ---
    _strip_filesystem_paths(endpoints)

    # --- Leave hidden quotes out, as every other export does ---
    _drop_hidden_quotes(endpoints)

    # --- Leave out the speakers the report does not draw ---
    _drop_empty_speakers(endpoints)

    # --- The notebook stays out of the report (docs/design-notebook.md §12.6) ---
    _drop_notebook_fields(endpoints)

    # --- Anonymise if requested ---
    if anonymise:
        _anonymise_data(endpoints)

    export_data: dict[str, Any] = {
        "version": 2,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        # The researcher's UI language at export time — the SPA inits i18n from
        # this offline so the report reads in the language it was written in,
        # not the recipient's browser language.
        "locale": locale or None,
        # The chrome strings for that language and everything it falls back to,
        # embedded rather than bundled.  The export build no longer inlines any
        # locale JSON, so this is the only copy the offline report has — see
        # locale_resources() for why it is the whole chain and never the leaf.
        "localeResources": locale_resources(
            locale or "en", _EXPORT_NAMESPACES
        ),
        "health": build_health_payload(),
        "logos": _build_logo_data_uris(),
        "endpoints": endpoints,
    }

    # --- Read theme CSS ---
    # The running version's theme, like serve mode's serve_theme_css — never the
    # copy baked into the project at analysis time, which predates any upgrade
    # and would ship an export whose stylesheet is older than its React bundle.
    from bristlenose.stages.s12_render.theme_assets import load_default_css

    theme_css = load_default_css()

    # --- Build HTML ---
    html = _build_export_html(export_data, theme_css)

    # --- Filename ---
    # The name as the researcher typed it, in any script, as the CSV and XLSX
    # downloads have it. This was a slug until 17 Oct 2026, which kept only
    # a-z and digits: "駅の調査" lost the whole name and "Łódź" became "odz".
    name = safe_filename(project_info.project_name or "")
    if name == "_":  # nothing visible left ("???", a zero-width space)
        name = "bristlenose"
    # The language is part of what this file IS now, not a rendering choice the
    # reader can undo, so it belongs in the name — otherwise a researcher
    # exporting fr/de/it for a Swiss client gets three identical filenames in
    # Downloads.  The locale token rather than the native language name; it is
    # always one of SUPPORTED_LOCALES, so text from the request cannot reach
    # the filename.
    lang = canonical_locale(locale)
    filename = f"{name}-report-{lang}.html"

    return Response(
        content=html,
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Disposition": attachment_disposition(filename),
        },
    )
