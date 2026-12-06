/**
 * Video in place (docs/design-notebook.md §10): the quote's moment, played in
 * the notebook. A `<video>` on the pop-out player's own `/media/…` URL; no new
 * route.
 *
 * - **Loads little.** No `src` until Play, the session's thumbnail as the
 *   poster, and only one player live at a time: starting one releases the
 *   other (`removeAttribute("src")`, `load()`), so twenty open clips hold one
 *   decoder, not twenty. Leaving a clip releases it too.
 * - **The window** is the quote's start and end, padded as the clip export pads
 *   (3 s before, 2 s after), and it is held: a seek outside it comes back to
 *   it, and it stops at the end. The stop is a timer from the playhead, always,
 *   sharpened by the frame callback where the browser runs one (WebKit offers
 *   the function and, measured headless, never called it); never `timeupdate`,
 *   which can run 250 ms on into the next speaker. The whole recording is the
 *   pop-out player's.
 * - **Captions** are the session's own WebVTT (the pop-out's, built from the
 *   live transcript with the clip writer's escaping), as a Blob track switched
 *   on when it loads (WebKit leaves a swapped track off). The video plays the
 *   whole file, so the session's times are the track's.
 */

import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";
import { useTranslation } from "react-i18next";
import { NOTEBOOK_STRINGS } from "./notebookStrings";
import { apiGet, apiGetText } from "../../utils/api";

/** The clip export's padding (clip_manifest.apply_padding). */
export const PAD_BEFORE = 3;
export const PAD_AFTER = 2;

interface Media {
  url: string;
  poster: string | null;
}

let mediaMap: Promise<Map<string, Media>> | null = null;

/** Each session's recording and poster, read once per page. A session whose
 *  recording is sound only (the server says so, from the file's type) is left
 *  out: it has no clip to show (§10). */
export function sessionMedia(): Promise<Map<string, Media>> {
  if (!mediaMap) {
    mediaMap = Promise.all([
      apiGet<{ video_map: Record<string, string>; audio_only?: string[] }>("/video-map"),
      apiGet<{ sessions: { session_id: string; thumbnail_url: string | null }[] }>("/sessions").catch(
        () => ({ sessions: [] }),
      ),
    ])
      .then(([vm, list]) => {
        const posters = new Map((list.sessions ?? []).map((s) => [s.session_id, s.thumbnail_url]));
        const sound = new Set(vm.audio_only ?? []);
        const out = new Map<string, Media>();
        for (const [key, url] of Object.entries(vm.video_map ?? {})) {
          if (/^s\d/.test(key) && !sound.has(key)) out.set(key, { url, poster: posters.get(key) ?? null });
        }
        return out;
      })
      .catch((e: unknown) => {
        mediaMap = null;
        throw e;
      });
  }
  return mediaMap;
}

export function resetSessionMediaForTests(): void {
  mediaMap = null;
  live = null;
}

/** The one player holding a decoder, if any. */
let live: HTMLVideoElement | null = null;

/** Each live player's way to say it was released, so it shows Play again. */
const onRelease = new WeakMap<HTMLVideoElement, () => void>();

function release(video: HTMLVideoElement): void {
  video.pause();
  video.removeAttribute("src");
  video.load();
  if (live === video) live = null;
  onRelease.get(video)?.();
}

type FrameVideo = HTMLVideoElement & {
  requestVideoFrameCallback?: (cb: (now: number, meta: { mediaTime: number }) => void) => number;
  cancelVideoFrameCallback?: (handle: number) => void;
};

/** Hold ``video`` to ``from``–``end``: a seek outside comes back, and it stops
 *  at ``end``. A timer always (every 250 ms at most, and exactly at the end),
 *  and each frame too where the browser calls back per frame. Re-armed on
 *  every play and seek. Returns the canceller. */
export function stopAt(video: FrameVideo, end: number, from = 0): () => void {
  let cancelled = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let handle = 0;
  let framed = false;
  const stopIfPast = (t: number) => {
    if (t >= end) {
      video.pause();
      return true;
    }
    return false;
  };
  const tick = (_now: number, meta: { mediaTime: number }) => {
    framed = false;
    if (cancelled || stopIfPast(meta.mediaTime)) return;
    frame();
  };
  const frame = () => {
    if (cancelled || framed || typeof video.requestVideoFrameCallback !== "function") return;
    framed = true;
    handle = video.requestVideoFrameCallback(tick);
  };
  const arm = () => {
    clearTimeout(timer);
    if (cancelled || video.paused) return;
    if (stopIfPast(video.currentTime)) return;
    const left = (end - video.currentTime) / (video.playbackRate || 1);
    timer = setTimeout(arm, Math.min(left * 1000, 250));
  };
  const onSeeking = () => {
    // The scrubber spans the whole recording; the clip is the quote's moment.
    if (video.currentTime < from - 0.25) video.currentTime = from;
    else if (video.currentTime > end) video.currentTime = end;
  };
  const onPlay = () => {
    arm();
    frame();
  };
  video.addEventListener("play", onPlay);
  video.addEventListener("seeked", onPlay);
  video.addEventListener("seeking", onSeeking);
  onPlay();
  return () => {
    cancelled = true;
    clearTimeout(timer);
    if (framed) video.cancelVideoFrameCallback?.(handle);
    video.removeEventListener("play", onPlay);
    video.removeEventListener("seeked", onPlay);
    video.removeEventListener("seeking", onSeeking);
  };
}

export function ClipPlayer({
  session,
  start,
  end,
  language,
}: {
  session: string;
  start: number;
  end: number;
  language: string;
}) {
  const { t } = useTranslation("notebook", NOTEBOOK_STRINGS);
  // The element, kept past React's own ref clearing, so leaving can release it.
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const setVideo = useCallback((el: HTMLVideoElement | null) => {
    if (el) videoRef.current = el;
  }, []);
  const alive = useRef(true);
  const [media, setMedia] = useState<Media | null | undefined>(undefined);
  const [captions, setCaptions] = useState<string | null>(null);
  const [trackLang, setTrackLang] = useState(language);
  const [failed, setFailed] = useState(false);
  /** Has this player been given its recording (a decoder held)? */
  const [started, setStarted] = useState(false);
  const from = Math.max(0, start - PAD_BEFORE);
  // A quote whose end was never recorded reads 0: the window is then its start.
  const to = Math.max(end, start) + PAD_AFTER;

  useEffect(() => {
    sessionMedia()
      .then((m) => alive.current && setMedia(m.get(session) ?? null))
      .catch(() => alive.current && setMedia(null));
  }, [session]);

  // Leaving (Hide Clip, a removed block, another lens) releases the decoder.
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
      const video = videoRef.current;
      if (video) release(video);
    };
  }, []);
  useEffect(() => () => {
    if (captions) URL.revokeObjectURL(captions);
  }, [captions]);

  useEffect(() => {
    const video = videoRef.current;
    if (!video || !started) return;
    if (video.currentTime < from || video.currentTime > to) video.currentTime = from;
    return stopAt(video, to, from);
  }, [from, to, started]);

  // Captions on once they arrive. WebKit leaves a swapped-in track "disabled",
  // and a disabled track never loads (so its load event never comes): setting
  // the mode is what loads it (measured in WebKit, 3 Dec 2026).
  useEffect(() => {
    const track = videoRef.current?.textTracks?.[0];
    if (captions && track) track.mode = "showing";
  }, [captions]);

  // Once it has its recording, focus moves to it: the Play button has gone.
  useEffect(() => {
    if (started) videoRef.current?.focus();
  }, [started]);

  const play = () => {
    const video = videoRef.current;
    if (!video || !media) return;
    if (live && live !== video) release(live);
    live = video;
    if (!video.getAttribute("src")) {
      onRelease.set(video, () => {
        if (!alive.current) return;
        setStarted(false);
        setFailed(false);
      });
      setStarted(true);
      video.src = media.url;
      // `preload="none"` loads no metadata on a src alone: play() starts the load,
      // and must be called now, inside the click, or the browser may refuse it.
      video.addEventListener("loadedmetadata", () => (video.currentTime = from), { once: true });
    }
    video.currentTime = from;
    video.play().then(
      () => alive.current && setFailed(false),
      (e: unknown) => {
        // Released before it started (another clip's Play): not a failure.
        if (e instanceof DOMException && e.name === "AbortError") return;
        if (alive.current) setFailed(true);
      },
    );
    if (!captions) {
      apiGetText(`/sessions/${encodeURIComponent(session)}/subtitles.vtt`)
        .then((vtt) => {
          const url = URL.createObjectURL(new Blob([vtt.text], { type: "text/vtt" }));
          if (!alive.current) {
            URL.revokeObjectURL(url); // left before it arrived
            return;
          }
          if (vtt.language) setTrackLang(vtt.language);
          setCaptions(url);
        })
        .catch(() => {}); // the clip plays without captions
    }
  };

  // The player's own keys (Space, arrows, k, m, f…) are the player's: none of
  // them reaches the report's single-key shortcuts or the editor.
  const keepKeys = (e: KeyboardEvent) => e.stopPropagation();

  if (media === undefined) return null;
  if (media === null) return <p className="bn-nb-status">{t("clipUnavailable")}</p>;
  return (
    <div className="bn-nb-clip">
      <video
        ref={setVideo}
        // Native controls once it has its recording: before that, theirs would do nothing.
        controls={started}
        preload="none"
        poster={media.poster ?? undefined}
        playsInline
        tabIndex={started ? 0 : -1}
        onKeyDown={keepKeys}
        onPlay={(e) => {
          // Native controls can start it too: the same rules apply.
          const video = e.currentTarget;
          if (live && live !== video) release(live);
          live = video;
          if (video.currentTime < from - 0.5 || video.currentTime >= to) video.currentTime = from;
        }}
        onError={() => started && setFailed(true)}
      >
        {/* Always a captions track; it gets the session's cues on Play (keyed, so
            the new source loads). The effect above switches it on: React attaches
            no load listener to <track>, so an onLoad here never ran (review). */}
        <track key={captions ?? "none"} kind="captions" src={captions ?? undefined} srcLang={trackLang} default />
      </video>
      {!started ? (
        <button type="button" className="bn-nb-clip-play" onClick={play}>
          {t("playClip")}
        </button>
      ) : null}
      {failed ? <p className="bn-nb-status">{t("clipUnavailable")}</p> : null}
    </div>
  );
}
