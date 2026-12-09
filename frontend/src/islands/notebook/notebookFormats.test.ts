/**
 * The notebook's outputs, one list (docs/design-notebook.md §12, §9.4): this
 * module against `tests/fixtures/notebook-formats-contract.json`, which Swift's
 * `NotebookFormatContractTests` and `tests/test_notebook_formats_contract.py`
 * read too. A format, route, type or label changed on one side fails the others.
 */

import { describe, expect, it } from "vitest";
import contract from "../../../../tests/fixtures/notebook-formats-contract.json";
import en from "../../../../bristlenose/locales/en/notebook.json";
import { CLIPBOARD_FLAVOURS, NOTEBOOK_FORMATS, formatInfo, notebookFormat } from "./notebookFormats";

/** A dotted key's value in a locale file, or undefined. */
function lookup(tree: unknown, key: string): unknown {
  return key.split(".").reduce<unknown>((node, part) => (node as Record<string, unknown> | undefined)?.[part], tree);
}

describe("the notebook's formats (the contract)", () => {
  it("are the contract's, in its order", () => {
    expect(NOTEBOOK_FORMATS).toEqual(contract.formats);
  });

  it("copy writes the contract's flavours, in its order", () => {
    expect(CLIPBOARD_FLAVOURS).toEqual(contract.clipboard);
  });

  it("name words that exist", () => {
    expect(contract.namespace).toBe("notebook");
    for (const f of NOTEBOOK_FORMATS) {
      expect(typeof lookup(en, f.label), f.label).toBe("string");
      expect(typeof lookup(en, f.heading), f.heading).toBe("string");
      expect(typeof lookup(en, f.name), f.name).toBe("string");
    }
  });

  it("read a message's format, and anything else as the page", () => {
    expect(notebookFormat("md")).toBe("md");
    expect(notebookFormat("docx")).toBe("docx");
    expect(notebookFormat("pdf")).toBe("html");
    expect(notebookFormat(undefined)).toBe("html");
    expect(formatInfo("docx").route).toBe("export.docx");
  });
});
