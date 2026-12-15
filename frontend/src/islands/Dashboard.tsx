/**
 * Dashboard — React island for the Project tab dashboard.
 *
 * Renders stat cards, compact sessions table, featured quotes,
 * and section/theme navigation lists. Read-only — no user mutations.
 *
 * Navigation actions (stat card clicks, session row clicks, featured
 * quote clicks, nav link clicks) use React context when available
 * (PlayerContext for seekTo, navigation shims for tab/session nav),
 * falling back to vanilla JS globals for legacy island mode.
 */

import { useContext, useState, useMemo } from "react";
import { useTranslation } from "react-i18next";
import { ErrorNotice } from "../components/RouteError";
import { Badge, Icon, PersonBadge, TimecodeLink } from "../components";
import { PlayerContext } from "../contexts/PlayerContext";
import { apiGet } from "../utils/api";
import { reportHref } from "../utils/reportHref";
import { followInApp, quotesHref, quotesPath } from "../utils/quotesLink";
import { navigateTo } from "../shims/navigation";
import { postOpenInNewWindow } from "../shims/bridge";
import { isEmbedded } from "../utils/embedded";
import {
  lensPlace,
  momentPlace,
  placeProps,
  quotesPlace,
  sessionPlace,
  type ContextPlace,
} from "../utils/contextPlace";
import { handoverClass, useLensRead } from "../hooks/useLensRead";
import { useSpeakersChanged } from "../hooks/useSpeakersChanged";
import { SpeakerPickerTrigger } from "../components/SpeakerPickerTrigger";
import { conjunctionList } from "../utils/listFormat";
import { formatDurationHuman, formatFinderDate, formatFinderFilename, formatTimecode } from "../utils/format";
import { speechEnd, speechStart } from "../utils/quoteTime";
import type {
  CoverageResponse,
  DashboardResponse,
  DashboardSessionResponse,
  FeaturedQuoteResponse,
  NavItem,
  SessionOmittedResponse,
  StatsResponse,
} from "../utils/types";

// ── Vanilla JS interop ─────────────────────────────────────────────────
// These functions are defined in global-nav.js and player.js.

declare global {
  interface Window {
    switchToTab?: (tab: string, pushHash?: boolean) => void;
    scrollToAnchor?: (anchorId: string, opts?: { block?: string; highlight?: boolean }) => void;
    navigateToSession?: (sid: string, anchorId?: string) => void;
    seekTo?: (pid: string, seconds: number) => void;
  }
}

function switchToTab(tab: string, pushHash?: boolean) {
  window.switchToTab?.(tab, pushHash);
}

function scrollToAnchor(anchorId: string, opts?: { block?: string; highlight?: boolean }) {
  window.scrollToAnchor?.(anchorId, opts);
}

function navigateToSession(sid: string, anchorId?: string) {
  const anchor = anchorId ? `#${anchorId}` : "";
  window.location.href = `/report/sessions/${sid}${anchor}`;
}

function seekToGlobal(pid: string, seconds: number) {
  window.seekTo?.(pid, seconds);
}

// ── Stat link helpers ───────────────────────────────────────────────────

const TAB_ROUTES: Record<string, string> = {
  project: "/report/",
  sessions: "/report/sessions/",
  quotes: "/report/quotes/",
  codebook: "/report/codebook/",
  signals: "/report/signals/",
  settings: "/report/settings/",
  about: "/report/about/",
};

function statTargetToHref(target: string): string {
  const [tab, anchor] = target.split(":");
  const route = TAB_ROUTES[tab] ?? "/report/";
  return reportHref(anchor ? `${route}#${anchor}` : route);
}

/** A stat card's place for the Mac's right-click: Quotes at a heading, or a whole lens. A card
 *  naming a heading in another lens has none, since `handleStatLink` reaches it by scrolling. */
function statPlace(target: string): ContextPlace | null {
  const [tab, anchor] = target.split(":");
  if (tab === "quotes" && anchor) return quotesPlace(quotesPath(anchor));
  if (anchor || !TAB_ROUTES[tab]) return null;
  return lensPlace(TAB_ROUTES[tab]);
}

function handleStatLink(target: string) {
  // target format: "tab" or "tab:anchor"
  const [tab, anchor] = target.split(":");
  // Into the Quotes lens at a group or list heading: its own address, which shows Sections &
  // themes for the visit and scrolls there (pages/QuotesArrival.tsx).
  if (tab === "quotes" && anchor) {
    navigateTo(quotesPath(anchor));
    return;
  }
  switchToTab(tab);
  if (anchor) {
    scrollToAnchor(anchor);
  }
}

// ── Sub-components ──────────────────────────────────────────────────────

// ---------- Stat cards ----------

function StatCard({
  value,
  label,
  target,
}: {
  value: string | number;
  label: string;
  target: string;
}) {
  return (
    <a
      className="bn-project-stat"
      href={statTargetToHref(target)}
      data-stat-link={target}
      {...placeProps(statPlace(target))}
      onClick={(e) => {
        if (e.metaKey || e.ctrlKey || e.shiftKey) return;
        e.preventDefault();
        handleStatLink(target);
      }}
    >
      <span className="bn-project-stat-value">{value}</span>
      <span className="bn-project-stat-label">{label}</span>
    </a>
  );
}

function PairStatCard({
  left,
  right,
}: {
  left: { value: string | number; label: string; target: string } | null;
  right: { value: string | number; label: string; target: string } | null;
}) {
  if (!left && !right) return null;
  return (
    <div className="bn-project-stat bn-project-stat--pair">
      {left && (
        <a
          className="bn-project-stat--pair-half"
          href={statTargetToHref(left.target)}
          data-stat-link={left.target}
          {...placeProps(statPlace(left.target))}
          onClick={(e) => {
            if (e.metaKey || e.ctrlKey || e.shiftKey) return;
            e.preventDefault();
            handleStatLink(left.target);
          }}
        >
          <span className="bn-project-stat-value">{left.value}</span>
          <span className="bn-project-stat-label">{left.label}</span>
        </a>
      )}
      {right && (
        <a
          className="bn-project-stat--pair-half"
          href={statTargetToHref(right.target)}
          data-stat-link={right.target}
          {...placeProps(statPlace(right.target))}
          onClick={(e) => {
            if (e.metaKey || e.ctrlKey || e.shiftKey) return;
            e.preventDefault();
            handleStatLink(right.target);
          }}
        >
          <span className="bn-project-stat-value">{right.value}</span>
          <span className="bn-project-stat-label">{right.label}</span>
        </a>
      )}
    </div>
  );
}

function StatsRow({ stats }: { stats: StatsResponse }) {
  const { t, i18n } = useTranslation();
  const hasDuration = stats.total_duration_seconds > 0;
  const hasWords = stats.total_words > 0;

  return (
    <div className="bn-dashboard-full">
      <div className="bn-project-stats">
        <StatCard
          value={stats.session_count}
          label={t("dashboard.session", { count: stats.session_count })}
          target="sessions"
        />

        {(hasDuration || hasWords) && (
          <PairStatCard
            left={
              hasDuration
                ? {
                    value: stats.total_duration_human,
                    label: t("dashboard.ofSessions"),
                    target: "sessions",
                  }
                : null
            }
            right={
              hasWords
                ? {
                    value: stats.total_words.toLocaleString(i18n.language),
                    label: t("dashboard.words"),
                    target: "sessions",
                  }
                : null
            }
          />
        )}

        <PairStatCard
          left={{
            value: stats.quotes_count,
            label: t("dashboard.quote", { count: stats.quotes_count }),
            target: "quotes",
          }}
          right={
            stats.themes_count > 0
              ? {
                  value: stats.themes_count,
                  label: t("dashboard.theme", { count: stats.themes_count }),
                  target: "quotes:themes",
                }
              : null
          }
        />

        {stats.sections_count > 0 && (
          <StatCard
            value={stats.sections_count}
            label={t("dashboard.section", { count: stats.sections_count })}
            target="quotes:sections"
          />
        )}

        {(stats.ai_tags_count > 0 || stats.user_tags_count > 0) && (
          <PairStatCard
            left={
              stats.ai_tags_count > 0
                ? {
                    value: stats.ai_tags_count,
                    label: t("dashboard.aiTag", { count: stats.ai_tags_count }),
                    target: "signals:section-x-sentiment",
                  }
                : null
            }
            right={
              stats.user_tags_count > 0
                ? {
                    value: stats.user_tags_count,
                    label: t("dashboard.userTag", { count: stats.user_tags_count }),
                    target: "codebook",
                  }
                : null
            }
          />
        )}
      </div>
    </div>
  );
}

// ---------- Compact sessions table ----------

// What inside a session row handles its own click, so the row's click-to-open
// stands aside: the #N link, the media link, the speaker pickers and their menu.
// The Sessions lens grid's rule (SessionsTable.tsx ROW_OWN_CLICK).
const ROW_OWN_CLICK =
  'a, button, input, textarea, select, [contenteditable="true"], [role="menu"]';

function CompactSessionRow({
  session,
}: {
  session: DashboardSessionResponse;
}) {
  const { i18n } = useTranslation();
  const {
    session_id,
    session_number,
    session_date,
    duration_seconds,
    speakers,
    source_filename,
    has_media,
  } = session;

  const playerCtx = useContext(PlayerContext);
  const displayFilename = formatFinderFilename(source_filename);
  const fileTitle =
    displayFilename !== source_filename ? source_filename : undefined;

  // Media files open the popout player; non-media files are plain text.
  let sourceEl: React.ReactNode = "\u2014";
  if (source_filename) {
    if (has_media) {
      sourceEl = (
        <a
          href={`#t=0`}
          className="timecode"
          data-participant={session_id}
          data-seconds={0}
          data-end-seconds={0}
          title={fileTitle}
          {...placeProps(sessionPlace("play", session_id, true))}
          onClick={(e) => {
            if (!playerCtx) return;
            if (e.metaKey || e.ctrlKey || e.shiftKey) return;
            e.preventDefault();
            playerCtx.seekTo(session_id, 0);
          }}
        >
          {displayFilename}
        </a>
      );
    } else {
      sourceEl = <span title={fileTitle}>{displayFilename}</span>;
    }
  }

  // A click anywhere on the row opens its transcript, as the hover wash and
  // pointer promise (R65; the Sessions lens grid since 729033bb). Controls in the
  // row keep their own click, and a drag that selected text is a selection, not
  // a click.
  const onRowClick = (e: React.MouseEvent<HTMLTableRowElement>) => {
    const own = (e.target as HTMLElement).closest(ROW_OWN_CLICK);
    if (own && e.currentTarget.contains(own)) return;
    if (window.getSelection()?.toString()) return;
    navigateTo(`/report/sessions/${session_id}`);
  };

  return (
    // The row click is a pointer convenience; the keyboard route is the #N link.
    <tr data-session={session_id} onClick={onRowClick}>
      <td className="bn-session-id">
        <a
          href={reportHref(`/report/sessions/${session_id}`)}
          {...placeProps(sessionPlace("navigate", session_id, has_media))}
        >
          #{session_number}
        </a>
      </td>
      <td className="bn-session-speakers">
        {speakers.map((sp) => (
          <SpeakerPickerTrigger
            key={sp.speaker_code}
            sessionId={session_id}
            code={sp.speaker_code}
            role={sp.role as "participant" | "moderator" | "observer"}
            name={sp.name || undefined}
          />
        ))}
      </td>
      <td className="bn-session-meta">
        <div>{formatFinderDate(session_date, i18n.language)}</div>
      </td>
      <td className="bn-session-duration">
        {formatDurationHuman(duration_seconds)}
      </td>
      <td>{sourceEl}</td>
    </tr>
  );
}

/** Distinct names of the speakers in a role, in session order. Roles arrive as the
 *  database's words (`researcher` for a moderator), so the match is on those. */
function namesInRole(sessions: DashboardSessionResponse[], roles: string[]): string[] {
  const names: string[] = [];
  for (const sess of sessions) {
    for (const sp of sess.speakers) {
      if (roles.includes(sp.role) && sp.name && !names.includes(sp.name)) names.push(sp.name);
    }
  }
  return names;
}

function CompactSessionsTable({ sessions }: { sessions: DashboardSessionResponse[] }) {
  const { t, i18n } = useTranslation();
  // Built here, not read from the payload's `moderator_header` / `observer_header`:
  // the server wrote those in English whatever the language (BR-10).
  const moderators = namesInRole(sessions, ["researcher", "moderator"]);
  const observers = namesInRole(sessions, ["observer"]);
  const moderatorHeader = moderators.length
    ? t("sessions.moderatedBy", { names: conjunctionList(moderators, i18n.language) })
    : "";
  const observerHeader = observers.length
    ? t("sessions.observer", {
        count: observers.length,
        names: conjunctionList(observers, i18n.language),
      })
    : "";
  return (
    <div className="bn-dashboard-pane bn-dashboard-full">
      <section className="bn-session-table">
        {moderatorHeader && (
          <p className="bn-session-moderators">{moderatorHeader}</p>
        )}
        {observerHeader && (
          <p className="bn-session-moderators">{observerHeader}</p>
        )}
        <table>
          <thead>
            <tr>
              <th>{t("dashboard.colId")}</th>
              <th>{t("dashboard.colParticipants")}</th>
              <th>{t("dashboard.colStart")}</th>
              <th className="bn-session-duration">{t("dashboard.colDuration")}</th>
              <th>{t("dashboard.colInterviews")}</th>
            </tr>
          </thead>
          <tbody>
            {sessions.map((sess) => (
              <CompactSessionRow key={sess.session_id} session={sess} />
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}

// ---------- Featured quotes ----------

function FeaturedQuote({ quote }: { quote: FeaturedQuoteResponse }) {
  const playerCtx = useContext(PlayerContext);
  const timecodeStr = formatTimecode(speechStart(quote));
  // The transcript's paragraph ids are `t-<seconds>` (TranscriptPage); the session is the path.
  const anchor = `t-${Math.floor(quote.start_timecode)}`;

  const handleCardClick = (e: React.MouseEvent) => {
    // If the click originated on a link/button, let it handle itself.
    if ((e.target as HTMLElement).closest("a, button")) return;

    // Try video seek first.
    const seekFn = playerCtx?.seekTo ?? (window.seekTo ? seekToGlobal : null);
    if (quote.has_media && seekFn) {
      seekFn(quote.participant_id, speechStart(quote));
      return;
    }

    // Fall back to session navigation.
    const url = `/report/sessions/${quote.session_id}#${anchor}`;
    if (e.metaKey || e.ctrlKey || e.shiftKey) {
      // The Mac app opens a report page in a window of the study, never in a popup.
      const place = momentPlace("navigate", quote.session_id, quote.start_timecode, null);
      if (isEmbedded() && place) postOpenInNewWindow(place, false);
      else window.open(url, "_blank");
      return;
    }
    navigateToSession(quote.session_id, anchor);
  };

  return (
    <div
      className="bn-featured-quote"
      data-quote-id={quote.dom_id}
      data-rank={quote.rank}
      role="button"
      tabIndex={0}
      onClick={handleCardClick}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          handleCardClick(e as unknown as React.MouseEvent);
        }
      }}
    >
      {quote.researcher_context && (
        <span className="context">[{quote.researcher_context}]</span>
      )}

      <span className="quote-text">
        &ldquo;{quote.text}&rdquo;
      </span>

      <div className="bn-featured-footer">
        {quote.has_media ? (
          <TimecodeLink
            seconds={speechStart(quote)}
            paragraphSeconds={quote.start_timecode}
            endSeconds={speechEnd(quote)}
            participantId={quote.participant_id}
            sessionId={quote.session_id}
          />
        ) : (
          <span className="timecode">[{timecodeStr}]</span>
        )}

        <a
          href={reportHref(
            `/report/sessions/${quote.session_id}#${anchor}`,
          )}
          className="speaker-link"
          {...placeProps(momentPlace("navigate", quote.session_id, quote.start_timecode, null))}
        >
          <PersonBadge
            code={quote.participant_id}
            role="participant"
            name={
              quote.speaker_name !== quote.participant_id
                ? quote.speaker_name
                : undefined
            }
          />
        </a>

        {quote.sentiment && (
          <Badge
            text={quote.sentiment}
            variant="ai"
            sentiment={quote.sentiment}
          />
        )}
      </div>
    </div>
  );
}

function FeaturedQuotesRow({
  quotes,
}: {
  quotes: FeaturedQuoteResponse[];
}) {
  // Reshuffle logic: prefer starred, exclude hidden. Render up to 5; CSS shows
  // 3 on laptops and up to 5 at 16"+ (see .bn-featured-row in global-nav.css).
  const visible = useMemo(() => {
    const candidates = quotes.filter((q) => !q.is_hidden);
    // Starred first, then by original rank.
    candidates.sort((a, b) => {
      if (a.is_starred !== b.is_starred) return a.is_starred ? -1 : 1;
      return a.rank - b.rank;
    });
    return candidates.slice(0, 5);
  }, [quotes]);

  if (visible.length === 0) return null;

  return (
    <div
      className="bn-featured-row bn-dashboard-full"
      data-visible-count={String(visible.length)}
    >
      {visible.map((q) => (
        <FeaturedQuote key={q.dom_id} quote={q} />
      ))}
    </div>
  );
}

// ---------- Section/theme nav lists ----------

function NavList({
  heading,
  items,
  tabTarget,
}: {
  heading: string;
  items: NavItem[];
  tabTarget: string;
}) {
  if (items.length === 0) return null;

  return (
    <div className="bn-dashboard-pane">
      <nav className="bn-dashboard-nav">
        <h3>{heading}</h3>
        <ul>
          {items.map((item) => (
            <li key={item.anchor}>
              <a
                href={tabTarget === "quotes" ? quotesHref(item.anchor) : `#${item.anchor}`}
                {...placeProps(tabTarget === "quotes" ? quotesPlace(quotesPath(item.anchor)) : null)}
                onClick={(e) => {
                  if (tabTarget === "quotes") {
                    followInApp(e, quotesPath(item.anchor));
                    return;
                  }
                  if (e.metaKey || e.ctrlKey || e.shiftKey) return;
                  e.preventDefault();
                  switchToTab(tabTarget);
                  scrollToAnchor(item.anchor);
                }}
              >
                {item.label}
              </a>
            </li>
          ))}
        </ul>
      </nav>
    </div>
  );
}

// ---------- Coverage box ----------

function OmittedSession({
  session,
}: {
  session: SessionOmittedResponse;
}) {
  const { t } = useTranslation();
  return (
    <div>
      <p className="bn-coverage-session-title">{t("dashboard.coverageSession", { number: session.session_number })}</p>
      {session.full_segments.map((seg, i) => (
        <div className="bn-coverage-segment" key={i}>
          <TimecodeLink
            seconds={seg.start_time}
            participantId={seg.speaker_code}
            sessionId={session.session_id}
          />
          <PersonBadge
            code={seg.speaker_code}
            role="participant"
          />
          <span>{seg.text}</span>
        </div>
      ))}
      {session.fragments_html && (
        <p
          className="bn-coverage-fragments"
          dangerouslySetInnerHTML={{ __html: session.fragments_html }}
        />
      )}
    </div>
  );
}

function CoverageBox({
  coverage,
}: {
  coverage: CoverageResponse;
}) {
  const { t } = useTranslation();
  const { pct_in_report, pct_moderator, pct_omitted, omitted_by_session } = coverage;

  return (
    <div className="bn-coverage-box bn-dashboard-full">
      <h3>{t("dashboard.transcriptCoverage")}</h3>

      {/* Stacked bar */}
      <div className="bn-coverage-bar">
        <div
          className="bn-coverage-bar-segment bn-coverage-bar-segment--report"
          style={{ width: `${pct_in_report}%` }}
        />
        {pct_moderator > 0 && (
          <div
            className="bn-coverage-bar-segment bn-coverage-bar-segment--moderator"
            style={{ width: `${pct_moderator}%` }}
          />
        )}
        {pct_omitted > 0 && (
          <div
            className="bn-coverage-bar-segment bn-coverage-bar-segment--omitted"
            style={{ width: `${pct_omitted}%` }}
          />
        )}
      </div>

      {/* Legend */}
      <div className="bn-coverage-legend">
        <span className="bn-coverage-legend-item">
          <span className="bn-coverage-legend-dot bn-coverage-legend-dot--report" />
          <span className="bn-coverage-legend-value">{pct_in_report}%</span> {t("dashboard.inReport")}
        </span>
        {pct_moderator > 0 && (
          <span className="bn-coverage-legend-item">
            <span className="bn-coverage-legend-dot bn-coverage-legend-dot--moderator" />
            <span className="bn-coverage-legend-value">{pct_moderator}%</span> {t("dashboard.moderator")}
          </span>
        )}
        {pct_omitted > 0 && (
          <span className="bn-coverage-legend-item">
            <span className="bn-coverage-legend-dot bn-coverage-legend-dot--omitted" />
            <span className="bn-coverage-legend-value">{pct_omitted}%</span> {t("dashboard.omitted")}
          </span>
        )}
      </div>

      {/* Omitted segments disclosure */}
      {pct_omitted === 0 ? (
        <p className="bn-coverage-empty">
          {t("dashboard.nothingOmitted")}
        </p>
      ) : omitted_by_session.length > 0 ? (
        <details>
          <summary><Icon name="disclose" decorative />{t("dashboard.showOmitted")}</summary>
          <div>
            {omitted_by_session.map((sess) => (
              <OmittedSession key={sess.session_id} session={sess} />
            ))}
          </div>
        </details>
      ) : null}
    </div>
  );
}

// ── Main component ──────────────────────────────────────────────────────

interface DashboardProps {
  projectId: string;
  /** Bumped by LastRunStore on pipeline completion → triggers refetch. */
  refreshKey?: number;
}

export function Dashboard({ projectId, refreshKey = 0 }: DashboardProps) {
  const { t } = useTranslation();
  const [data, setData] = useState<DashboardResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Read on open, again after a run (once more if that fails) and after a speaker write.
  const { reload: reloadDashboard, handingOver } = useLensRead<DashboardResponse>({
    read: () => apiGet<DashboardResponse>("/dashboard"),
    apply: (json) => {
      // A failed read is not left over a good one that follows.
      setError(null);
      setData(json);
    },
    // The wire string is for the console (the hook logs it); the lens says it in its own words (R86).
    onError: (err) => setError(err instanceof Error && err.message ? err.message : "read failed"),
    refreshKey,
    key: projectId,
    label: "Dashboard read failed:",
  });
  // Re-read after a speaker is named, picked or cleared — here or by undo.
  useSpeakersChanged(reloadDashboard);

  // The notice is for a lens with nothing to show: a failed re-read keeps what is drawn (R86).
  if (error && !data) {
    return (
      <div className="bn-dashboard">
        <ErrorNotice scope="lens" />
      </div>
    );
  }

  if (!data) {
    return (
      <div className="bn-dashboard">
        <p style={{ opacity: 0.5, padding: "1rem" }}>{t("dashboard.loading")}</p>
      </div>
    );
  }

  // Pre-pipeline / no-sessions cases are server-failure-page territory,
  // not SPA territory — see docs/private/handoffs/generic-failure-surface.md.
  // Render the dashboard with whatever data is present; the intercept
  // catches incomplete runs upstream.

  return (
    <div className={handoverClass(handingOver, "bn-dashboard")}>
      <StatsRow stats={data.stats} />

      <CompactSessionsTable sessions={data.sessions} />

      <FeaturedQuotesRow quotes={data.featured_quotes} />

      <NavList heading={t("quotes.sections")} items={data.sections} tabTarget="quotes" />
      <NavList heading={t("quotes.themes")} items={data.themes} tabTarget="quotes" />

      {data.coverage && <CoverageBox coverage={data.coverage} />}
    </div>
  );
}
