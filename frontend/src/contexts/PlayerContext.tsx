/**
 * PlayerContext — popout video/audio player integration.
 *
 * Replaces `player.js` in serve mode.  Manages the popout player window
 * lifecycle, `postMessage` IPC for playback state, and glow highlighting
 * on timecodes.
 *
 * Architecture: glow state is managed via direct DOM class manipulation
 * (refs, not React state) because timeupdate messages arrive ~4x/sec.
 * Storing currentTime in state would re-render hundreds of quote cards
 * per second.  Instead, the provider's effect adds/removes CSS classes
 * (`bn-timecode-glow`, `bn-timecode-playing`) directly on DOM elements.
 *
 * @module PlayerContext
 */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import { useLocation } from "react-router-dom";
import { announce } from "../utils/announce";
import { apiGet, apiGetText } from "../utils/api";
import i18n from "../i18n";
import { postPlayerState } from "../shims/bridge";
import { useLastRun } from "./LastRunStore";
import {
  getSubtitlePrefs,
  setSubtitlePref,
  subscribeSubtitlePrefs,
} from "../utils/subtitlePrefs";

// ── Types ────────────────────────────────────────────────────────────────

interface VideoMap {
  [key: string]: string; // participant/session ID → media URI
}

interface GlowEntry {
  el: Element;
  start: number;
  end: number;
}

interface PlayerContextValue {
  seekTo: (pid: string, seconds: number) => void;
  sendCommand: (command: string, data?: Record<string, unknown>) => void;
}

// ── Context ──────────────────────────────────────────────────────────────

export const PlayerContext = createContext<PlayerContextValue | null>(null);

// ── Hook ─────────────────────────────────────────────────────────────────

export function usePlayer(): PlayerContextValue {
  const ctx = useContext(PlayerContext);
  if (!ctx) throw new Error("usePlayer must be used within PlayerProvider");
  return ctx;
}

// ── Module-level player state (for bridge — read synchronously) ──────

let _hasPlayer = false;
let _playerPlaying = false;

/** Whether a popout player window is currently open. */
export function getPlayerOpen(): boolean {
  return _hasPlayer;
}

/** Whether the popout player is currently playing (not paused). */
export function getPlayerPlaying(): boolean {
  return _playerPlaying;
}

// The video map as last loaded, for code outside the provider: the Mac's
// right-click offers Play only for a recording the player can find.
let _videoMap: VideoMap = {};
let _videoMapLoaded: () => void = () => {};
let _videoMapReady: Promise<void>;
// A card drawn before the map is read, or after a run lands, follows it.
const _mapListeners = new Set<() => void>();
let _mapRead = false;
function awaitVideoMap(): void {
  _mapRead = false;
  _videoMapReady = new Promise<void>((resolve) => {
    _videoMapLoaded = () => {
      resolve();
      _mapRead = true;
      _mapListeners.forEach((l) => l());
    };
  });
}
awaitVideoMap();

/** Whether `seekTo(key, …)` would find a recording. */
export function hasRecording(key: string): boolean {
  return !!_videoMap[key];
}

/** `hasRecording` that follows the map, and says yes until the map has been read. */
export function useHasRecording(key: string): boolean {
  return useSyncExternalStore(
    (l) => (_mapListeners.add(l), () => _mapListeners.delete(l)),
    () => !_mapRead || !!_videoMap[key],
  );
}

/** Settles once the video map has been read (or failed to be), so a caller can seek at load. */
export function whenVideoMapLoaded(): Promise<void> {
  return _videoMapReady;
}

/** Test helper. */
export function resetVideoMapForTests(map?: VideoMap): void {
  _videoMap = map ?? {};
  awaitVideoMap();
  if (map) _videoMapLoaded();
}

// ── Player time (for the transcript's timeline mark) ─────────────────
// The popout's last reported moment, per session. Module state with its own
// subscribers, so only the timeline that draws it re-renders ~4x/sec — never
// the transcript or the quote cards (the reason the glow uses refs, above).

let _time: { pid: string; seconds: number } | null = null;
const _timeListeners = new Set<() => void>();

function setPlayerTime(next: { pid: string; seconds: number } | null): void {
  if (next === _time || (next && _time && next.pid === _time.pid && next.seconds === _time.seconds)) return;
  _time = next;
  _timeListeners.forEach((l) => l());
}

function subscribePlayerTime(listener: () => void): () => void {
  _timeListeners.add(listener);
  return () => _timeListeners.delete(listener);
}

/** The popout player's current time in this session, or null when no player is open on it. */
export function usePlayerTime(sessionId: string): number | null {
  return useSyncExternalStore(
    subscribePlayerTime,
    () => (_time && _time.pid === sessionId ? _time.seconds : null),
    () => null,
  );
}

// ── Provider ─────────────────────────────────────────────────────────────

export function PlayerProvider({ children }: { children: ReactNode }) {
  // Server-injected globals (read once on mount)
  const videoMapRef = useRef<VideoMap>({});
  const playerUrlRef = useRef("assets/bristlenose-player.html");

  // Popout window handle
  const playerWinRef = useRef<Window | null>(null);

  // Subtitles: the recording last sent to the player, and each session's
  // WebVTT once fetched (dropped when the popout closes, so a re-open picks
  // up corrections made since).
  const lastUriRef = useRef<string | null>(null);
  // A window this tab has just opened and not yet heard from. A seek posted
  // before its page can listen is lost, so the latest one is kept here and
  // sent again, once, when the player says it is ready. Until 15 Dec 2026 a
  // second quote clicked while the player was opening played the first.
  const awaitingReadyRef = useRef(false);
  const pendingSeekRef = useRef<{ type: string; pid: string; src: string; t: number } | null>(null);
  const subtitleCacheRef = useRef<Map<string, { text: string; language: string | null }>>(
    new Map(),
  );

  // Glow state — refs, not React state (performance)
  const glowIndexRef = useRef<Record<string, GlowEntry[]> | null>(null);
  const glowActiveRef = useRef<Set<Element>>(new Set());

  // The map is read again whenever a run lands (the signal the lenses re-read on), so
  // a quote from a session that arrived after the report opened can play.
  const { refreshKey } = useLastRun();

  // Fetch video map from API (or fall back to window globals for legacy mode)
  useEffect(() => {
    const win = window as unknown as Record<string, unknown>;

    // Export mode: no media available — leave videoMap empty
    if (win.BRISTLENOSE_EXPORT) {
      _videoMapLoaded();
      return;
    }

    // Legacy fallback: use window globals if present (static render path)
    if (win.BRISTLENOSE_VIDEO_MAP) {
      videoMapRef.current = win.BRISTLENOSE_VIDEO_MAP as VideoMap;
      _videoMap = videoMapRef.current;
      if (typeof win.BRISTLENOSE_PLAYER_URL === "string") {
        playerUrlRef.current = win.BRISTLENOSE_PLAYER_URL;
      }
      _videoMapLoaded();
      return;
    }
    // SPA mode: fetch from API (must include auth token)
    apiGet<{ video_map: VideoMap; player_url?: string }>("/video-map")
      .then((data) => {
        // A 200 without a map is a wrong answer, not an empty library: keep the old map.
        if (data.video_map) _videoMap = videoMapRef.current = data.video_map;
        if (data.player_url) playerUrlRef.current = data.player_url;
      })
      .catch((err) => {
        // Without the map nothing plays, and the Mac's right-click offers no Play.
        console.warn("[player] video map not read:", err);
      })
      .finally(() => _videoMapLoaded());
  }, [refreshKey]);

  // ── Glow helpers ─────────────────────────────────────────────────────

  const buildGlowIndex = useCallback(() => {
    const index: Record<string, GlowEntry[]> = {};

    // Transcript page segments — key by session ID (from URL), not speaker
    // code, because the popout player sends pid=sessionId in timeupdate
    // messages (e.g. "s1"), while data-participant holds the speaker code
    // (e.g. "m1", "p1").
    const segments = document.querySelectorAll<HTMLElement>(
      ".transcript-segment[data-start-seconds][data-end-seconds]",
    );
    // Extract session ID from pathname: /report/sessions/:sessionId
    const sessionMatch = window.location.pathname.match(
      /\/report\/sessions\/([^/]+)/,
    );
    const sessionId = sessionMatch?.[1] ?? null;
    segments.forEach((seg) => {
      // Use session ID when on a transcript page; fall back to
      // data-participant for other pages (shouldn't happen, but safe).
      const pid = sessionId ?? seg.getAttribute("data-participant");
      if (!pid) return;
      const start = parseFloat(seg.getAttribute("data-start-seconds") ?? "");
      const end = parseFloat(seg.getAttribute("data-end-seconds") ?? "");
      if (isNaN(start) || isNaN(end)) return;
      if (!index[pid]) index[pid] = [];
      index[pid].push({ el: seg, start, end });
    });

    // Fix zero-length segments (end == start) — use next segment's start
    for (const pid of Object.keys(index)) {
      const entries = index[pid];
      for (let i = 0; i < entries.length; i++) {
        if (entries[i].end <= entries[i].start) {
          entries[i].end =
            i + 1 < entries.length ? entries[i + 1].start : Infinity;
        }
      }
    }

    // Report page blockquotes
    const quotes = document.querySelectorAll<HTMLElement>(
      "blockquote[data-participant]",
    );
    quotes.forEach((bq) => {
      const pid = bq.getAttribute("data-participant");
      if (!pid) return;
      const tc = bq.querySelector<HTMLElement>(
        "a.timecode[data-seconds][data-end-seconds]",
      );
      if (!tc) return;
      const start = parseFloat(tc.getAttribute("data-seconds") ?? "");
      const end = parseFloat(tc.getAttribute("data-end-seconds") ?? "");
      if (isNaN(start) || isNaN(end)) return;
      if (!index[pid]) index[pid] = [];
      index[pid].push({ el: bq, start, end });
    });

    glowIndexRef.current = index;
  }, []);

  const clearAllGlow = useCallback(() => {
    glowActiveRef.current.forEach((el) => {
      el.classList.remove("bn-timecode-glow", "bn-timecode-playing");
      (el as HTMLElement).style.removeProperty("--bn-segment-progress");
      // Clear word-level highlights
      el.querySelectorAll<HTMLElement>(".transcript-word.bn-word-active").forEach(
        (ws) => ws.classList.remove("bn-word-active"),
      );
    });
    glowActiveRef.current = new Set();
  }, []);

  const updateGlow = useCallback(
    (pid: string, seconds: number, playing: boolean) => {
      if (!glowIndexRef.current) buildGlowIndex();

      const entries = glowIndexRef.current?.[pid] ?? [];
      const newActive = new Set<Element>();

      // Map element → corrected glow entry for progress computation
      const activeEntries = new Map<Element, GlowEntry>();

      for (const entry of entries) {
        if (seconds >= entry.start && seconds < entry.end) {
          newActive.add(entry.el);
          activeEntries.set(entry.el, entry);
        }
      }

      // Remove glow from elements no longer active
      glowActiveRef.current.forEach((el) => {
        if (!newActive.has(el)) {
          el.classList.remove("bn-timecode-glow", "bn-timecode-playing");
          (el as HTMLElement).style.removeProperty("--bn-segment-progress");
          // Clear word-level highlights when segment loses glow
          el.querySelectorAll<HTMLElement>(".transcript-word.bn-word-active").forEach(
            (ws) => ws.classList.remove("bn-word-active"),
          );
        }
      });

      // Add glow to newly active elements; auto-scroll transcript segments
      newActive.forEach((el) => {
        if (
          !glowActiveRef.current.has(el) &&
          el.classList.contains("transcript-segment")
        ) {
          el.scrollIntoView({ behavior: "smooth", block: "center" });
        }
        el.classList.add("bn-timecode-glow");
        if (playing) {
          el.classList.add("bn-timecode-playing");
        } else {
          el.classList.remove("bn-timecode-playing");
        }

        // Progress fill: set --bn-segment-progress (0–1) for transcript
        // segments so the CSS ::before left-border grows top-to-bottom.
        // Uses corrected start/end from the glow index (handles zero-length
        // segments whose end was fixed to the next segment's start).
        const entry = activeEntries.get(el);
        if (entry && el.classList.contains("transcript-segment")) {
          const dur = entry.end - entry.start;
          const progress =
            dur > 0 && isFinite(dur)
              ? Math.min(1, Math.max(0, (seconds - entry.start) / dur))
              : 0;
          (el as HTMLElement).style.setProperty(
            "--bn-segment-progress",
            String(progress),
          );

          // Word-level highlighting: scan word spans inside the active
          // segment and toggle .bn-word-active on the current word.
          const wordSpans = el.querySelectorAll<HTMLElement>(
            ".transcript-word[data-start][data-end]",
          );
          wordSpans.forEach((ws) => {
            const wStart = parseFloat(ws.getAttribute("data-start") ?? "");
            const wEnd = parseFloat(ws.getAttribute("data-end") ?? "");
            if (seconds >= wStart && seconds < wEnd) {
              ws.classList.add("bn-word-active");
            } else {
              ws.classList.remove("bn-word-active");
            }
          });
        }
      });

      glowActiveRef.current = newActive;
    },
    [buildGlowIndex],
  );

  const updatePlayState = useCallback((playing: boolean) => {
    glowActiveRef.current.forEach((el) => {
      if (playing) {
        el.classList.add("bn-timecode-playing");
      } else {
        el.classList.remove("bn-timecode-playing");
      }
    });
  }, []);

  // ── sendCommand ─────────────────────────────────────────────────────

  const sendCommand = useCallback(
    (command: string, data?: Record<string, unknown>) => {
      if (!playerWinRef.current || playerWinRef.current.closed) return;
      playerWinRef.current.postMessage(
        { type: "bristlenose-command", command, payload: data },
        window.location.origin,
      );
    },
    [],
  );

  // ── Subtitles ────────────────────────────────────────────────────────

  /** Tell the player whether to show subtitles (the viewer's setting). */
  const pushSubtitleSetting = useCallback(() => {
    sendCommand("setSubtitles", { show: getSubtitlePrefs().playerSubtitles });
  }, [sendCommand]);

  /**
   * Fetch the session's WebVTT (with the auth token — a <track src> in the
   * player cannot send it) and hand the text to the player, tagged with the
   * recording it belongs to. The video map keys each recording by session id
   * ("s1") as well as speaker code, so the session is recovered from the URI.
   */
  const deliverSubtitles = useCallback(async (uri: string) => {
    const sessionId = Object.keys(videoMapRef.current).find(
      (key) => /^s\d+$/.test(key) && videoMapRef.current[key] === uri,
    );
    if (!sessionId) return;
    let entry = subtitleCacheRef.current.get(sessionId);
    if (!entry) {
      try {
        entry = await apiGetText(
          `/sessions/${encodeURIComponent(sessionId)}/subtitles.vtt`,
        );
      } catch (err) {
        // The player plays without; say why, since a switched-on setting that
        // shows nothing is otherwise unexplained.
        console.warn(`bristlenose: no subtitles for session ${sessionId}`, err);
        return;
      }
      subtitleCacheRef.current.set(sessionId, entry);
    }
    const win = playerWinRef.current;
    if (!win || win.closed) return;
    const lang = entry.language || "und";
    let label = lang;
    try {
      label = new Intl.DisplayNames([i18n.language], { type: "language" }).of(lang) ?? lang;
    } catch {
      // Unknown or "und" — keep the code.
    }
    win.postMessage(
      { type: "bristlenose-subtitles", src: uri, vtt: entry.text, lang, label },
      window.location.origin,
    );
  }, []);

  // The viewer changed the setting (here, in another tab, or from the menu).
  useEffect(() => subscribeSubtitlePrefs(pushSubtitleSetting), [pushSubtitleSetting]);

  // ── seekTo ───────────────────────────────────────────────────────────

  const seekTo = useCallback((pid: string, seconds: number) => {
    const uri = videoMapRef.current[pid];
    if (!uri) return;

    const msg = { type: "bristlenose-seek", pid, src: uri, t: seconds };
    lastUriRef.current = uri;
    const hash =
      "#src=" +
      encodeURIComponent(uri) +
      "&t=" +
      seconds +
      "&pid=" +
      encodeURIComponent(pid);

    if (!playerWinRef.current || playerWinRef.current.closed) {
      const win = window.open(
        playerUrlRef.current + hash,
        "bristlenose-player",
        "width=720,height=480,resizable=yes,scrollbars=no",
      );
      playerWinRef.current = win;
      awaitingReadyRef.current = !!win;
      pendingSeekRef.current = null;
      _hasPlayer = !!win;
      postPlayerState(!!win, false);
      // The name may belong to a player left open by this tab before it
      // reloaded. `window.open` then only changes that page's address
      // fragment, which it read once at load, so the seek must also be said
      // in a message. A window that really is new has no listener yet and
      // loses these; its address and its `bristlenose-ready` carry them.
      if (win) {
        try {
          win.postMessage(msg, window.location.origin);
        } catch {
          // a window still on about:blank can refuse the target origin
        }
        void deliverSubtitles(uri);
      }
    } else {
      if (awaitingReadyRef.current) pendingSeekRef.current = msg;
      playerWinRef.current.postMessage(msg, window.location.origin);
      playerWinRef.current.focus();
      // An already-open player: send this recording's subtitles now. A new
      // window gets them on its `bristlenose-ready` instead — anything posted
      // before it has loaded is lost.
      void deliverSubtitles(uri);
    }
    announce(i18n.t("announce.playing", { pid }));
  }, [deliverSubtitles]);

  // ── Main effect: message listener + close polling ────────────────────

  useEffect(() => {
    const handleMessage = (e: MessageEvent) => {
      // Only accept messages from our own origin (or "null" for file:// URIs)
      if (e.origin !== window.location.origin && e.origin !== "null") return;
      const d = e.data;
      if (!d || typeof d.type !== "string") return;

      if (d.type === "bristlenose-ready") {
        // Only for a window this tab opened and has not heard from: the
        // player says ready again when the viewer reloads it, and every
        // open report tab hears that.
        const pending = awaitingReadyRef.current ? pendingSeekRef.current : null;
        awaitingReadyRef.current = false;
        pendingSeekRef.current = null;
        const win = playerWinRef.current;
        // Safe to send twice: the player keeps only the latest time.
        if (pending && win && !win.closed) win.postMessage(pending, window.location.origin);
        pushSubtitleSetting();
        // The recording the player actually loaded (after a reload that is
        // the one in its URL, not necessarily our last seek), and the last
        // seek too, in case that message arrived before the page could hear it.
        if (typeof d.src === "string" && d.src) void deliverSubtitles(d.src);
        if (lastUriRef.current && lastUriRef.current !== d.src) {
          void deliverSubtitles(lastUriRef.current);
        }
      } else if (d.type === "bristlenose-subtitles-mode") {
        // The viewer switched subtitles with the player's own CC control.
        setSubtitlePref("playerSubtitles", !!d.show);
      } else if (d.type === "bristlenose-timeupdate" && d.pid) {
        // The player is running, so it heard us: nothing is owed. This also
        // covers a player window that outlived a reload of this tab, which
        // is reused without ever saying ready. Not covered: a reused window
        // that is playing and is sent to a different page can report its old
        // time once more before the new page loads, and a quote clicked in
        // that moment is lost as before.
        awaitingReadyRef.current = false;
        pendingSeekRef.current = null;
        const playing = d.playing !== undefined ? d.playing : true;
        updateGlow(d.pid, d.seconds, playing);
        if (typeof d.seconds === "number") setPlayerTime({ pid: String(d.pid), seconds: d.seconds });
      } else if (d.type === "bristlenose-playstate" && d.pid) {
        _playerPlaying = !!d.playing;
        postPlayerState(true, !!d.playing);
        updatePlayState(d.playing);
      }
    };

    window.addEventListener("message", handleMessage);

    // BroadcastChannel fallback — WKWebView popouts may have
    // window.opener=null, so postMessage from player never arrives.
    // BroadcastChannel is same-origin and works across WKWebViews.
    let bc: BroadcastChannel | null = null;
    try {
      bc = new BroadcastChannel("bristlenose-player");
      bc.onmessage = handleMessage;
    } catch {
      // BroadcastChannel not supported (older browsers, file:// in some engines)
    }

    // Poll for player window closure
    const pollInterval = setInterval(() => {
      if (playerWinRef.current && playerWinRef.current.closed) {
        playerWinRef.current = null;
        subtitleCacheRef.current.clear();
        _hasPlayer = false;
        _playerPlaying = false;
        postPlayerState(false, false);
        clearAllGlow();
        setPlayerTime(null);
      }
    }, 1000);

    return () => {
      window.removeEventListener("message", handleMessage);
      if (bc) { try { bc.close(); } catch { /* already closed */ } }
      clearInterval(pollInterval);
      _hasPlayer = false;
      _playerPlaying = false;
      postPlayerState(false, false);
      clearAllGlow();
    };
  }, [updateGlow, updatePlayState, clearAllGlow, pushSubtitleSetting, deliverSubtitles]);

  // ── Backward-compat shim ─────────────────────────────────────────────

  useEffect(() => {
    (window as unknown as Record<string, unknown>).seekTo = seekTo;
  }, [seekTo]);

  // ── Clear glow index on route change (force rebuild for new DOM) ─────

  const location = useLocation();
  useEffect(() => {
    glowIndexRef.current = null;
  }, [location.pathname]);

  // ── Render ───────────────────────────────────────────────────────────

  const value: PlayerContextValue = { seekTo, sendCommand };

  return (
    <PlayerContext.Provider value={value}>{children}</PlayerContext.Provider>
  );
}
