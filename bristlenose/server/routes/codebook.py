"""Codebook API endpoints — CRUD for codebook groups, tags, merge, and templates."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from bristlenose.server import speaker_slots
from bristlenose.server.autocode import of_applied_jobs
from bristlenose.server.codebook import CODEBOOK_TEMPLATES, get_template
from bristlenose.server.codebook_install import link_framework_once
from bristlenose.server.models import (
    _LEGACY_UNGROUPED_NAME,
    UNCATEGORISED_GROUP_NAME,
    UNCATEGORISED_GROUP_SUBTITLE,
    AutoCodeJob,
    CodebookGroup,
    Project,
    ProjectCodebookGroup,
    ProjectFrameworkState,
    ProposedTag,
    Quote,
    QuoteTag,
    TagDefinition,
)
from bristlenose.utils.text import nfc, tag_name_key

router = APIRouter(prefix="/api")


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------


class CodebookTagOut(BaseModel):
    id: int
    name: str
    count: int
    tentative_count: int = 0
    colour_index: int


class CodebookGroupOut(BaseModel):
    id: int
    name: str
    subtitle: str
    colour_set: str
    order: int
    tags: list[CodebookTagOut]
    total_quotes: int
    is_default: bool = False
    framework_id: str | None = None


class FrameworkMetaOut(BaseModel):
    title: str
    author: str


class CodebookResponse(BaseModel):
    groups: list[CodebookGroupOut]
    ungrouped: list[CodebookTagOut]  # deprecated — kept for back-compat, always []
    all_tag_names: list[str]
    #: framework_id -> DISTINCT quotes carrying any tag from that framework.
    #:
    #: ``CodebookGroupOut.total_quotes`` is distinct *within a group*, so summing
    #: it across a framework's groups double-counts every quote tagged in two of
    #: them -- which the client did, putting a number in front of the researcher
    #: larger than the number of quotes they have. The client cannot fix it: it
    #: holds counts, not quote ids. Register B6.
    framework_quote_totals: dict[str, int] = {}
    #: framework_id -> where its AutoCode stands, for the codebook pages' slot (owner,
    #: 24 Nov 2026): ``running`` (a pass is pending or running, the first apply or a
    #: catch-up), ``applied`` (it completed cleanly, however little it applied), or
    #: ``unfinished`` (stopped, failed or partly failed: the slot offers AutoCode again,
    #: to resume). Absent: never started. ``autocode_state`` says which.
    framework_autocode: dict[str, str] = {}
    #: framework_id -> its title and author, read from the codebook's YAML (the one
    #: source; ``/codebook/templates`` and the MCP tool read the same loader). Carried
    #: here because this route is embedded in the HTML export and ``/templates`` is
    #: not, so the tag sidebar can name a framework offline. Until 25 Nov 2026 the
    #: sidebar kept its own copy, which missed every codebook added after 10 Mar and
    #: showed "Yablonski" for Laws of UX. Absent: no bundled YAML has that id.
    frameworks: dict[str, FrameworkMetaOut] = {}
    #: The quotes AutoCode would code: the ones that count (``analysis_quotes``). The
    #: page's explainer says "AutoCode proposes 18 tags for 24 quotes."
    quote_count: int = 0


def autocode_state(job: AutoCodeJob) -> str:
    """``running``, ``applied`` or ``unfinished`` for one job (see ``framework_autocode``).

    ``running`` is the row's pending or running, or a stopped first apply whose runner
    is still landing its last batches and its cut (``first_apply_ending``): the chip
    re-reads the codebook only once that has settled, so the slot never offers a resume
    the server would refuse. Not a live task in general: a finished apply's task stays
    alive through the Signals build, and nothing re-reads the codebook when that ends.

    ``unfinished`` is every way a pass can end with quotes owed that only the
    researcher's click will code: a first apply that never finished (no
    ``completed_at``), a Stop or a failure of any pass (``cancelled``, ``failed``), a
    first apply with some batches failed (its ``failure_kind``), and a catch-up with
    some batches failed, which ends ``completed`` with no kind and says so only in its
    own counts (``catch_up_processed < catch_up_total``; batches a switch-off halted are
    not in ``catch_up_total``). A switch-off ends a catch-up ``completed`` and whole,
    and switching back on codes what it left, so that one reads ``applied``.
    """
    from bristlenose.server.autocode import first_apply_ending

    if job.status in ("pending", "running"):
        return "running"
    if job.status == "cancelled" and first_apply_ending(job.project_id, job.framework_id):
        return "running"
    if (
        job.status in ("failed", "cancelled")
        or job.failure_kind
        or (job.catch_up_total or 0) > (job.catch_up_processed or 0)
    ):
        return "unfinished"
    return "applied"


class CreateGroupRequest(BaseModel):
    name: str
    colour_set: str = "ux"
    subtitle: str = ""


class UpdateGroupRequest(BaseModel):
    name: str | None = None
    subtitle: str | None = None
    colour_set: str | None = None
    order: int | None = None


class CreateTagRequest(BaseModel):
    name: str
    group_id: int | None = None  # defaults to Uncategorised


class UpdateTagRequest(BaseModel):
    name: str | None = None
    group_id: int | None = None


class MergeTagsRequest(BaseModel):
    source_id: int
    target_id: int


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _get_db(request: Request) -> Session:
    db: Session = request.app.state.db_factory()
    return db


def _check_project(db: Session, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _tag_quote_ids(
    db: Session, tag_ids: list[int], counted: set[int],
) -> dict[int, set[int]]:
    """Return {tag_definition_id: the counted quotes it is on}.

    Tag definitions are shared by every project, so a bare QuoteTag query
    counts other projects' quotes too. ``counted`` is this project's
    ``speaker_slots.analysis_quotes``: a hidden quote counts nowhere (owner,
    22 Oct 2026)."""
    out: dict[int, set[int]] = {}
    if not tag_ids:
        return out
    rows = (
        db.query(QuoteTag.tag_definition_id, QuoteTag.quote_id)
        .filter(QuoteTag.tag_definition_id.in_(tag_ids))
        .all()
    )
    for tag_id, quote_id in rows:
        if quote_id in counted:
            out.setdefault(tag_id, set()).add(quote_id)
    return out


def _tag_tentative_counts(
    db: Session, project_id: int, tag_ids: list[int], counted: set[int],
) -> dict[int, int]:
    """Return {tag_definition_id: this project's pending_proposal_count}.

    A pending proposal on a quote that does not count (hidden, recoded out) is
    not in the AutoCode review either, so it is not a tentative tag here (N175). Nor
    is one of a first apply still coding, stopped or failed (``of_applied_jobs``, D32).
    """
    if not tag_ids:
        return {}
    rows = (
        db.query(ProposedTag.tag_definition_id, ProposedTag.quote_id)
        .join(Quote, Quote.id == ProposedTag.quote_id)
        .filter(
            Quote.project_id == project_id,
            ProposedTag.tag_definition_id.in_(tag_ids),
            ProposedTag.status == "pending",
            of_applied_jobs(),
        )
        .all()
    )
    out: dict[int, int] = {}
    for tag_id, quote_id in rows:
        if quote_id in counted:
            out[tag_id] = out.get(tag_id, 0) + 1
    return out


def _get_or_create_uncategorised(db: Session) -> CodebookGroup:
    """Return the default 'Uncategorised' codebook group, creating if needed.

    Also migrates the legacy 'Ungrouped' name from older databases.
    """
    group = db.query(CodebookGroup).filter_by(name=UNCATEGORISED_GROUP_NAME).first()
    if group:
        return group
    # Migrate legacy "Ungrouped" → "Uncategorised"
    legacy = db.query(CodebookGroup).filter_by(name=_LEGACY_UNGROUPED_NAME).first()
    if legacy:
        legacy.name = UNCATEGORISED_GROUP_NAME
        legacy.subtitle = UNCATEGORISED_GROUP_SUBTITLE
        db.flush()
        return legacy
    group = CodebookGroup(
        name=UNCATEGORISED_GROUP_NAME,
        subtitle=UNCATEGORISED_GROUP_SUBTITLE,
        colour_set="",
    )
    db.add(group)
    db.flush()
    return group


def _ensure_project_link(db: Session, project_id: int, group_id: int) -> None:
    """Ensure a ProjectCodebookGroup link exists for this project+group."""
    existing = (
        db.query(ProjectCodebookGroup)
        .filter_by(project_id=project_id, codebook_group_id=group_id)
        .first()
    )
    if not existing:
        max_order = (
            db.query(func.max(ProjectCodebookGroup.sort_order))
            .filter_by(project_id=project_id)
            .scalar()
        ) or 0
        db.add(ProjectCodebookGroup(
            project_id=project_id,
            codebook_group_id=group_id,
            sort_order=max_order + 1,
        ))


# ---------------------------------------------------------------------------
# GET /projects/{id}/codebook
# ---------------------------------------------------------------------------


@router.get("/projects/{project_id}/codebook")
def get_codebook(project_id: int, request: Request) -> CodebookResponse:
    """Return codebook groups, tags, and quote counts for a project."""
    db = _get_db(request)
    try:
        _check_project(db, project_id)

        # Ensure the Uncategorised default group exists and is linked
        uncategorised = _get_or_create_uncategorised(db)
        _ensure_project_link(db, project_id, uncategorised.id)
        db.commit()

        # Get all codebook groups linked to this project
        pcg_rows = (
            db.query(ProjectCodebookGroup)
            .filter_by(project_id=project_id)
            .order_by(ProjectCodebookGroup.sort_order)
            .all()
        )
        group_ids = [pcg.codebook_group_id for pcg in pcg_rows]

        # Load groups and their tags
        groups_map: dict[int, CodebookGroup] = {}
        all_tag_ids: list[int] = []
        for gid in group_ids:
            g = db.get(CodebookGroup, gid)
            if g:
                groups_map[gid] = g
                for td in g.tag_definitions:
                    all_tag_ids.append(td.id)

        # Get quote counts and tentative (pending proposal) counts per tag
        counted = {q.id for q in speaker_slots.analysis_quotes(db, project_id)}
        tagged = _tag_quote_ids(db, all_tag_ids, counted)
        tentative_counts = _tag_tentative_counts(db, project_id, all_tag_ids, counted)

        # Build response — Uncategorised is included as a regular group
        # with is_default=True, rendered last.
        group_list: list[CodebookGroupOut] = []
        all_tag_names: list[str] = []
        # Accumulated as groups are built, so no extra query: the per-tag quote
        # ids are already read to compute each group's own total.
        framework_quotes: dict[str, set[int]] = {}

        def _build_group(
            g: CodebookGroup, order: int, *, is_default: bool = False,
        ) -> CodebookGroupOut:
            tags_out: list[CodebookTagOut] = []
            seen_quotes: set[int] = set()
            for i, td in enumerate(g.tag_definitions):
                tag_quotes = tagged.get(td.id, set())
                tag_count = len(tag_quotes)
                tag_tentative = tentative_counts.get(td.id, 0)
                tags_out.append(CodebookTagOut(
                    id=td.id, name=td.name, count=tag_count,
                    tentative_count=tag_tentative, colour_index=i,
                ))
                all_tag_names.append(td.name)
                seen_quotes.update(tag_quotes)
            if g.framework_id:
                framework_quotes.setdefault(g.framework_id, set()).update(seen_quotes)
            return CodebookGroupOut(
                id=g.id,
                name=g.name,
                subtitle=g.subtitle,
                colour_set=g.colour_set,
                order=order,
                tags=tags_out,
                total_quotes=len(seen_quotes),
                is_default=is_default,
                framework_id=g.framework_id,
            )

        # User-created groups first
        for pcg in pcg_rows:
            g = groups_map.get(pcg.codebook_group_id)
            if not g or g.name == UNCATEGORISED_GROUP_NAME:
                continue
            group_list.append(_build_group(g, pcg.sort_order))

        # Uncategorised always last
        group_list.append(
            _build_group(uncategorised, 9999, is_default=True),
        )

        frameworks: dict[str, FrameworkMetaOut] = {}
        for fid in {g.framework_id for g in group_list if g.framework_id}:
            tmpl = get_template(fid)
            if tmpl is not None:
                frameworks[fid] = FrameworkMetaOut(title=tmpl.title, author=tmpl.author)

        jobs = db.query(AutoCodeJob).filter_by(project_id=project_id).all()
        return CodebookResponse(
            frameworks=frameworks,
            framework_quote_totals={
                fid: len(qs) for fid, qs in framework_quotes.items()
            },
            framework_autocode={job.framework_id: autocode_state(job) for job in jobs},
            quote_count=len(counted),
            groups=group_list,
            ungrouped=[],  # deprecated — kept for back-compat
            all_tag_names=sorted(set(all_tag_names)),
        )
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Group CRUD
# ---------------------------------------------------------------------------


@router.post("/projects/{project_id}/codebook/groups")
def create_group(
    project_id: int, request: Request, body: CreateGroupRequest,
) -> CodebookGroupOut:
    """Create a new codebook group and link it to the project."""
    db = _get_db(request)
    try:
        _check_project(db, project_id)
        max_order = (
            db.query(func.max(ProjectCodebookGroup.sort_order))
            .filter_by(project_id=project_id)
            .scalar()
        ) or 0
        group = CodebookGroup(
            name=body.name,
            subtitle=body.subtitle,
            colour_set=body.colour_set,
            sort_order=max_order + 1,
        )
        db.add(group)
        db.flush()
        db.add(ProjectCodebookGroup(
            project_id=project_id,
            codebook_group_id=group.id,
            sort_order=max_order + 1,
        ))
        db.commit()
        return CodebookGroupOut(
            id=group.id,
            name=group.name,
            subtitle=group.subtitle,
            colour_set=group.colour_set,
            order=max_order + 1,
            tags=[],
            total_quotes=0,
        )
    finally:
        db.close()


@router.patch("/projects/{project_id}/codebook/groups/{group_id}")
def update_group(
    project_id: int, group_id: int, request: Request, body: UpdateGroupRequest,
) -> dict[str, str]:
    """Update a codebook group's name, subtitle, colour_set, or order."""
    db = _get_db(request)
    try:
        _check_project(db, project_id)
        group = db.get(CodebookGroup, group_id)
        if not group:
            raise HTTPException(status_code=404, detail="Group not found")
        # Block editing name/subtitle of the default Uncategorised group
        if group.name == UNCATEGORISED_GROUP_NAME:
            if body.name is not None or body.subtitle is not None:
                raise HTTPException(
                    status_code=400,
                    detail="Cannot rename the Uncategorised group",
                )
        # Block editing name/subtitle of framework groups
        if group.framework_id is not None:
            if body.name is not None or body.subtitle is not None:
                raise HTTPException(
                    status_code=400,
                    detail="Cannot rename framework codebook groups",
                )
        if body.name is not None:
            group.name = body.name
        if body.subtitle is not None:
            group.subtitle = body.subtitle
        if body.colour_set is not None:
            group.colour_set = body.colour_set
        if body.order is not None:
            pcg = (
                db.query(ProjectCodebookGroup)
                .filter_by(project_id=project_id, codebook_group_id=group_id)
                .first()
            )
            if pcg:
                pcg.sort_order = body.order
        db.commit()
        return {"status": "ok"}
    finally:
        db.close()


@router.delete("/projects/{project_id}/codebook/groups/{group_id}")
def delete_group(
    project_id: int, group_id: int, request: Request,
) -> dict[str, str]:
    """Delete a codebook group. Moves its tags to Ungrouped."""
    db = _get_db(request)
    try:
        _check_project(db, project_id)
        group = db.get(CodebookGroup, group_id)
        if not group:
            raise HTTPException(status_code=404, detail="Group not found")
        if group.name == UNCATEGORISED_GROUP_NAME:
            raise HTTPException(
                status_code=400,
                detail="Cannot delete the Uncategorised group",
            )
        if group.framework_id is not None:
            raise HTTPException(
                status_code=400,
                detail="Cannot delete framework codebook groups",
            )
        # Move tags to Uncategorised — must flush before deleting the group
        # so SQLAlchemy doesn't try to null-cascade via the relationship.
        uncategorised = _get_or_create_uncategorised(db)
        _ensure_project_link(db, project_id, uncategorised.id)
        tag_ids = [td.id for td in group.tag_definitions]
        if tag_ids:
            db.query(TagDefinition).filter(
                TagDefinition.id.in_(tag_ids),
            ).update({TagDefinition.codebook_group_id: uncategorised.id})
            db.flush()
        # Expire the relationship so delete won't try to null-cascade
        db.expire(group, ["tag_definitions"])
        # Remove project link
        db.query(ProjectCodebookGroup).filter_by(
            project_id=project_id, codebook_group_id=group_id,
        ).delete()
        # Delete the group itself
        db.delete(group)
        db.commit()
        return {"status": "ok"}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Tag CRUD
# ---------------------------------------------------------------------------


@router.post("/projects/{project_id}/codebook/tags")
def create_tag(
    project_id: int, request: Request, body: CreateTagRequest,
) -> CodebookTagOut:
    """Create a new tag in the specified codebook group."""
    db = _get_db(request)
    try:
        _check_project(db, project_id)
        # Resolve target group — default to Uncategorised if not specified
        if body.group_id is not None:
            group = db.get(CodebookGroup, body.group_id)
            if not group:
                raise HTTPException(status_code=404, detail="Group not found")
            target_group_id = body.group_id
        else:
            uncategorised = _get_or_create_uncategorised(db)
            _ensure_project_link(db, project_id, uncategorised.id)
            group = uncategorised
            target_group_id = uncategorised.id
        # Duplicate guard (case-insensitive within this project)
        pcg_rows = (
            db.query(ProjectCodebookGroup)
            .filter_by(project_id=project_id)
            .all()
        )
        project_group_ids = [pcg.codebook_group_id for pcg in pcg_rows]
        if _tag_name_taken(db, project_group_ids, body.name):
            raise HTTPException(status_code=409, detail="Tag name already exists")
        colour_index = len(group.tag_definitions)
        td = TagDefinition(name=nfc(body.name.strip()), codebook_group_id=target_group_id)
        db.add(td)
        db.flush()
        _ensure_project_link(db, project_id, target_group_id)
        db.commit()
        return CodebookTagOut(id=td.id, name=td.name, count=0, colour_index=colour_index)
    finally:
        db.close()


def _tag_name_taken(
    db: Session, group_ids: list[int], name: str, except_id: int | None = None,
) -> bool:
    """Whether a tag in ``group_ids`` already has ``name``, matched by ``tag_name_key``.

    In Python, not SQL: SQLite's ``lower()`` folds ASCII only, and a name stored
    decomposed before names were composed on write (c091d37a8) never equals a
    composed one there, so the 409 let a twin through.
    """
    key = tag_name_key(name.strip())
    rows = (
        db.query(TagDefinition.id, TagDefinition.name)
        .filter(TagDefinition.codebook_group_id.in_(group_ids))
        .all()
    )
    return any(td_id != except_id and tag_name_key(td_name) == key for td_id, td_name in rows)


@router.patch("/projects/{project_id}/codebook/tags/{tag_id}")
def update_tag(
    project_id: int, tag_id: int, request: Request, body: UpdateTagRequest,
) -> dict[str, str]:
    """Rename a tag or move it to a different group."""
    db = _get_db(request)
    try:
        _check_project(db, project_id)
        td = db.get(TagDefinition, tag_id)
        if not td:
            raise HTTPException(status_code=404, detail="Tag not found")
        if body.name is not None:
            # Duplicate guard
            pcg_rows = (
                db.query(ProjectCodebookGroup)
                .filter_by(project_id=project_id)
                .all()
            )
            project_group_ids = [pcg.codebook_group_id for pcg in pcg_rows]
            if _tag_name_taken(db, project_group_ids, body.name, except_id=tag_id):
                raise HTTPException(status_code=409, detail="Tag name already exists")
            td.name = nfc(body.name.strip())
        if body.group_id is not None:
            group = db.get(CodebookGroup, body.group_id)
            if not group:
                raise HTTPException(status_code=404, detail="Target group not found")
            td.codebook_group_id = body.group_id
        db.commit()
        return {"status": "ok"}
    finally:
        db.close()


@router.delete("/projects/{project_id}/codebook/tags/{tag_id}")
def delete_tag(
    project_id: int, tag_id: int, request: Request,
) -> dict[str, str]:
    """Delete a tag and all its QuoteTag associations."""
    db = _get_db(request)
    try:
        _check_project(db, project_id)
        td = db.get(TagDefinition, tag_id)
        if not td:
            raise HTTPException(status_code=404, detail="Tag not found")
        # Remove all QuoteTag associations
        db.query(QuoteTag).filter_by(tag_definition_id=tag_id).delete()
        db.delete(td)
        db.commit()
        return {"status": "ok"}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Merge tags
# ---------------------------------------------------------------------------


@router.post("/projects/{project_id}/codebook/merge-tags")
def merge_tags(
    project_id: int, request: Request, body: MergeTagsRequest,
) -> dict[str, str]:
    """Merge source tag into target: reassign QuoteTags, delete source."""
    db = _get_db(request)
    try:
        _check_project(db, project_id)
        source = db.get(TagDefinition, body.source_id)
        target = db.get(TagDefinition, body.target_id)
        if not source:
            raise HTTPException(status_code=404, detail="Source tag not found")
        if not target:
            raise HTTPException(status_code=404, detail="Target tag not found")
        if source.id == target.id:
            raise HTTPException(status_code=400, detail="Cannot merge a tag with itself")
        # Get existing target quote IDs to avoid duplicates
        target_quote_ids = {
            row[0] for row in
            db.query(QuoteTag.quote_id).filter_by(tag_definition_id=target.id).all()
        }
        # Reassign source QuoteTags that aren't already on target
        source_qts = db.query(QuoteTag).filter_by(tag_definition_id=source.id).all()
        for qt in source_qts:
            if qt.quote_id in target_quote_ids:
                db.delete(qt)
            else:
                qt.tag_definition_id = target.id
        # Delete source tag
        db.delete(source)
        db.commit()
        return {"status": "ok"}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Codebook templates
# ---------------------------------------------------------------------------


class TemplateTagOut(BaseModel):
    name: str
    colour_set: str
    colour_index: int


class TemplateGroupOut(BaseModel):
    name: str
    subtitle: str
    colour_set: str
    tags: list[TemplateTagOut]


class TemplateOut(BaseModel):
    id: str
    title: str
    author: str
    description: str
    author_bio: str
    author_links: list[dict[str, str]]
    groups: list[TemplateGroupOut]
    enabled: bool
    imported: bool


class TemplateListResponse(BaseModel):
    templates: list[TemplateOut]


class ImportTemplateRequest(BaseModel):
    template_id: str


def _template_to_out(
    tmpl: object, *, imported: bool,
) -> TemplateOut:
    """Convert a CodebookTemplate dataclass to a TemplateOut response."""
    from bristlenose.server.codebook import CodebookTemplate

    t: CodebookTemplate = tmpl  # type: ignore[assignment]
    groups_out: list[TemplateGroupOut] = []
    for g in t.groups:
        tags_out = [
            TemplateTagOut(name=tag.name, colour_set=g.colour_set, colour_index=i)
            for i, tag in enumerate(g.tags)
        ]
        groups_out.append(TemplateGroupOut(
            name=g.name, subtitle=g.subtitle, colour_set=g.colour_set, tags=tags_out,
        ))
    return TemplateOut(
        id=t.id,
        title=t.title,
        author=t.author,
        description=t.description,
        author_bio=t.author_bio,
        author_links=[{"label": lbl, "url": url} for lbl, url in t.author_links],
        groups=groups_out,
        enabled=t.enabled,
        imported=imported,
    )


@router.get("/projects/{project_id}/codebook/templates")
def list_templates(
    project_id: int, request: Request,
) -> TemplateListResponse:
    """Return available codebook templates with their imported status."""
    db = _get_db(request)
    try:
        _check_project(db, project_id)

        # Find which framework IDs are actively imported (have PCG links)
        pcg_rows = (
            db.query(ProjectCodebookGroup)
            .filter_by(project_id=project_id)
            .all()
        )
        group_ids = [pcg.codebook_group_id for pcg in pcg_rows]
        imported_ids: set[str] = set()
        if group_ids:
            fw_rows = (
                db.query(CodebookGroup.framework_id)
                .filter(
                    CodebookGroup.id.in_(group_ids),
                    CodebookGroup.framework_id.isnot(None),
                )
                .distinct()
                .all()
            )
            # The query filters NULLs; the guard tells mypy the same.
            imported_ids = {r[0] for r in fw_rows if r[0] is not None}

        # `restorable` is gone (D20 option A — uninstall keeps nothing), and with
        # it register A3: the flag was computed instance-wide with no project
        # filter, so a framework installed in ANY project showed as restorable
        # in EVERY project. It could only ever have been misleading.

        templates_out = [
            _template_to_out(
                t,
                imported=t.id in imported_ids,
            )
            for t in CODEBOOK_TEMPLATES
        ]
        return TemplateListResponse(templates=templates_out)
    finally:
        db.close()


@router.post("/projects/{project_id}/codebook/import-template")
def import_template(
    project_id: int, request: Request, body: ImportTemplateRequest,
) -> CodebookResponse:
    """Import or restore a codebook template into the project.

    If the framework was previously imported and removed, orphaned groups
    are detected and re-linked (instant restore).  Previously-accepted
    proposals are reset to ``pending`` so the researcher can review them
    again (the corresponding QuoteTags were deleted on remove).
    """
    db = _get_db(request)
    try:
        _check_project(db, project_id)

        tmpl = get_template(body.template_id)
        if not tmpl:
            raise HTTPException(status_code=404, detail="Template not found")
        if not tmpl.enabled:
            raise HTTPException(status_code=400, detail="Template is not yet available")

        # Check if already actively imported
        pcg_rows = (
            db.query(ProjectCodebookGroup)
            .filter_by(project_id=project_id)
            .all()
        )
        group_ids = {pcg.codebook_group_id for pcg in pcg_rows}
        if group_ids:
            existing = (
                db.query(CodebookGroup)
                .filter(
                    CodebookGroup.id.in_(group_ids),
                    CodebookGroup.framework_id == body.template_id,
                )
                .first()
            )
            if existing:
                raise HTTPException(
                    status_code=409,
                    detail="Template already imported",
                )

        if not link_framework_once(db, project_id, tmpl):
            raise HTTPException(status_code=409, detail="Template already imported")

        # Return updated codebook
        return get_codebook(project_id, request)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Remove a framework
# ---------------------------------------------------------------------------


class RemoveFrameworkInfo(BaseModel):
    """Impact stats returned before/during framework removal."""

    tag_count: int
    quote_count: int
    has_autocode: bool = False


def _rehome_human_applications(
    db: Session, project_id: int, framework_id: str, tag_def_ids: list[int],
) -> None:
    """Keep what the researcher themselves applied when a codebook goes (N146 B).

    A codebook's tags are cheap to add and cheap to lose; a tag a researcher put on a
    quote by hand is their work and outranks anything the machine did. So every
    application of one of these tags that is the researcher's (``source == "human"``)
    moves to a tag of the same name in the researcher's own groups, made in
    Uncategorised if they have none, before the codebook's rows are deleted. The
    codebook's own applications (AutoCode, the builder) go with it, as before.

    The machine-authored sentiment framework is exempt: a human-applied sentiment tag
    is not researcher commitment (``_is_sentiment_tag``) and has no tag of the same
    name to move to, so it goes like the rest.
    """
    if framework_id == "sentiment" or not tag_def_ids:
        return
    project_quote_ids = db.query(Quote.id).filter_by(project_id=project_id)
    mine = (
        db.query(QuoteTag, TagDefinition.name)
        .join(TagDefinition, TagDefinition.id == QuoteTag.tag_definition_id)
        .filter(
            QuoteTag.tag_definition_id.in_(tag_def_ids),
            QuoteTag.source == "human",
            QuoteTag.quote_id.in_(project_quote_ids),
        )
        .all()
    )
    if not mine:
        return
    # The researcher's own tag of each name: oldest in a group with no framework.
    own: dict[str, int] = {}
    for td_id, name in (
        db.query(TagDefinition.id, TagDefinition.name)
        .join(CodebookGroup, CodebookGroup.id == TagDefinition.codebook_group_id)
        .filter(CodebookGroup.framework_id.is_(None))
        .order_by(TagDefinition.id)
        .all()
    ):
        own.setdefault(tag_name_key(name), td_id)
    floor: CodebookGroup | None = None
    for qt, name in mine:
        target = own.get(tag_name_key(name))
        if target is None:
            if floor is None:
                floor = _get_or_create_uncategorised(db)
            td = TagDefinition(name=name, codebook_group_id=floor.id)
            db.add(td)
            db.flush()
            target = own[tag_name_key(name)] = td.id
        # insert-or-ignore: the quote may already carry the researcher's own tag
        if not db.query(QuoteTag).filter_by(
            quote_id=qt.quote_id, tag_definition_id=target
        ).first():
            db.add(QuoteTag(quote_id=qt.quote_id, tag_definition_id=target, source="human"))
    db.flush()


@router.delete("/projects/{project_id}/codebook/remove-framework/{framework_id}")
def remove_framework(
    project_id: int, framework_id: str, request: Request,
) -> CodebookResponse:
    """Uninstall a framework from this project. Nothing is kept for a restore.

    **Except the researcher's own work (N146 B):** an application of one of its tags
    that the researcher made by hand moves to a tag of the same name in their own
    groups first (``_rehome_human_applications``).

    Deletes this project's quote-tag associations, its project links, its
    enable/disable opinion, and its AutoCode job with the proposals under it.
    The shared ``CodebookGroup`` / ``TagDefinition`` rows go too, but **only
    when no other project still links them** — they are instance-scoped, and
    deleting them because this project let go would strip the framework from
    every other study that still has it.

    **Nothing of the codebook's own is preserved** (the researcher's hand-made
    applications are, above). See D20 in ``docs/design-codebook-v2.md``: the
    "instant restore" the old branch promised had already stopped being true,
    and disable — which does preserve — is the reversible verb.
    """
    db = _get_db(request)
    try:
        _check_project(db, project_id)

        # Not while AutoCode is coding with it (owner, 24 Nov 2026: the page hides
        # Uninstall while a run goes). Deleting the job row did not stop the run: its
        # stop check reads only "cancelled", so it kept calling the model, for a
        # codebook that was gone. The native Codes menu reaches here too, so the
        # refusal is the server's, not only the button's absence.
        # The predicate: the row, a stopped first apply still landing its batches,
        # and a catch-up or a run's re-apply still coding. Not a finished apply's
        # task in general, which lives on through the Signals build and codes nothing.
        from bristlenose.server.autocode import first_apply_ending, live_reapply
        from bristlenose.server.refusal import RefusalError, RefusalReason

        running = (
            db.query(AutoCodeJob.id)
            .filter(
                AutoCodeJob.project_id == project_id,
                AutoCodeJob.framework_id == framework_id,
                AutoCodeJob.status.in_(("pending", "running")),
            )
            .first()
        )
        if (
            running is not None
            or first_apply_ending(project_id, framework_id)
            or live_reapply(project_id, framework_id) is not None
        ):
            raise RefusalError(
                409,
                RefusalReason.ALREADY_RUNNING,
                f"AutoCode is running for framework '{framework_id}'",
            )

        # Find all groups for this framework in this project
        pcg_rows = (
            db.query(ProjectCodebookGroup)
            .filter_by(project_id=project_id)
            .all()
        )
        group_ids = [pcg.codebook_group_id for pcg in pcg_rows]
        if not group_ids:
            raise HTTPException(status_code=404, detail="Framework not found")

        fw_groups = (
            db.query(CodebookGroup)
            .filter(
                CodebookGroup.id.in_(group_ids),
                CodebookGroup.framework_id == framework_id,
            )
            .all()
        )
        if not fw_groups:
            raise HTTPException(status_code=404, detail="Framework not found")

        fw_group_ids = [g.id for g in fw_groups]

        # Collect tag definition IDs
        tag_defs = (
            db.query(TagDefinition)
            .filter(TagDefinition.codebook_group_id.in_(fw_group_ids))
            .all()
        )
        tag_def_ids = [td.id for td in tag_defs]

        _rehome_human_applications(db, project_id, framework_id, tag_def_ids)

        # Delete quote-tag associations (tags removed from quotes as expected).
        #
        # SCOPED TO THIS PROJECT'S QUOTES. `TagDefinition` is instance-scoped —
        # one row serves every project that installed the framework — so
        # filtering on `tag_definition_id` alone deleted another project's tags
        # too. Register A1: uninstalling Nielsen from one study silently
        # stripped it from every other study in the same instance, with nothing
        # on screen to say so.
        if tag_def_ids:
            project_quote_ids = db.query(Quote.id).filter_by(project_id=project_id)
            db.query(QuoteTag).filter(
                QuoteTag.tag_definition_id.in_(tag_def_ids),
                QuoteTag.quote_id.in_(project_quote_ids),
            ).delete(synchronize_session=False)

        # Remove project links (hides framework from codebook view)
        db.query(ProjectCodebookGroup).filter(
            ProjectCodebookGroup.project_id == project_id,
            ProjectCodebookGroup.codebook_group_id.in_(fw_group_ids),
        ).delete(synchronize_session=False)

        # Forget the enable/disable opinion. Absence means enabled, so a framework
        # that was switched OFF, uninstalled, then reinstalled comes back fresh
        # (enabled) rather than resurrecting its greyed-out/folded state. Without
        # this the ProjectFrameworkState row survives the uninstall and the
        # re-import silently reappears disabled. (design-codebook-state-model.md §8:
        # "Stop tracking entirely is Remove (drops the link)".)
        db.query(ProjectFrameworkState).filter_by(
            project_id=project_id, framework_id=framework_id,
        ).delete(synchronize_session=False)

        # D20 option A — uninstall stops preserving.
        #
        # This block used to keep CodebookGroup, TagDefinition, AutoCodeJob and
        # ProposedTag "for instant restore on re-import without re-running the
        # LLM". That promise had already stopped being true: the restore branch
        # reset accepted proposals to `pending`, and under D4 (install *is*
        # apply) a reinstall fires a fresh job and re-spends anyway. Worse, the
        # two together produced duplicate proposals — resurrected rows and new
        # ones for the same quote, which `UniqueConstraint(job_id, quote_id)`
        # permits because they are different jobs.
        #
        # So the honest contract, in the user's words: "click uninstall and you
        # say byebye; if you are not sure, you disable." Disable is the
        # reversible one, and it already preserves everything.
        #
        # The project-scoped rows go unconditionally.
        # With the job go its proposals and its register of sent quotes.
        from bristlenose.server.autocode import delete_jobs

        delete_jobs(db, [
            r[0]
            for r in db.query(AutoCodeJob.id)
            .filter_by(project_id=project_id, framework_id=framework_id)
            .all()
        ])

        # The INSTANCE-scoped rows only when nothing else references them.
        # CodebookGroup and TagDefinition are shared across projects — the same
        # sharing that made A1 possible — so deleting them because *this*
        # project let go would strip the framework from every other study that
        # still has it. Check for a surviving link first.
        still_linked = {
            r[0]
            for r in db.query(ProjectCodebookGroup.codebook_group_id)
            .filter(ProjectCodebookGroup.codebook_group_id.in_(fw_group_ids))
            .all()
        }
        orphaned = [gid for gid in fw_group_ids if gid not in still_linked]
        if orphaned:
            db.query(TagDefinition).filter(
                TagDefinition.codebook_group_id.in_(orphaned)
            ).delete(synchronize_session=False)
            db.query(CodebookGroup).filter(
                CodebookGroup.id.in_(orphaned)
            ).delete(synchronize_session=False)

        db.commit()
        return get_codebook(project_id, request)
    finally:
        db.close()


@router.get(
    "/projects/{project_id}/codebook/remove-framework/{framework_id}/impact",
)
def remove_framework_impact(
    project_id: int, framework_id: str, request: Request,
) -> RemoveFrameworkInfo:
    """Return impact stats for removing a framework (tag and quote counts)."""
    db = _get_db(request)
    try:
        _check_project(db, project_id)

        pcg_rows = (
            db.query(ProjectCodebookGroup)
            .filter_by(project_id=project_id)
            .all()
        )
        group_ids = [pcg.codebook_group_id for pcg in pcg_rows]
        if not group_ids:
            return RemoveFrameworkInfo(tag_count=0, quote_count=0)

        fw_groups = (
            db.query(CodebookGroup)
            .filter(
                CodebookGroup.id.in_(group_ids),
                CodebookGroup.framework_id == framework_id,
            )
            .all()
        )
        fw_group_ids = [g.id for g in fw_groups]
        if not fw_group_ids:
            return RemoveFrameworkInfo(tag_count=0, quote_count=0)

        tag_defs = (
            db.query(TagDefinition)
            .filter(TagDefinition.codebook_group_id.in_(fw_group_ids))
            .all()
        )
        tag_def_ids = [td.id for td in tag_defs]
        tag_count = len(tag_def_ids)

        quote_count = 0
        if tag_def_ids:
            # Same project scope as the delete it describes. Unscoped, this
            # counted quotes in OTHER projects, so the confirmation overstated
            # the loss — and a confirmation whose number is wrong is worse than
            # none, because it is the number the researcher decides on.
            project_quote_ids = db.query(Quote.id).filter_by(project_id=project_id)
            counted = db.query(func.count(func.distinct(QuoteTag.quote_id))).filter(
                QuoteTag.tag_definition_id.in_(tag_def_ids),
                QuoteTag.quote_id.in_(project_quote_ids),
            )
            if framework_id != "sentiment":
                # What the researcher applied by hand is kept (N146 B), so it is not a loss.
                counted = counted.filter(QuoteTag.source != "human")
            quote_count = counted.scalar() or 0

        has_autocode = (
            db.query(AutoCodeJob)
            .filter_by(project_id=project_id, framework_id=framework_id)
            .first()
        ) is not None

        return RemoveFrameworkInfo(
            tag_count=tag_count, quote_count=quote_count, has_autocode=has_autocode,
        )
    finally:
        db.close()
