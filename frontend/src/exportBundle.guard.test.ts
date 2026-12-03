/**
 * Guard: the single-file export build must not contain the dev specimen pages.
 *
 * PickerSpecimen carries a fixture (people's names), as the style guide's
 * sections do, and the export is the file
 * a researcher hands to a client. vite.export.config.ts aliases the two
 * specimen tab modules to a stub; this builds the real export config in memory
 * and fails if any specimen module is reachable from the export entry, or if a
 * fixture name leaks.
 */
import { build, type InlineConfig } from "vite";
import type { RolldownOutput } from "rolldown";
import { describe, expect, it } from "vitest";

let built: Promise<RolldownOutput> | null = null;

/** One build of the real export config, shared by every check here: a build
 *  takes most of a minute and the suite runs in parallel. */
function buildExport(): Promise<RolldownOutput> {
  built ??= buildOnce();
  return built;
}

async function buildOnce(): Promise<RolldownOutput> {
  const config: InlineConfig = {
    configFile: "vite.export.config.ts", // relative to the vitest root (frontend/),
    logLevel: "silent",
    build: { write: false },
  };
  const result = await build(config);
  return (Array.isArray(result) ? result[0] : result) as RolldownOutput;
}

describe("export bundle", () => {
  it("contains no specimen module and no fixture names", { timeout: 120_000 }, async () => {
    const out = await buildExport();
    const chunks = out.output.filter((o) => o.type === "chunk");
    expect(chunks.length).toBeGreaterThan(0);

    const ids = chunks.flatMap((c) => ("moduleIds" in c ? c.moduleIds : []));
    // Prove the check can see modules at all (a vacuous pass is no guard).
    expect(ids.some((id) => id.endsWith("router.tsx"))).toBe(true);
    expect(ids.filter((id) => /Specimen|StyleGuide|styleGuide|KeylineLab|keylineLab|TagSidebarLab|tagSidebarLab/.test(id))).toEqual([]);

    const code = chunks.map((c) => ("code" in c ? c.code : "")).join("\n");
    for (const needle of ["Marcus Bell", "Kerri Ng", "Amara Nwosu"]) {
      expect(code).not.toContain(needle);
    }
  });

  it("carries no notebook: no editor, no notebook module, no notebook strings", { timeout: 120_000 }, async () => {
    // The report export never carries the notebook (docs/design-notebook.md
    // §12.1, §12.6). Its lens and Quotes button are lazy in serve mode, but this
    // build inlines lazy imports: the editor rode in every report until aliased.
    const out = await buildExport();
    const chunks = out.output.filter((o) => o.type === "chunk");
    const ids = chunks.flatMap((c) => ("moduleIds" in c ? c.moduleIds : []));
    expect(ids.some((id) => id.endsWith("router.tsx"))).toBe(true);
    const notebook = ids.filter((id) => /islands\/notebook\//.test(id) && !id.endsWith("notebook.export.tsx"));
    expect(notebook).toEqual([]);
    expect(ids.filter((id) => /@tiptap|prosemirror/.test(id))).toEqual([]);
    expect(ids.filter((id) => /locales\/[^/]+\/notebook\.json$/.test(id))).toEqual([]);
    const code = chunks.map((c) => ("code" in c ? c.code : "")).join("\n");
    expect(code.toLowerCase()).not.toContain("prosemirror");
    // ...while Export Notebook…'s page, the read-only walker, is there (§12.1).
    expect(ids.some((id) => id.endsWith("islands/notebookPage/NotebookPage.tsx"))).toBe(true);
  });
});
