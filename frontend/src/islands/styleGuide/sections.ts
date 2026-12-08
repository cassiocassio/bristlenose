/**
 * The style guide's sections, in reading order: foundations, atoms, the quote
 * card, organisms. Organisms that read or write the open project's state (the
 * Toolbar island, TOC, tag sidebar, sessions table, minimap) are drawn from
 * their prop-driven parts, or by the tag specimen, never live: a style guide
 * must not change the project it is opened in.
 * (Owner's order, 25 Nov 2026: foundations → atoms → quote card → organisms.
 * Tags are drawn by /report/tag-specimen, which the page links to.)
 *
 * Add a section by writing a `*.stories.tsx` module in CSF (see `csf.ts`) and
 * listing it here. Storybook, if it is ever added, would index the same files.
 */

import type { SpecimenModule } from "./csf";
import * as Type from "./foundations/Type.stories";
import * as Colour from "./foundations/Colour.stories";
import * as SpaceRadius from "./foundations/SpaceRadius.stories";
import * as PersonBadge from "./atoms/PersonBadge.stories";
import * as Buttons from "./atoms/Buttons.stories";
import * as Icons from "./atoms/Icons.stories";
import * as Feedback from "./atoms/Feedback.stories";
import * as DataViz from "./atoms/DataViz.stories";
import * as Controls from "./atoms/Controls.stories";
import * as Motion from "./atoms/Motion.stories";
import * as QuoteCardStates from "./quoteCard/QuoteCard.stories";
import * as Toolbar from "./organisms/Toolbar.stories";
import * as SignalCard from "./organisms/SignalCard.stories";
import * as AutoCodeReview from "./organisms/AutoCodeReview.stories";
import * as Shells from "./organisms/Shells.stories";
import * as SessionTimeline from "./organisms/SessionTimeline.stories";

export const SECTIONS: readonly SpecimenModule[] = [
  Type,
  Colour,
  SpaceRadius,
  PersonBadge,
  Buttons,
  Icons,
  Feedback,
  DataViz,
  Controls,
  Motion,
  QuoteCardStates,
  Toolbar,
  SessionTimeline,
  SignalCard,
  AutoCodeReview,
  Shells,
];

/** Other specimen pages in the same family, drawn from real components too. */
export const SIBLING_PAGES = [
  { href: "/report/tag-specimen", label: "Tag specimen", note: "every tag kind and state, in every context that draws one: quote card, tag sidebar (with its eye toggle and micro bars), Codebook column, review rows" },
  { href: "/report/picker-specimen", label: "Picker specimen", note: "the person picker on fixture names" },
  { href: "/report/specimen", label: "Grid specimen", note: "the layout frame, measured" },
] as const;
