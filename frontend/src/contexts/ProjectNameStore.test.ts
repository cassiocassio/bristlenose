import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../utils/api", async (importOriginal) => {
  const actual = (await importOriginal()) as Record<string, unknown>;
  return { ...actual, apiGet: vi.fn() };
});

import { apiGet } from "../utils/api";
import {
  getProjectName,
  loadProjectName,
  resetProjectNameStore,
  setProjectName,
} from "./ProjectNameStore";

function deferred<T>() {
  let resolve!: (v: T) => void;
  const promise = new Promise<T>((r) => (resolve = r));
  return { promise, resolve };
}

describe("ProjectNameStore", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    resetProjectNameStore();
  });
  afterEach(() => resetProjectNameStore());

  it("a rename that lands while a read is in flight is not undone by the read", async () => {
    const read = deferred<{ project_name: string }>();
    vi.mocked(apiGet).mockReturnValue(read.promise);
    loadProjectName(0);

    setProjectName("New name");
    read.resolve({ project_name: "Old folder name" });
    await read.promise;
    await Promise.resolve();

    expect(getProjectName()).toBe("New name");
  });

  it("reads again when a run ends (a first analysis names an Untitled row)", async () => {
    vi.mocked(apiGet).mockResolvedValue({ project_name: "Untitled" });
    loadProjectName(0);
    await vi.waitFor(() => expect(getProjectName()).toBe("Untitled"));

    vi.mocked(apiGet).mockResolvedValue({ project_name: "Opholdsstue" });
    loadProjectName(1);
    await vi.waitFor(() => expect(getProjectName()).toBe("Opholdsstue"));
  });
});
