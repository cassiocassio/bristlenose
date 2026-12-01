/**
 * TagSidebarLab — a playground for the tag sidebar's design, drawn by the code the sidebar
 * ships, where an idea can be tried and thrown away before it goes into the product.
 *
 * The rule (as the keyline lab's): nothing here draws a tag row, a group or a codebook.
 * Each column is the sidebar's own tree, `CodebookDisclosure` around `TagGroupCard`, laid
 * out by `buildVisibleFrameworks`, inside the sidebar's own panel and fed fixture counts
 * (`tagSidebarLab/fixture.ts`). So its pixels and tokens are the app's, and what a variant
 * changes is reusable as it stands:
 *
 * - a variant's CSS is in `tagSidebarLab/variants.css`, scoped to its column, and the page
 *   prints it re-scoped to `.tag-sidebar`, ready for organisms/sidebar-tags.css;
 * - a variant's behaviour goes through a prop the shipped component takes (`maxCount`,
 *   `hideTotal`), defaulting to what ships, so taking it into the product is passing the
 *   prop from TagSidebar and CodebookV2Page.
 *
 * The first question it was built for (30 Nov 2026): bars scaled per group make one quote a
 * different width in every group. What happens with one scale, and with the TOTAL row gone
 * and its keyline left to separate the groups?
 *
 * The only things here that are not the app's: the page around the columns, the inline
 * style that undoes the panel's reveal-on-open (as the tag specimen does), and the
 * codebook eyes, which this page holds itself rather than writing the project's state.
 * A group's own eye is still the open project's (SidebarStore), and the lab never changes it.
 *
 * URL: ?scope=group|codebook|sidebar&sep=flush|gaps&track=<rem>&hide=<codebook ids>
 *      &appearance=light|dark
 * Route registered at /report/tag-sidebar-lab only in a Vite dev build (`bristlenose serve
 * --dev`), so it never ships and costs a production build nothing; lazy-loaded, and aliased
 * out of the HTML export as well (vite.export.config.ts). English-only by design (a dev tool).
 */

import { useCallback, useLayoutEffect, useMemo, useRef } from "react";
import type { CSSProperties, MouseEvent } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";

import { CodebookGroupColumn } from "../components/CodebookAuthoring";
import { CodebookDisclosure } from "../components/CodebookDisclosure";
import { TagGroupCard } from "../components/TagGroupCard";
import { buildVisibleFrameworks } from "../components/TagSidebar";
import { useSidebarSelector } from "../contexts/SidebarStore";
import { isAppearance } from "../utils/appearance";
import { getGroupBg } from "../utils/colours";
import { countColumnStyle } from "../utils/countColumn";
import type { CodebookGroupResponse } from "../utils/types";
import { useDocumentTheme } from "../utils/useDocumentTheme";
import { LAB_CODEBOOK } from "./tagSidebarLab/fixture";
import { SCOPES, groupLargest, isScope, perQuote, scaleMaxes, type Scope } from "./tagSidebarLab/scale";
import variantsCss from "./tagSidebarLab/variants.css?raw";
import "./tagSidebarLab/variants.css";
import "./tagSidebarLab/lab.css";

const noop = () => {};

/** `.tag-bar-track { width: 2rem }`, organisms/codebook-panel.css. */
const SHIPPED_TRACK_REM = 2;

type Separation = "flush" | "gaps";

interface Framework {
  id: string;
  title: string;
  author: string;
  groups: CodebookGroupResponse[];
}

interface Variant {
  key: string;
  title: string;
  note: string;
  scope: Scope;
  hideTotal: boolean;
  separation: Separation | null;
  /** The lab's track width, in rem; null keeps the shipped rule. */
  track: number | null;
}

// ── Counts, as TagSidebar keys them ───────────────────────────────────

const TAG_COUNTS: Record<string, number> = {};
const TENTATIVE_COUNTS: Record<string, number> = {};
for (const g of LAB_CODEBOOK.groups) {
  for (const tag of g.tags) {
    TAG_COUNTS[tag.name.toLowerCase()] = tag.count;
    TENTATIVE_COUNTS[tag.name.toLowerCase()] = tag.tentative_count ?? 0;
  }
}

/** The sidebar's one count column, worked out as TagSidebar does: the number each row shows. */
function countColumn(frameworks: Framework[]): CSSProperties {
  const shown: number[] = [];
  for (const fw of frameworks) {
    for (const g of fw.groups) {
      for (const tag of g.tags) {
        const key = tag.name.toLowerCase();
        shown.push((TAG_COUNTS[key] ?? 0) || (TENTATIVE_COUNTS[key] ?? 0));
      }
    }
  }
  return countColumnStyle(shown);
}

// ── One reading per column ────────────────────────────────────────────

/** Under a column: what one quote is worth, from the track the browser drew. */
function Readout({ root, maxes, version }: { root: React.RefObject<HTMLElement | null>; maxes: number[]; version: unknown }) {
  // Written straight into the DOM after layout: the reading is of the page as drawn.
  const out = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    if (!out.current) return;
    const track = root.current?.querySelector<HTMLElement>(".tag-bar-track");
    const px = track ? track.getBoundingClientRect().width : 0;
    out.current.textContent = px > 0 ? `Track ${Math.round(px * 100) / 100} px. ${perQuote(px, maxes)}.` : "No track drawn.";
  }, [root, maxes, version]);
  return (
    <p className="bn-tsl-note" data-testid="bn-tsl-readout">
      <span ref={out} />
    </p>
  );
}

// ── A sidebar column ──────────────────────────────────────────────────

function trackStyle(track: number | null): CSSProperties | undefined {
  return track === null ? undefined : ({ "--bn-tsl-track": `${track}rem` } as CSSProperties);
}

function SidebarColumn({ variant, frameworks, hidden, onToggleCodebook }: {
  variant: Variant;
  frameworks: Framework[];
  hidden: Set<string>;
  onToggleCodebook: (id: string, e: MouseEvent) => void;
}) {
  const root = useRef<HTMLElement>(null);
  const tagsWidth = useSidebarSelector((s) => s.tagsWidth);
  const maxes = useMemo(() => scaleMaxes(frameworks, variant.scope), [frameworks, variant.scope]);
  const shown = useMemo(
    () => frameworks.filter((fw) => !hidden.has(fw.id)).flatMap((fw) => fw.groups.map((g) => maxes.get(g.id) ?? groupLargest(g))),
    [frameworks, hidden, maxes],
  );

  return (
    <figure
      className="bn-tsl-col"
      ref={root}
      data-separation={variant.separation ?? undefined}
      data-track={variant.track === null ? undefined : ""}
      style={trackStyle(variant.track)}
      data-testid={`bn-tsl-col-${variant.key}`}
    >
      <figcaption>
        <div className="bn-tsl-col-title">{variant.title}</div>
        <div className="bn-tsl-note">{variant.note}</div>
      </figcaption>
      <aside
        className="tag-sidebar"
        // Undo the panel's reveal-on-open and its toolbar bleed, which need the layout that
        // opens it (as the tag specimen does).
        style={{ visibility: "visible", opacity: 1, position: "static", height: "auto", marginTop: 0, paddingTop: "var(--bn-space-md)", width: tagsWidth }}
      >
        <div style={countColumn(frameworks)}>
          <div className="tag-sidebar-body">
            {frameworks.map((fw) => (
              <CodebookDisclosure
                key={fw.id}
                title={fw.title}
                author={fw.author}
                hidden={hidden.has(fw.id)}
                onToggleEye={(e) => onToggleCodebook(fw.id, e)}
              >
                {fw.groups.map((group) => (
                  <TagGroupCard
                    key={group.id}
                    name={group.name}
                    subtitle={group.subtitle}
                    colourSet={group.colour_set}
                    tags={group.tags}
                    groupBg={getGroupBg(group.colour_set)}
                    tagCounts={TAG_COUNTS}
                    tentativeCounts={TENTATIVE_COUNTS}
                    uncheckedSet={new Set()}
                    clearAll={false}
                    onToggleTag={noop}
                    hideGroupHeader={fw.groups.length === 1}
                    maxCount={maxes.get(group.id)}
                    hideTotal={variant.hideTotal}
                  />
                ))}
              </CodebookDisclosure>
            ))}
          </div>
        </div>
      </aside>
      <Readout root={root} maxes={shown} version={[variant, hidden, tagsWidth]} />
    </figure>
  );
}

// ── The Codebook page, under the same scale ───────────────────────────

function CodebookStrip({ title, groups, scope, track, testId }: {
  title: string;
  groups: CodebookGroupResponse[];
  scope: Scope;
  track: number | null;
  testId: string;
}) {
  const root = useRef<HTMLElement>(null);
  const maxes = useMemo(() => scaleMaxes([{ id: "strip", groups }], scope), [groups, scope]);
  const shown = useMemo(() => groups.map((g) => maxes.get(g.id) ?? groupLargest(g)), [groups, maxes]);
  return (
    <figure className="bn-tsl-col" ref={root} data-track={track === null ? undefined : ""} style={trackStyle(track)} data-testid={testId}>
      <figcaption className="bn-tsl-col-title">{title}</figcaption>
      <div className="v2-groups" style={countColumnStyle(groups.flatMap((g) => g.tags.map((tg) => tg.count)))}>
        {groups.map((g) => (
          <CodebookGroupColumn
            key={g.id}
            group={g}
            allTagNames={LAB_CODEBOOK.all_tag_names}
            maxCount={maxes.get(g.id)}
            onUpdateGroup={noop}
            onDeleteGroup={noop}
            onCreateTag={noop}
            onDeleteTag={noop}
            onRenameTag={noop}
            onDragStart={noop}
            onDragEnd={noop}
            onDropTag={noop}
            onMergeDrop={noop}
          />
        ))}
      </div>
      <Readout root={root} maxes={shown} version={[scope, track]} />
    </figure>
  );
}

// ── CSS to take into the product ──────────────────────────────────────

/** variants.css as it would sit in organisms/sidebar-tags.css: header comment dropped, the
 *  lab's column scope replaced by the sidebar's, the track handle's value written in. */
export function dropInCss(css: string, track: number | null): string {
  const body = css.replace(/^\s*\/\*[\s\S]*?\*\/\s*/, "");
  return body
    .replace(/\.bn-tsl-col\[[^\]]*\]\s+/g, ".tag-sidebar ")
    .replace(/var\(--bn-tsl-track[^)]*\)/, `${track ?? SHIPPED_TRACK_REM}rem`)
    .trim();
}

// ── Page ──────────────────────────────────────────────────────────────

function num(v: string | null, lo: number, hi: number): number | null {
  const n = v === null ? NaN : Number(v);
  return Number.isFinite(n) && n >= lo && n <= hi ? n : null;
}

export function TagSidebarLab() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const scopeParam = params.get("scope");
  const scope: Scope = isScope(scopeParam) ? scopeParam : "codebook";
  const separation: Separation = params.get("sep") === "gaps" ? "gaps" : "flush";
  const track = num(params.get("track"), 1, 8);
  const appearance = params.get("appearance");
  // The project this was taken from had Sentiment's eye closed; the lab starts the same way.
  const hideParam = params.get("hide");
  const hidden = useMemo(() => new Set((hideParam ?? "sentiment").split(",").filter(Boolean)), [hideParam]);
  useDocumentTheme(isAppearance(appearance) ? appearance : null, null);

  const set = useCallback(
    (name: string, value: string | null) => {
      const next = new URLSearchParams(params);
      if (value === null) next.delete(name);
      else next.set(name, value);
      setParams(next, { replace: true });
    },
    [params, setParams],
  );

  const onToggleCodebook = useCallback(
    (id: string, e: MouseEvent) => {
      e.preventDefault();
      e.stopPropagation();
      const next = new Set(hidden);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      set("hide", [...next].join(","));
    },
    [hidden, set],
  );

  const frameworks: Framework[] = useMemo(
    () => buildVisibleFrameworks(LAB_CODEBOOK, t, t("tags.userTags"), new Set()),
    [t],
  );
  const uxrGroups = useMemo(() => frameworks.find((fw) => fw.id === "uxr")?.groups ?? [], [frameworks]);

  const scopeName = SCOPES.find(([s]) => s === scope)?.[1] ?? scope;
  const variants: Variant[] = [
    {
      key: "as-is",
      title: "As is",
      note: "The shipped sidebar: each group scaled to its own largest count, TOTAL rows, panels with gaps.",
      scope: "group",
      hideTotal: false,
      separation: null,
      track: null,
    },
    {
      key: "scaled",
      title: "One scale, with totals",
      note: `${scopeName}. Everything else as shipped.`,
      scope,
      hideTotal: false,
      separation: null,
      track,
    },
    {
      key: "scaled-no-total",
      title: "One scale, no totals",
      note:
        separation === "flush"
          ? `${scopeName}. No TOTAL row; a codebook's groups are one column of bands, its keyline between them.`
          : `${scopeName}. No TOTAL row; each panel keeps its gap, its keyline closing its rows.`,
      scope,
      hideTotal: true,
      separation,
      track,
    },
  ];

  return (
    <div className="bn-tsl" data-testid="bn-tag-sidebar-lab">
      <h1>Tag sidebar lab</h1>
      <p className="bn-tsl-note">
        Each column is the shipped tag sidebar on one study's counts (tag names and numbers only). The handles
        change what a variant passes to the shipped components and the CSS it adds, never the shipped theme, so
        "As is" stays the reference. A bar is a tag's accepted quotes plus its pending proposals, the pale part.
        Bar widths are whole percentages of the track (MicroBar), so a quote's width can be off by a fraction
        of a pixel. A codebook's eye here is the lab's own; a group's eye is the open project's, and the lab
        never changes it.
      </p>

      <div className="bn-tsl-handles" role="group" aria-label="Lab handles" data-testid="bn-tsl-handles">
        <label className="bn-tsl-handle">
          Scale
          <select value={scope} onChange={(e) => set("scope", e.target.value === "codebook" ? null : e.target.value)} data-testid="bn-tsl-scope">
            {SCOPES.map(([s, label]) => (
              <option key={s} value={s}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="bn-tsl-handle">
          Without totals
          <select value={separation} onChange={(e) => set("sep", e.target.value === "flush" ? null : e.target.value)} data-testid="bn-tsl-separation">
            <option value="flush">Bands, keyline between</option>
            <option value="gaps">Panels with gaps, keyline under the rows</option>
          </select>
        </label>
        <label className="bn-tsl-handle">
          Bar track
          <input
            type="range"
            min={1}
            max={8}
            step={0.25}
            value={track ?? SHIPPED_TRACK_REM}
            onChange={(e) => set("track", Number(e.target.value) === SHIPPED_TRACK_REM ? null : e.target.value)}
            data-testid="bn-tsl-track"
          />
          <output>{`${track ?? SHIPPED_TRACK_REM} rem${track === null ? " (shipped)" : ""}`}</output>
        </label>
        <label className="bn-tsl-handle">
          Appearance
          <select value={appearance ?? ""} onChange={(e) => set("appearance", e.target.value || null)} data-testid="bn-tsl-appearance">
            <option value="">as the app set it</option>
            <option value="light">light</option>
            <option value="dark">dark</option>
          </select>
        </label>
        <button type="button" className="bn-btn bn-btn-secondary" onClick={() => setParams(new URLSearchParams(), { replace: true })} data-testid="bn-tsl-reset">
          Reset
        </button>
      </div>

      <div className="bn-tsl-columns">
        {variants.map((v) => (
          <SidebarColumn key={v.key} variant={v} frameworks={frameworks} hidden={hidden} onToggleCodebook={onToggleCodebook} />
        ))}
      </div>

      <section className="bn-tsl-section">
        <h2>The Codebook page, same counts</h2>
        <p className="bn-tsl-note">
          CodebookGroupColumn, as the Codebook page draws the UXR codebook's groups. Its bars share the sidebar's
          rule today, so they follow the scale handle too (Sentiment is a codebook of its own there).
        </p>
        <CodebookStrip title="As is" groups={uxrGroups} scope="group" track={null} testId="bn-tsl-codebook-as-is" />
        <CodebookStrip
          title={scope === "group" ? "Each group to its own largest (shipped)" : "One scale for the codebook (the page shows one codebook, so both one-scale settings draw this)"}
          groups={uxrGroups}
          scope={scope === "group" ? "group" : "codebook"}
          track={track}
          testId="bn-tsl-codebook-scaled"
        />
      </section>

      <section className="bn-tsl-section">
        <h2>To take into the product</h2>
        <p className="bn-tsl-note">
          Scale: pass <code>maxCount</code> to TagGroupCard (TagSidebar) and CodebookGroupColumn (CodebookV2Page),
          worked out as <code>tagSidebarLab/scale.ts</code> does. No totals: pass <code>hideTotal</code>. Then the
          CSS below into organisms/sidebar-tags.css (the track rule into organisms/codebook-panel.css), keeping
          only the separation you chose.
        </p>
        <pre className="bn-tsl-css" data-testid="bn-tsl-css">
          {dropInCss(variantsCss, track)}
        </pre>
      </section>
    </div>
  );
}
