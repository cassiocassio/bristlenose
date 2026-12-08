/**
 * The notebook's writes tell the project's other pages, so a second window
 * catches up at once (docs/design-notebook.md §4.5). A write that changes
 * nothing they would show (the lease timer's renewal), a read, and a refused
 * write say nothing.
 */

import { beforeEach, describe, expect, it, vi } from "vitest";

const announced = vi.fn();
vi.mock("../../contexts/ConditionStore", () => ({ announceNotebookWrite: () => announced() }));
vi.mock("../../utils/api", () => ({ apiBase: () => "/api/projects/1", authHeaders: (h = {}) => h }));

import { getNotebook, putNotebook, renewLease, takeLease } from "./notebookApi";

function answer(body: unknown, status = 200) {
  return { ok: status < 300, status, json: async () => body } as Response;
}

beforeEach(() => {
  announced.mockClear();
  globalThis.fetch = vi.fn(async () => answer({ revision: 4, lineage: "a", dropped: [], held: true })) as typeof fetch;
});

describe("which notebook requests tell the other pages", () => {
  it("a save and taking the lease do", async () => {
    await putNotebook({ doc: { type: "doc", content: [] }, base_revision: 3, lineage: "a", client: "c", blocks: {} });
    expect(announced).toHaveBeenCalledTimes(1);
    await takeLease("c");
    expect(announced).toHaveBeenCalledTimes(2);
  });

  it("a read and the lease timer's renewal do not", async () => {
    await getNotebook("c");
    await renewLease("c");
    expect(announced).not.toHaveBeenCalled();
  });

  it("a refused write does not", async () => {
    globalThis.fetch = vi.fn(async () => answer({ reason: "lease_held" }, 409)) as typeof fetch;
    await expect(
      putNotebook({ doc: { type: "doc", content: [] }, base_revision: 3, lineage: "a", client: "c", blocks: {} }),
    ).rejects.toThrow();
    expect(announced).not.toHaveBeenCalled();
  });
});
