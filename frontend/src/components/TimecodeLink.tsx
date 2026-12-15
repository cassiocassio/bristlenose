import { useContext, useCallback } from "react";
import { PlayerContext, useHasRecording } from "../contexts/PlayerContext";
import { formatTimecode } from "../utils/format";
import { momentPlace, placeProps } from "../utils/contextPlace";

interface TimecodeLinkProps {
  /** The time shown and where the recording opens. */
  seconds: number;
  /** The paragraph's time, for the transcript link, when it differs: a quote's stored start. */
  paragraphSeconds?: number;
  endSeconds?: number;
  participantId: string;
  /** The session the moment is in, so the Mac's right-click can offer its transcript. Without it
   *  the menu offers Play alone: the player is keyed by participant code, which names no session. */
  sessionId?: string;
  formatted?: string;
  "data-testid"?: string;
}

export function TimecodeLink({
  seconds,
  paragraphSeconds,
  endSeconds,
  participantId,
  sessionId,
  formatted,
  "data-testid": testId,
}: TimecodeLinkProps) {
  const playerCtx = useContext(PlayerContext);
  const display = formatted ?? `[${formatTimecode(seconds)}]`;
  const playable = useHasRecording(participantId);

  const handleClick = useCallback(
    (e: React.MouseEvent) => {
      if (!playerCtx) return; // Legacy island mode — vanilla JS handles clicks
      if (e.metaKey || e.ctrlKey || e.shiftKey) return;
      e.preventDefault();
      playerCtx.seekTo(participantId, seconds);
    },
    [playerCtx, participantId, seconds],
  );

  if (playerCtx && !playable) return <span className="timecode">{display}</span>;

  return (
    <a
      className="timecode"
      href={`#t=${seconds}`}
      data-participant={participantId}
      data-seconds={seconds}
      {...(endSeconds !== undefined && { "data-end-seconds": endSeconds })}
      onClick={playerCtx ? handleClick : undefined}
      {...placeProps(momentPlace("play", sessionId, paragraphSeconds ?? seconds, participantId, seconds))}
      data-testid={testId}
    >
      <span className="timecode-bracket">[</span>
      {display.replace(/^\[/, "").replace(/\]$/, "")}
      <span className="timecode-bracket">]</span>
    </a>
  );
}
