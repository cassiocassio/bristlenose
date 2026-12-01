/**
 * CodebookDisclosure — one codebook in the tag sidebar: a disclosure whose summary is the
 * chevron, the codebook's title and author, and its eye; the group cards go inside.
 *
 * Its own component so the tag sidebar lab (islands/TagSidebarLab.tsx) draws the sidebar's
 * tree with the code the sidebar ships, not a copy of its markup.
 *
 * @module CodebookDisclosure
 */

import type { MouseEvent, ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { EyeToggle } from "./EyeToggle";
import { Icon } from "./Icon";

interface CodebookDisclosureProps {
  title: string;
  author: string;
  /** Every group in the codebook is eye-hidden: the body is left out. */
  hidden: boolean;
  onToggleEye: (e: MouseEvent) => void;
  children: ReactNode;
}

export function CodebookDisclosure({ title, author, hidden, onToggleEye, children }: CodebookDisclosureProps) {
  const { t } = useTranslation();
  return (
    <details className={`codebook-framework${hidden ? " eye-hidden" : ""}`} open>
      <summary>
        <Icon name="disclose" px={14} decorative className="codebook-disclosure" />
        <div className="codebook-info">
          <div className="codebook-title">{title}</div>
          {author && <div className="codebook-author">{author}</div>}
        </div>
        <EyeToggle
          open={!hidden}
          onClick={onToggleEye}
          className="codebook-eye"
          aria-label={hidden ? t("tags.showFramework", { framework: title }) : t("tags.hideFramework", { framework: title })}
        />
      </summary>
      {!hidden && <div className="codebook-body">{children}</div>}
    </details>
  );
}
