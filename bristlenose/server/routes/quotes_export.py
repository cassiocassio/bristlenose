"""Quotes export endpoints — CSV and XLSX downloads.

Both endpoints share the extraction layer in ``export_core.py``.
Column headers are passed from the frontend as ``col_headers`` (the server returns English
headers by default); the report's language arrives as ``lang`` and names the sentiments in it.
"""

from __future__ import annotations

import csv
import io
import logging
import re

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy.orm import Session
from starlette.responses import Response

from bristlenose.preferences import resolve_anonymise
from bristlenose.server.export_core import (
    ANONYMISED_HEADER,
    ExportableQuote,
    anonymised_header,
    attachment_disposition,
    csv_safe,
    excel_sheet_name,
    extract_quotes_for_export,
    parse_quote_ids,
)
from bristlenose.server.models import Project
from bristlenose.utils.text import safe_filename

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")

# ---------------------------------------------------------------------------
# Column headers (English defaults — frontend can pass translated headers)
# ---------------------------------------------------------------------------

#: The 11 export columns in order, matching ExportableQuote field order.
_DEFAULT_HEADERS = [
    "Quote",
    "Participant code",
    "Participant name",
    "Section",
    "Theme",
    "Sentiment",
    "Tags",
    "Starred",
    "Timecode",
    "Session",
    "Source file",
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _get_db(request: Request) -> Session:
    """Get the database session from app state."""
    db: Session = request.app.state.db_factory()
    return db


def _check_project(db: Session, project_id: int) -> Project:
    """Return the project or raise 404."""
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


#: What a workbook's XML cannot hold (openpyxl's own set); the CSV has no use for it either.
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _parse_headers(headers: str | None) -> list[str]:
    """Parse comma-separated translated headers, or return defaults."""
    if not headers:
        return list(_DEFAULT_HEADERS)
    parts = [h.strip() for h in headers.split(",") if h.strip()]
    if len(parts) == len(_DEFAULT_HEADERS):
        # The headings come from the query string, so they are caller-supplied like any
        # cell: formula-safe, and with the characters a workbook cannot hold taken out
        # (T25, trust map row 72).
        return [csv_safe(_CONTROL_CHARS.sub("", h)) for h in parts]
    return list(_DEFAULT_HEADERS)


def _sentiment_word(lang: str | None, key: str) -> str:
    """The sentiment in the report's language, from the words the report already shows
    (``enums.json``). English, no language and a language we lack keep the key as written
    before (N177); the Starred column's "Yes" is still English."""
    if not key or not lang:
        return key
    from bristlenose.i18n import canonical_locale, t_in

    locale = canonical_locale(lang)
    if locale == "en":
        return key
    word = t_in(locale, f"enums.sentiment.{key}")
    return key if word == f"enums.sentiment.{key}" else word


def _quote_to_row(q: ExportableQuote, lang: str | None = None) -> list[str]:
    """Convert an ExportableQuote to a list of string cell values."""
    return [
        q.text,
        q.participant_code,
        q.participant_name,
        q.section,
        q.theme,
        _sentiment_word(lang, q.sentiment),
        q.tags,
        "Yes" if q.starred else "",
        q.timecode,
        q.session,
        q.source_file,
    ]


# ---------------------------------------------------------------------------
# CSV endpoint
# ---------------------------------------------------------------------------


@router.get("/projects/{project_id}/export/quotes.csv")
async def export_quotes_csv(
    request: Request,
    project_id: int,
    quote_ids: str | None = Query(None, description="Comma-separated DOM IDs"),
    anonymise: bool | None = Query(None, description="Omit to use the Anonymise preference"),
    headers: str | None = Query(None, alias="col_headers",
                                description="Comma-separated translated column headers"),
    lang: str | None = Query(None, description="The report's language, for the sentiment words"),
) -> Response:
    """Export quotes as CSV with UTF-8 BOM."""
    db = _get_db(request)
    try:
        project = _check_project(db, project_id)
        ids = parse_quote_ids(quote_ids)
        anonymised = resolve_anonymise(anonymise)
        quotes = extract_quotes_for_export(db, project_id, ids, anonymise=anonymised)

        if not quotes:
            raise HTTPException(status_code=404, detail="No quotes match the filter")

        col_headers = _parse_headers(headers)

        # Build CSV in memory with UTF-8 BOM
        buf = io.StringIO()
        buf.write("\ufeff")  # UTF-8 BOM for Excel on Windows
        writer = csv.writer(buf)
        writer.writerow(col_headers)
        for q in quotes:
            writer.writerow(csv_safe(v) for v in _quote_to_row(q, lang))

        filename = f"{safe_filename(project.name)}-quotes.csv"
        return Response(
            content=buf.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": attachment_disposition(filename),
                ANONYMISED_HEADER: anonymised_header(anonymised),
            },
        )
    finally:
        db.close()


# ---------------------------------------------------------------------------
# XLSX endpoint
# ---------------------------------------------------------------------------


@router.get("/projects/{project_id}/export/quotes.xlsx")
async def export_quotes_xlsx(
    request: Request,
    project_id: int,
    quote_ids: str | None = Query(None, description="Comma-separated DOM IDs"),
    anonymise: bool | None = Query(None, description="Omit to use the Anonymise preference"),
    headers: str | None = Query(None, alias="col_headers",
                                description="Comma-separated translated column headers"),
    lang: str | None = Query(None, description="The report's language, for the sentiment words"),
) -> Response:
    """Export quotes as XLSX with frozen header row and auto-filter."""
    db = _get_db(request)
    try:
        project = _check_project(db, project_id)
        ids = parse_quote_ids(quote_ids)
        anonymised = resolve_anonymise(anonymise)
        quotes = extract_quotes_for_export(db, project_id, ids, anonymise=anonymised)

        if not quotes:
            raise HTTPException(status_code=404, detail="No quotes match the filter")

        col_headers = _parse_headers(headers)

        # Lazy import — openpyxl is heavy and only needed for XLSX
        from openpyxl import Workbook
        from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
        from openpyxl.styles import Font

        wb = Workbook()
        ws = wb.active
        ws.title = excel_sheet_name(project.name)

        # Header row (bold)
        bold = Font(bold=True)
        for col_idx, header in enumerate(col_headers, start=1):
            cell = ws.cell(row=1, column=col_idx, value=header)
            cell.font = bold

        # Data rows. Apply csv_safe() for parity with the CSV writer — defends
        # against formula injection (CWE-1236) if the .xlsx is reopened in a
        # spreadsheet app that evaluates leading =/+/-/@ cells.
        for row_idx, q in enumerate(quotes, start=2):
            for col_idx, value in enumerate(_quote_to_row(q, lang), start=1):
                # The workbook's XML cannot hold a control character (a form feed
                # pasted from a PDF): saving raised, and the route answered 500.
                # Strip first, then guard: the guard looks at the first character,
                # and a form feed in front of "=" is gone by the time it is saved.
                ws.cell(
                    row=row_idx, column=col_idx,
                    value=csv_safe(ILLEGAL_CHARACTERS_RE.sub("", value)),
                )

        # Freeze header row
        ws.freeze_panes = "A2"

        # Auto-filter on all columns
        last_col_letter = chr(ord("A") + len(col_headers) - 1)
        ws.auto_filter.ref = f"A1:{last_col_letter}{len(quotes) + 1}"

        # Auto-fit column widths (approximate)
        for col_idx, header in enumerate(col_headers, start=1):
            max_width = len(header)
            for q in quotes[:100]:  # Sample first 100 rows
                row = _quote_to_row(q, lang)
                val = row[col_idx - 1]
                max_width = max(max_width, min(len(val), 60))
            col_letter = chr(ord("A") + col_idx - 1)
            ws.column_dimensions[col_letter].width = max_width + 2

        # Write to bytes
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)

        filename = f"{safe_filename(project.name)}-quotes.xlsx"
        return Response(
            content=buf.getvalue(),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": attachment_disposition(filename),
                ANONYMISED_HEADER: anonymised_header(anonymised),
            },
        )
    finally:
        db.close()
