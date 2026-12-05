/**
 * Whether this is a developer's build: the Mac app's Debug build (Cmd+R in Xcode), which injects
 * `window.__BRISTLENOSE_DEBUG_BUILD__` under `#if DEBUG` (WebView.swift), or `serve --dev` in the
 * browser. Never the App Store, TestFlight or the Developer-ID beta (Release builds), never a plain
 * `bristlenose serve`, never an exported report. For comparison tools a researcher must not see;
 * the user's own Diagnostics preference is `diagnosticsEnabled()`, a different question
 * (docs/design-feature-flags.md, tier D).
 */
import { isExportMode } from "./exportData";

export function isDebugBuild(): boolean {
  if (isExportMode()) return false;
  const w = window as unknown as Record<string, unknown>;
  return w.__BRISTLENOSE_DEBUG_BUILD__ === true || w.__BRISTLENOSE_DEV__ === true;
}
