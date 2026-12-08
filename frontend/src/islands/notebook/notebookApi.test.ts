/**
 * The notebook's writes tell the project's other pages, so a second window
 * catches up at once (docs/design-notebook.md §4.5). A write that changes
 * nothing they would show (the lease timer's renewal), a read, and a refused
 * write say nothing.
 */

import { beforeEach, describe, expect, it, vi } from "vitest";

const checked = vi.fn();
vi.mock("../../contexts/ConditionStore", () => ({ checkConditionNow: () => checked() }));
vi.mock("../../utils/api", () => ({ apiBase: () => "/api/projects/1", authHeaders: (h = {}) => h }));

import { getNotebook, putNotebook, renewLease, takeLease } from "./notebookApi";

/** What the project's other pages hear on the channel. */
const heard: unknown[] = [];
const other = new BroadcastChannel("bn-condition:/api/projects/1");
other.onmessage = (e) => heard.push(e.data);
const settle = () => new Promise((r) => setTimeout(r, 50));

function answer(body: unknown, status = 200) {
  return { ok: status < 300, status, json: async () => body } as Response;
}

beforeEach(() => {
  heard.length = 0;
  checked.mockClear();
  globalThis.fetch = vi.fn(async () => answer({ revision: 4, lineage: "a", dropped: [], held: true })) as typeof fetch;
});

describe("which notebook requests tell the other pages", () => {
  it("a save and taking the lease do", async () => {
    await putNotebook({ doc: { type: "doc", content: [] }, base_revision: 3, lineage: "a", client: "c", blocks: {} });
    await settle();
    expect(heard).toEqual(["notebook"]);
    await takeLease("c");
    await settle();
    expect(heard).toEqual(["notebook", "notebook"]);
  });

  it("a read and the lease timer's renewal do not", async () => {
    await getNotebook("c");
    await renewLease("c");
    await settle();
    expect(heard).toEqual([]);
  });

  it("a refused write does not", async () => {
    globalThis.fetch = vi.fn(async () => answer({ reason: "lease_held" }, 409)) as typeof fetch;
    await expect(
      putNotebook({ doc: { type: "doc", content: [] }, base_revision: 3, lineage: "a", client: "c", blocks: {} }),
    ).rejects.toThrow();
    await settle();
    expect(heard).toEqual([]);
  });
});

describe("a write announced by another page", () => {
  it("makes this page check the condition at once, once it has used the notebook", async () => {
    await getNotebook("c"); // a page listens from its first notebook request
    other.postMessage("notebook");
    await vi.waitFor(() => expect(checked).toHaveBeenCalledTimes(1), { timeout: 1000 });
  });

  it("is heard only within the same project", async () => {
    await getNotebook("c");
    const elsewhere = new BroadcastChannel("bn-condition:/api/projects/2");
    elsewhere.postMessage("notebook");
    await new Promise((r) => setTimeout(r, 200));
    expect(checked).not.toHaveBeenCalled();
    elsewhere.close();
  });
});
