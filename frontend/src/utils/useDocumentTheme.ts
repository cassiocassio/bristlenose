import { useLayoutEffect } from "react";

import { applyTheme, type Appearance } from "./appearance";
import { applyBootPalette } from "./bootPalette";

/** Force the appearance and palette a lab page asks for (the keyline lab, the tag
 *  sidebar lab), through the app's own functions,
 *  and put back what was there when the page goes. Settings' General section re-applies
 *  the SAVED appearance when its chunk lands (style guide, 25 Nov 2026), so reassert. */
export function useDocumentTheme(appearance: Appearance | null, palette: string | null): void {
  useLayoutEffect(() => {
    if (!appearance && !palette) return;
    const root = document.documentElement;
    const before = { theme: root.getAttribute("data-theme"), palette: root.getAttribute("data-color-theme"), scheme: root.style.colorScheme };
    const apply = () => {
      if (palette && root.getAttribute("data-color-theme") !== palette) applyBootPalette(root, { getItem: () => palette });
      if (appearance && (root.getAttribute("data-theme") ?? "auto") !== appearance) applyTheme(appearance);
    };
    apply();
    const mo = new MutationObserver(apply);
    mo.observe(root, { attributes: true, attributeFilter: ["data-theme", "data-color-theme"] });
    return () => {
      mo.disconnect();
      const put = (name: string, v: string | null) => (v === null ? root.removeAttribute(name) : root.setAttribute(name, v));
      put("data-theme", before.theme);
      put("data-color-theme", before.palette);
      root.style.colorScheme = before.scheme;
    };
  }, [appearance, palette]);
}
