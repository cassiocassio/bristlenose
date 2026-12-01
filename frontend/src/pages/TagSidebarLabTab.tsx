import { lazy } from "react";

// Lazy-loaded so the island code-splits into its own chunk, like KeylineLabTab. The router
// registers it only in a Vite dev build; `__PURE__` lets a production build drop this module,
// and with it the island, when nothing uses it.
const TagSidebarLab = /* @__PURE__ */ lazy(() =>
  import("../islands/TagSidebarLab").then((m) => ({ default: m.TagSidebarLab })),
);

export function TagSidebarLabTab() {
  return <TagSidebarLab />;
}
