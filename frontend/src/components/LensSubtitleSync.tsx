import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";

import { useSignalStore } from "../contexts/SignalStore";
import { filterStateOf, useQuotesStore } from "../contexts/QuotesContext";
import { useLocaleStore } from "../i18n/LocaleStore";
import { postLensSubtitle, postQuotesFilter } from "../shims/bridge";
import { tokensToWire } from "../utils/searchBridge";
import { reportReadApplicationAllowed } from "../utils/reportTransport";
import { getCodebook } from "../utils/api";
import { isEmbedded } from "../utils/embedded";
import { filterQuotes } from "../utils/filter";
import {
  codebookCounts,
  codebookSubtitle,
  quotesSubtitle,
  screensSubtitle,
  signalsSubtitle,
} from "../utils/lensSubtitle";
import { useScreensCount } from "../islands/screens/screensCount";
import type { CodebookResponse } from "../utils/types";

export function tabFromPath(pathname: string): string {
  if (pathname.startsWith("/report/quotes")) return "quotes";
  // The v2 arm retired with its route on 31 Aug 2026, and so did the
  // longest-prefix hazard it guarded: "/report/codebook-v2" had
  // "/report/codebook" as a prefix, so the shorter test swallowed it and the
  // subtitle was posted under the wrong tag — Swift then discarded it
  // (`countSubtitle` guards on `lensSubtitleTab == activeTab.rawValue`) and the
  // window fell back to the SESSION count on a codebook lens. Recorded because
  // the RULE outlives the case: the tag here must be the Swift `Tab` rawValue,
  // and any future sibling route sharing a prefix must be tested first.
  //
  if (pathname.startsWith("/report/codebook")) return "codebook";
  if (pathname.startsWith("/report/signals")) return "signals";
  if (pathname.startsWith("/report/sessions")) return "sessions";
  if (pathname.startsWith("/report/screens")) return "screens";
  return "project";
}

/**
 * Side-effect-only: derives the active lens's subtitle and pushes it to both
 * surfaces — the desktop window subtitle (via the native bridge) and the
 * browser tab (`document.title`). One string, computed where the live counts
 * already are. Sessions/Project carry no SPA subtitle (the desktop renders
 * those from its own DB read); their tab title falls back to the app name.
 *
 * Renders `null` so the store + route subscriptions that drive it re-render
 * this leaf, not the whole `AppShell`.
 */
export function LensSubtitleSync(): null {
  const { pathname } = useLocation();
  const tab = tabFromPath(pathname);
  const store = useQuotesStore();
  // The subtitle and the token labels are i18n strings: re-post on a language change.
  const { locale } = useLocaleStore();
  const signals = useSignalStore();
  const screensCount = useScreensCount();
  const [codebook, setCodebook] = useState<CodebookResponse | null>(null);
  const onCodebook = tab === "codebook";

  // Codebook is fetched, not a reactive store — load on mount, refetch when
  // tags change (codebook edits dispatch `codebook-changed`) and when the lens
  // is opened, as the lens itself does: a tag made on a quote card dispatches
  // nothing, so the count would otherwise stay as it was at page load.
  useEffect(() => {
    let cancelled = false;
    const load = () => {
      if (!reportReadApplicationAllowed()) return;
      getCodebook()
        .then((c) => {
          if (!cancelled && reportReadApplicationAllowed()) setCodebook(c);
        })
        .catch(() => {});
    };
    load();
    window.addEventListener("codebook-changed", load);
    return () => {
      cancelled = true;
      window.removeEventListener("codebook-changed", load);
    };
  }, [onCodebook]);

  useEffect(() => {
    if (!reportReadApplicationAllowed()) return;
    let subtitle = "";
    if (tab === "quotes") {
      const visible = filterQuotes(store.quotes, filterStateOf(store)).length;
      subtitle = quotesSubtitle(visible, store.viewMode === "starred");
    } else if (tab === "signals") {
      subtitle = signalsSubtitle(signals.signals.length);
    } else if (tab === "codebook" && codebook) {
      const { codebooks, tags } = codebookCounts(codebook);
      subtitle = codebookSubtitle(codebooks, tags);
    } else if (tab === "screens") {
      subtitle = screensSubtitle(screensCount.screens, screensCount.screenshots, screensCount.quotes);
    }

    document.title = subtitle || "Bristlenose";
    if (isEmbedded()) {
      postLensSubtitle(tab, subtitle);
      // Mirror the Quotes filter state to the native toolbar (search field +
      // starred toggle) — only on the Quotes lens, where those controls live.
      // Native equality-guards the assigns, so the occasional same-value post
      // (this effect also fires on signals/codebook changes) is a no-op.
      if (tab === "quotes") {
        postQuotesFilter(store.searchQuery, store.viewMode, tokensToWire(store.searchTokens));
      }
    }
  }, [tab, store, signals, codebook, locale, screensCount]);

  return null;
}
