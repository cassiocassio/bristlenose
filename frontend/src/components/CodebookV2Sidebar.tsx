/**
 * CodebookV2Sidebar — codebook navigation for the v2 lens, in the standard
 * left sidebar.
 *
 * WHY THIS REPLACED AN IN-LENS RAIL
 * ---------------------------------
 * v2 shipped its navigation as a `<nav className="v2-rail">` inside the lens's
 * own content column. That is not where this app puts content navigation, and
 * building it there meant rebuilding — badly — a component that already exists:
 * the left panel `SidebarLayout` renders for Quotes, Sessions, Codebooks and
 * Analysis. Everything that panel does was lost by being outside it:
 *
 *   - the toolbar toggle on macOS (`toggleLeftPanel`) and `[` in the SPA
 *   - drag-to-resize, with min/max clamping (`useDragResize`)
 *   - rail hover-to-peek and the overlay mode (`useTocOverlay`)
 *   - the `panel-state` bridge post, which is how the native View menu knows
 *     whether to say Show or Hide
 *   - the 6-column grid, so the lens's content never actually narrowed
 *
 * None of that is reimplementable per-lens, and none of it should be. The IA
 * this presents is unchanged — Default / Manual tags / Frameworks, one row per
 * codebook, provenance under the title. The container, the typography and the
 * behaviours are now the house ones.
 *
 * TYPOGRAPHY IS THE SHIPPED NAVIGATOR'S, NOT A V2 DIALECT
 * -------------------------------------------------------
 * `.toc-heading` for sections and `.toc-link` + `.codebook-toc-link` for rows,
 * exactly as `CodebookSidebar` uses them — so section headings, row size,
 * weight, hover underline and the selected state all come from
 * `theme/organisms/sidebar.css` rather than being restated here.
 *
 * The selected state is the one worth naming: the rail used
 * `--bn-colour-active-bg`, which is `#f0fdf4` — a mint green, the palette's
 * *success* background. `.toc-link.active` uses `--bn-nav-selection-bg` (a
 * neutral `#efefef`) with the accent colour and emphasis weight. Selection is
 * not success, and a navigator that tints its current row green is telling the
 * researcher something that is not true.
 *
 * THE SWITCH STAYS
 * ----------------
 * Enable/disable rides on the row, at the size settled during the prototype:
 * the platform `<input type="checkbox" switch>` where the browser has it, and a
 * 26×15 `.sw.mini` fallback where it does not. That is a deliberate departure
 * from `CodebookSidebar`'s status *dot* — v2's rail is where a codebook is
 * turned on and off, and the dot only reports.
 *
 * @module CodebookV2Sidebar
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  getCodebook,
  getCodebookTemplates,
  getFrameworkStates,
  putFrameworkStates,
} from "../utils/api";
import type { CodebookResponse, TemplateListResponse } from "../utils/types";
import { resolveSelectedId, selectCodebookV2, useCodebookV2Store } from "../contexts/CodebookV2Store";
import { adoptFrameworkDisabled } from "../contexts/SidebarStore";
import { addJob, getJobs, newJobId, removeJob } from "../contexts/ActivityStore";
import { liveTentativeTotal, stampedRead, usePlayback } from "../contexts/AutoCodePlaybackView";
import { useProjectName } from "../contexts/ProjectNameStore";
import { isExportMode } from "../utils/exportData";
import i18n from "../i18n";

// ── The platform switch ────────────────────────────────────────────────────

/** True when this browser renders the real platform switch. */
const NATIVE_SWITCH = (() => {
  if (typeof document === "undefined") return false;
  const probe = document.createElement("input");
  probe.type = "checkbox";
  return "switch" in probe;
})();

// ── Types ──────────────────────────────────────────────────────────────────

export interface V2NavBook {
  /** `framework_id`, or `""` for the floor. */
  id: string;
  title: string;
  /** A person for a framework; for a built-in, where it came from (D23). */
  provenance: string;
  /** True when the provenance is a name and gets the D19 weight. */
  provenanceIsPerson: boolean;
  /** The researcher's own tags — no switch, no install (D20). */
  floor: boolean;
  enabled: boolean;
  /** Undecided proposals, for the count badge (D10). */
  pending: number;
  /** Under "Default" rather than "Frameworks" — derived from an absent author. */
  builtIn: boolean;
}

// ── Enable control ─────────────────────────────────────────────────────────

function EnableControl({
  book,
  onToggle,
}: {
  book: V2NavBook;
  onToggle: (id: string, enabled: boolean) => void;
}) {
  // The floor is not a codebook you can switch off — it is your own tags.
  if (book.floor) return null;

  const stop = (e: { stopPropagation: () => void }) => e.stopPropagation();

  if (NATIVE_SWITCH) {
    return (
      <input
        className="enable"
        type="checkbox"
        // @ts-expect-error — `switch` is a real attribute in Safari 17.4+ and is
        // not yet in the React DOM typings. Rendering it is the point: this is
        // the platform control, not an approximation of one.
        switch=""
        checked={book.enabled}
        aria-label={book.title}
        onClick={stop}
        onChange={(e) => onToggle(book.id, e.target.checked)}
      />
    );
  }
  return (
    <span
      className={`sw mini ${book.enabled ? "" : "offstate"}`}
      role="switch"
      tabIndex={0}
      aria-checked={book.enabled}
      aria-label={book.title}
      onClick={(e) => {
        stop(e);
        onToggle(book.id, !book.enabled);
      }}
      onKeyDown={(e) => {
        if (e.key !== "Enter" && e.key !== " ") return;
        e.preventDefault();
        stop(e);
        onToggle(book.id, !book.enabled);
      }}
    />
  );
}

// ── Row ────────────────────────────────────────────────────────────────────

/**
 * The undecided-proposal count (D10), in a fixed-width slot.
 *
 * The slot keeps the title at one width whatever the number does (it lands live
 * during AutoCode, and falls as proposals are reviewed), so the title never
 * re-wraps under the researcher. `keepSlot` holds it, empty, once the row has
 * shown a count, so reviewing the last proposal does not move the title either;
 * a row that never had one gets no slot and keeps its full width.
 *
 * The figure is `aria-hidden` and the words are screen-reader text, so VoiceOver
 * reads "5 tentative", not a stray "5" after the codebook's name. The tooltip
 * says the same to a pointer. One shipped key, plural in every locale.
 */
function PendingCount({ count, keepSlot }: { count: number; keepSlot: boolean }) {
  const { t } = useTranslation();
  if (count <= 0 && !keepSlot) return null;
  if (count <= 0) return <span className="v2-nav-pending-slot" />;
  const label = t("codebook.tentativeCount", { count });
  return (
    <span className="v2-nav-pending-slot">
      <span className="v2-nav-pending" aria-hidden="true" title={label}>
        {count}
      </span>
      <span className="bn-sr-only">{label}</span>
    </span>
  );
}

function Row({
  book,
  selected,
  onToggle,
  readOnly,
  keepSlot,
}: {
  book: V2NavBook;
  selected: boolean;
  onToggle: (id: string, enabled: boolean) => void;
  readOnly: boolean;
  keepSlot: boolean;
}) {
  return (
    // `.toc-link` + `.codebook-toc-link` are the shipped navigator's row — same
    // padding, radius, size, weight, hover underline and selected treatment.
    // `.v2-nav-row` adds only what a two-line row with a trailing control needs.
    // <a href="#"> is a JS action, not navigation; native Enter activation on
    // the anchor handles keyboard, as it does in CodebookSidebar.
    // eslint-disable-next-line jsx-a11y/anchor-is-valid
    <a
      href="#"
      className={`toc-link codebook-toc-link v2-nav-row${selected ? " active" : ""}${
        book.enabled ? "" : " codebook-disabled"
      }`}
      aria-current={selected ? "location" : undefined}
      onClick={(e) => {
        e.preventDefault();
        selectCodebookV2(book.id);
      }}
      data-testid={`bn-v2-nav-row-${book.id || "floor"}`}
    >
      <span className="v2-nav-text">
        <span className="codebook-toc-label">{book.title}</span>
        {/* A PERSON ONLY. The slot held a system fact too ("On by default",
            "Available by default"), styled down so it would not borrow D19's
            weight — but styling was answering the wrong question. In a LIST the
            eye reads the second line as one slot with one meaning, and two rows
            apart it said "who made this" and "how this is configured". That
            reads as a false parallel however lightly it is set, and neither
            fact helps choose a codebook, which is all this rail is for.

            The page keeps it (`.pg-author`), and correctly: there is one
            codebook on screen, so no comparison is invited and the
            configuration state is useful context. Same datum, different job —
            the list compares, the page explains. Revises D23, which assumed the
            two could share a slot if they differed in weight. */}
        {book.provenanceIsPerson && book.provenance && (
          <span className="v2-nav-provenance">{book.provenance}</span>
        )}
      </span>
      <PendingCount count={book.pending} keepSlot={keepSlot} />
      {!readOnly && <EnableControl book={book} onToggle={onToggle} />}
    </a>
  );
}

/** Every codebook currently switched off — the whole set, always.
 *
 * The endpoint is a REPLACEMENT, not a patch: `put_framework_states` deletes
 * every row for the project and re-inserts only what the body carried ("PUT
 * replaces the entire stored map. Absence means enabled."). So a write that
 * names only the switch that moved deletes every OTHER codebook's `false` row,
 * and they all come back on — one codebook off at a time. Written in 3cdf085e,
 * reachable from the moment v1 was deleted and this navigator became the only
 * door to the switch, and shipped in 0.29.0.
 *
 * Worse than the switch: absence reads as an OFF→ON transition, so the wiped
 * rows are handed to `_start_catch_ups` and any of them with a completed job and
 * newer sessions begins a catch-up delta — AutoCode runs, and the LLM spend
 * with them, from flipping an unrelated switch.
 *
 * Hence: every write carries the whole set, which is the shape v1's
 * `setFrameworkDisabled` used — and the same set mirrors into SidebarStore, so
 * the lenses that read the switch from there agree with this one before a
 * reload. The floor has no switch and no `framework_id`, so it never appears.
 */
function disabledIds(books: V2NavBook[]): string[] {
  return books.filter((b) => b.id && !b.enabled).map((b) => b.id);
}

// ── Component ──────────────────────────────────────────────────────────────

export function CodebookV2Sidebar() {
  // GRADUATION. This lens was English-only by design while it was dev-gated
  // (D29); it became the only Codebook lens on 31 Aug 2026, so its chrome
  // needs the locale keys the shipped lens already had. Most are REUSED rather
  // than seeded: `yourTags`, `builtIn`, `importCodebook`, `removeFromCodebook`
  // and `projectTagsHeading` are v1's, already translated in 21 locales, and
  // v2 inherits them along with the name and the icon.
  const { t } = useTranslation();
  const { selectedId: storedId } = useCodebookV2Store();
  const [books, setBooks] = useState<V2NavBook[] | null>(null);
  // The codebook read the books were built from, stamped, so a running AutoCode's landed
  // tentative tags stand in for its pending count until the run has handed over
  // (contexts/AutoCodePlaybackView.ts): the badge never shows a tag the lens has not played.
  const [read, setRead] = useState<CodebookResponse | null>(null);
  const playback = usePlayback();
  const readOnly = isExportMode();
  const [searchParams, setSearchParams] = useSearchParams();
  // On the catalogue no codebook is current, and Browse, which opens it, is
  // disabled rather than hidden: a button that vanishes moves the rows under it
  // (owner, 24 Nov 2026).
  const inLibrary = searchParams.get("view") === "library";

  // Each load also sets the store's mirror of the switch (the badges, the tag
  // sidebar and autocomplete read it) to what the server holds, so after a
  // switch that did not save, or two toggles answered out of order, the
  // badges agree with the server.
  const load = useCallback(() => {
    // One pass. `/codebook/templates` is SERVER_ONLY, so it is absent from an
    // export — tolerated separately (Q14): unavailable offline is not the same
    // as broken, and the navigator must still list what the reader has.
    // The project's name is not read here: the floor book's title takes it
    // from ProjectNameStore at render (`shown`), so a rename reaches it.
    Promise.all([
      stampedRead(getCodebook),
      getCodebookTemplates().catch(() => null),
      getFrameworkStates(),
    ])
      .then(([codebook, templates, states]) => {
        const built = buildBooks(codebook, templates, states, "");
        setRead(codebook);
        setBooks(built);
        adoptFrameworkDisabled(new Set(disabledIds(built)));
      })
      // A read that fails keeps what is shown (none, on a first load).
      .catch((err: unknown) => {
        console.error("Codebook navigator read failed:", err);
        setBooks((prev) => prev ?? []);
      });
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  // The lens and this navigator both mutate the codebook (install, uninstall,
  // authoring), and neither owns the other. `codebook-changed` is the event the
  // shipped sidebar already listens on, so v2 joins that convention rather than
  // inventing a second one.
  useEffect(() => {
    const handler = () => load();
    window.addEventListener("codebook-changed", handler);
    return () => window.removeEventListener("codebook-changed", handler);
  }, [load]);

  const onToggle = useCallback(
    (id: string, enabled: boolean) => {
      if (!books) return;
      // Computed here rather than inside the setter: the same array is both the
      // optimistic state and the payload, so the write can never disagree with
      // what the researcher is looking at.
      const next = books.map((b) => (b.id === id ? { ...b, enabled } : b));
      // Optimistic: the switch is the researcher's statement, not a request for
      // permission. A failure re-reads rather than silently reverting.
      setBooks(next);
      const off = disabledIds(next);
      // The other lenses read the switch from SidebarStore, not from here, and
      // hydration is once-per-session — so without this the badges, the Quotes
      // tag sidebar and autocomplete keep showing a switched-off codebook until
      // a reload. v1 got this for free: its one writer did both.
      adoptFrameworkDisabled(new Set(off));
      // putFrameworkStates never rejects: a write that did not save has said
      // so ("Couldn't save") and answers `status: "error"`, and the switch and
      // the badges go back to what the server holds.
      const before = books;
      putFrameworkStates(Object.fromEntries(off.map((id) => [id, false]))).then((res) => {
        if (res.status !== "error") {
          // Switching a codebook back on re-codes the sessions added while it was
          // off, which is LLM spend (§4a), and the server names the codebooks that
          // began one. Each becomes a chip, or the spend runs unseen and its tags
          // arrive unannounced (R12). One chip per run, and the codebook's last
          // catch-up chip goes, as for AutoCode runs.
          for (const fid of res.catchUp) {
            for (const [jobId, job] of getJobs()) {
              if (job.type === "catchup" && job.frameworkId === fid) removeJob(jobId);
            }
            addJob(newJobId(`catchup:${fid}`), {
              type: "catchup",
              frameworkId: fid,
              frameworkTitle: next.find((b) => b.id === fid)?.title ?? fid,
            });
          }
          window.dispatchEvent(new CustomEvent("codebook-changed"));
          return;
        }
        // Back to before the switch, then re-read in case the server moved.
        setBooks(before);
        adoptFrameworkDisabled(new Set(disabledIds(before)));
        load();
      });
    },
    [books, load],
  );

  // The catalogue is a URL, not component state (D22), so this goes to exactly
  // where the lens's own Browse Library button goes — `?view=library` on this
  // route, which `CodebookV2` reads back. Deep-linkable, survives a reload, and
  // Back returns to the codebook rather than leaving the lens. A custom event
  // would have been the v1 idiom and would have lost all three.
  const openLibrary = useCallback(() => {
    setSearchParams(
      (prev) => {
        const p = new URLSearchParams(prev);
        p.set("view", "library");
        return p;
      },
      // Not `replace`: opening the catalogue is a navigation the researcher
      // chose, so Back should close it again.
      { replace: false },
    );
  }, [setSearchParams]);

  const projectName = useProjectName();
  const shown = useMemo(
    () =>
      books?.map((b) => {
        const live = b.id ? liveTentativeTotal(playback, b.id, read) : null;
        const named = b.floor ? { ...b, title: floorBookTitle(projectName ?? "") } : b;
        return live === null ? named : { ...named, pending: live };
      }) ?? null,
    [books, playback, read, projectName],
  );

  // The rows that have shown a count since this navigator mounted, so their slot
  // stays when the count reaches zero (PendingCount). React's pattern for state
  // kept from earlier renders: a guarded update during render, which re-renders
  // at once and settles, since a row only ever joins. A fresh mount starts empty,
  // where nothing can move because nothing was drawn yet.
  const [counted, setCounted] = useState<ReadonlySet<string>>(() => new Set());
  const newlyCounted = (shown ?? [])
    .filter((b) => b.pending > 0 && !counted.has(b.id || "floor"))
    .map((b) => b.id || "floor");
  if (newlyCounted.length > 0) setCounted(new Set([...counted, ...newlyCounted]));

  if (shown === null) return null;

  const rowKey = (b: V2NavBook) => b.id || "floor";
  const selectedId = resolveSelectedId(storedId, shown);
  const floor = shown.filter((b) => b.floor);
  const builtIn = shown.filter((b) => !b.floor && b.builtIn);
  const frameworks = shown.filter((b) => !b.floor && !b.builtIn);

  // Unconditional (D25). Only Frameworks can actually be empty — the floor is
  // always one row and Default always holds sentiment, which D20 made
  // uninstallable — but all three are unconditional so the rule has no
  // exception to remember and no special case to get wrong later.
  const section = (label: string, rows: V2NavBook[]) => (
    <>
      <div className="toc-heading">{label}</div>
      {rows.map((b) => (
        <Row
          key={rowKey(b)}
          book={b}
          selected={!inLibrary && (b.id || "") === selectedId}
          onToggle={onToggle}
          readOnly={readOnly}
          keepSlot={counted.has(rowKey(b))}
        />
      ))}
    </>
  );

  return (
    <nav className="v2-nav" aria-label={t("nav.codebook")} data-testid="bn-v2-nav">
      {section(t("codebook.builtIn"), builtIn)}
      {section(t("codebook.yourTags"), floor)}
      {section(t("codebook.frameworksSection"), frameworks)}
      {/* The rail is installed-only (D17), so the codebooks a researcher has
          NOT taken are reachable from here by no other route — v1's rail listed
          them as greyed rows and each one was its own door to the catalogue.
          This is that door, once, at the end of the list, rather than nine
          times inside it.

          It is the SAME small secondary as the codebook page's Review button
          (`bn-btn bn-btn-secondary bn-btn-sm`), not a sidebar dialect of one.
          This first shipped as `.sidebar-mini-btn` — v1's atom, retuned to fit
          — which is a bespoke control wearing a house class. v2 already has a
          size axis; being in the left panel rather than the lens is not a
          reason to leave it.

          `.bn-btn-sm` is scoped (`.v2-layout`, `.section-heading`) because the
          size axis is a declared gap, filed rather than granted — so the nav
          carries `v2-nav` and is named in that same rule, deliberately not
          promoted to the shipped atom.

          Q14 — hidden in export mode, on the same reasoning as the lens's own:
          the templates route is server-only and installing is a write, so there
          is no catalogue to browse in an exported report. */}
      {!readOnly && (
        <button
          type="button"
          className="bn-btn bn-btn-secondary bn-btn-sm"
          data-testid="bn-v2-nav-browse"
          onClick={openLibrary}
          disabled={inLibrary}
        >
          {t("codebook.browseCodebooksButton")}
        </button>
      )}
    </nav>
  );
}

// ── Data shaping ───────────────────────────────────────────────────────────

/**
 * Build the navigator's rows.
 *
 * Exported for the test, and because the shape decisions live in one place:
 * built-in is derived from an ABSENT AUTHOR, never a hardcoded id list — a
 * hardcoded list files the next built-in under Frameworks silently.
 */
/** The floor book's title: "Project ‘X’ tags", or "Your tags" before the name is known. */
function floorBookTitle(projectName: string): string {
  return projectName
    ? i18n.t("codebook.projectTagsHeading", { project: projectName })
    : i18n.t("codebook.yourTags");
}

export function buildBooks(
  codebook: CodebookResponse,
  templates: TemplateListResponse | null,
  states: Record<string, boolean>,
  projectName: string,
): V2NavBook[] {
  const installed = new Set(
    codebook.groups
      .map((g) => g.framework_id)
      .filter((f): f is string => f != null),
  );
  const pendingByFramework: Record<string, number> = {};
  for (const g of codebook.groups) {
    if (!g.framework_id) continue;
    pendingByFramework[g.framework_id] =
      (pendingByFramework[g.framework_id] ?? 0) +
      g.tags.reduce((n, t) => n + (t.tentative_count ?? 0), 0);
  }

  const floorPending = codebook.groups
    .filter((g) => !g.framework_id)
    .reduce((n, g) => n + g.tags.reduce((m, t) => m + (t.tentative_count ?? 0), 0), 0);

  const rows: V2NavBook[] = [
    {
      id: "",
      title: floorBookTitle(projectName),
      provenance: "",
      provenanceIsPerson: false,
      floor: true,
      enabled: true,
      pending: floorPending,
      builtIn: false,
    },
  ];

  // Installed-only (D17): a framework belongs here when it has groups in this
  // project, which is exactly what "installed" means. Driven off the CODEBOOK,
  // not the template list — `/codebook/templates` is SERVER_ONLY, so in an
  // export it is absent, and a navigator that listed nothing there would leave
  // the reader with a lens they cannot navigate (Q14). Title and author come
  // from `codebook.frameworks` first: it is the same YAML the templates carry,
  // and it is embedded in an export, where the templates are not. Without it an
  // exported navigator showed ids and filed every codebook under Default.
  const byId = new Map((templates?.templates ?? []).map((t) => [t.id, t]));
  for (const fid of installed) {
    const meta = codebook.frameworks?.[fid] ?? byId.get(fid);
    const author = meta?.author ?? "";
    rows.push({
      id: fid,
      title: meta?.title ?? fid,
      provenance:
        author ||
        i18n.t(fid === "sentiment" ? "codebook.onByDefault" : "codebook.availableByDefault"),
      provenanceIsPerson: !!author,
      floor: false,
      enabled: states[fid] !== false,
      pending: pendingByFramework[fid] ?? 0,
      // Built-in is derived from an ABSENT AUTHOR, never a hardcoded id list —
      // a list files the next built-in under Frameworks silently.
      builtIn: !author.trim(),
    });
  }
  return rows;
}
