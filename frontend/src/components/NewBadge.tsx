/**
 * NewBadge — the "New" marker after a section/theme title when the group is
 * predominantly new material (Phase 3, 3c "New" flag).
 *
 * Drawn as a chisel-tip highlighter behind the word (atoms/badge.css). The
 * stroke follows the reader's scroll: it draws left to right as the heading
 * rises into the page, stays whole while the heading is in the reading area
 * (including where a Contents click lands it), and wipes off as the heading
 * goes under the toolbar; scroll back and it redraws. Scrolling never
 * dismisses it. Not drawn at all in an exported report.
 *
 * Click to dismiss: the badge fades on the same discharge curve as its Contents
 * dot (TocSidebar), which goes out at the same moment, and is gone until a
 * genuinely fresh import. Dismissal is persisted by `dismissNew` under the
 * durable heading id AND the server's `newSince` token, so a new import (new
 * token) re-shows a previously-dismissed badge.
 *
 * Owner's choices, 1 Dec 2026: docs/mockups/new-badge-led-decay.html.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { isNewDismissed } from "../utils/newMaterial";
import { dismissNew, registerInk } from "../utils/newMaterialBadge";
import { isExportMode } from "../utils/exportData";

/** Unmount fallback if `animationend` never arrives (the fade is 277 ms). */
const FADE_FALLBACK_MS = 600;

/**
 * A keyboard user who dismisses the badge is left on its heading, not thrown
 * to the top of the page when the badge leaves. The heading takes focus for
 * as long as it holds it (tabindex -1, removed on blur), as a script landing
 * does elsewhere.
 */
function handFocusToHeading(badge: HTMLElement) {
  if (document.activeElement !== badge) return;
  const heading = badge.closest("h1, h2, h3");
  if (!(heading instanceof HTMLElement)) return;
  if (!heading.hasAttribute("tabindex")) {
    heading.setAttribute("tabindex", "-1");
    heading.addEventListener("blur", () => heading.removeAttribute("tabindex"), { once: true });
  }
  heading.focus({ preventScroll: true });
}

interface NewBadgeProps {
  /** Server M3 gate — is this heading predominantly new material? */
  isNew: boolean;
  /** Durable heading id (section-cluster-{id} / theme-group-{id}) — the
   *  dismissal key, stable across label drift. */
  dismissKey: string;
  /** Token of the latest new-material import; scopes dismissal so fresh
   *  material re-shows the badge. */
  newSince: string | null | undefined;
}

export function NewBadge({ isNew, dismissKey, newSince }: NewBadgeProps) {
  const { t } = useTranslation();
  const ref = useRef<HTMLButtonElement | null>(null);
  const [dismissed, setDismissed] = useState(() => isNewDismissed(dismissKey, newSince));
  const [dismissing, setDismissing] = useState(false);

  // A fresh import (new token) re-arms a badge dismissed under the old one.
  const [seenToken, setSeenToken] = useState(newSince);
  if (seenToken !== newSince) {
    setSeenToken(newSince);
    setDismissed(isNewDismissed(dismissKey, newSince));
    setDismissing(false);
  }

  // An exported report is a read-only leave-behind, and "new since the
  // researcher's last import" means nothing to its reader: no badge there.
  const shown = isNew && !!newSince && !dismissed && !isExportMode();
  const inking = shown && !dismissing;

  useEffect(() => {
    const el = ref.current;
    if (!inking || !el) return;
    return registerInk(el);
  }, [inking]);

  const handleDismiss = useCallback(() => {
    if (!newSince) return;
    if (ref.current) handFocusToHeading(ref.current);
    dismissNew(dismissKey, newSince);
    setDismissing(true);
  }, [dismissKey, newSince]);

  const finish = useCallback(() => setDismissed(true), []);

  useEffect(() => {
    if (!dismissing) return;
    const timer = window.setTimeout(finish, FADE_FALLBACK_MS);
    return () => window.clearTimeout(timer);
  }, [dismissing, finish]);

  // Require a token: a badge with no `newSince` can't be dismissed meaningfully.
  if (!shown) return null;

  return (
    <button
      ref={ref}
      type="button"
      className="bn-new-badge"
      title={dismissing ? undefined : t("newBadge.tooltip")}
      aria-label={t("newBadge.ariaLabel")}
      tabIndex={dismissing ? -1 : undefined}
      data-dismissing={dismissing || undefined}
      onClick={dismissing ? undefined : handleDismiss}
      onAnimationEnd={dismissing ? finish : undefined}
      data-testid={`bn-new-${dismissKey}`}
    >
      {t("newBadge.label")}
    </button>
  );
}
