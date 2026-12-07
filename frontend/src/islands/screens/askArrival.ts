import { screenRef, type ScreenLike } from "./screenModel";

/** Resolve a local address token to exactly one screen version in this response.
 * Positions are valid only for these rows; they are not durable references.
 * The short token is a fingerprint, not a secret, and collisions fail closed. */
export function resolveAskScreenArrival(
  screens: ScreenLike[], ref: string, session: string,
): { screenIndex: number; tabIndex: number } | null {
  if (!ref || !session) return null;
  const matches = screens.flatMap((screen, index) => screenRef(screen.key) === ref ? [index] : []);
  if (matches.length !== 1) return null;
  const screenIndex = matches[0];
  const versions = screens[screenIndex].tabs.flatMap((tab, index) => tab.session_id === session ? [index] : []);
  return versions.length === 1 ? { screenIndex, tabIndex: versions[0] } : null;
}
