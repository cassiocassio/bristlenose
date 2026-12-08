/**
 * Atoms / Motion — the one-shot motion atoms a destination can wear. First,
 * the gulp (atoms/gulp.css, utils/gulp.ts markGulp): a destination
 * acknowledges what was just put in it. Drawn on the report's own tab
 * (`.bn-tab`, the markup NavBar draws), played by the real `markGulp`, with
 * its tokens read from the loaded theme.
 */

import { useRef } from "react";
import { useTranslation } from "react-i18next";

import { ToolbarButton } from "../../../components/ToolbarButton";
import type { SpecimenMeta, SpecimenStory } from "../csf";
import { tokensWithPrefix } from "../themeTokens";

export default {
  title: "Atoms/Motion",
  description:
    "Gulp: one small grow-and-settle on the place a thing went (the Notebook tab when a quote is added). Mark any element with markGulp(el) on success; tokens --bn-gulp-*. The Mac's native views play the same numbers through .gulp() (Gulp.swift).",
  caveat:
    "Under the system's Reduce Motion the gulp does not move: the ink lifts toward the accent and back. Turn Reduce Motion on to see that form here. The Mac rail's native row is not drawn on this page.",
} satisfies SpecimenMeta;

export const __namedExportsOrder = ["Gulp", "GulpTokens"] as const;

function GulpSpecimen() {
  const { t } = useTranslation();
  const tab = useRef<HTMLSpanElement>(null);
  return (
    <div className="bn-sg-specimens">
      <span ref={tab} className="bn-tab" data-testid="bn-sg-gulp-tab">
        {t("nav.notebook")}
      </span>
      <ToolbarButton
        label="Gulp"
        onClick={() => {
          const el = tab.current;
          // Loaded on the click, not imported: a static import made gulp.ts a
          // chunk of its own, shared with the notebook's, and first paint paid
          // for its name (scripts/check-bundle-budget.py, 8 Dec 2026).
          if (el) void import("../../../utils/gulp").then(({ markGulp }) => markGulp(el));
        }}
      />
    </div>
  );
}

export const Gulp: SpecimenStory = {
  name: "Gulp, on a tab (plays markGulp)",
  render: () => <GulpSpecimen />,
};

export const GulpTokens: SpecimenStory = {
  name: "Gulp tokens",
  render: () => (
    <div>
      {tokensWithPrefix("--bn-gulp-").map((token) => (
        <div key={token} className="bn-sg-row" data-testid={`bn-sg-gulp-${token}`}>
          <code className="bn-sg-token">{token}</code>
          <code className="bn-sg-token">
            {getComputedStyle(document.documentElement).getPropertyValue(token).trim()}
          </code>
        </div>
      ))}
    </div>
  ),
};
