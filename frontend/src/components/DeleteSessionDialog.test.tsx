import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { DeleteSessionDialog } from "./DeleteSessionDialog";
import type { DeletionPreview } from "../utils/sessionDeletion";

const toast = vi.hoisted(() => vi.fn());
vi.mock("../utils/toast", () => ({ toast }));

const preview = (over: Partial<DeletionPreview> = {}): DeletionPreview => ({
  session_id: "s3",
  session_number: 3,
  project_name: "Rockclimbing",
  quotes: 12,
  loss: {
    edited_quotes: 0, tags: 2, starred_quotes: 1, renamed_speakers: 1,
    hidden_quotes: 0, transcript_edits: 0, speaker_picks: 0, removed_badges: 0,
  },
  files: [
    { path: "Climbing Research S2.mov", added_later: false },
    { path: "Climbing Research S2 (1).mov", added_later: true },
  ],
  last_session: false,
  refusal: null,
  digest: "abc",
  ...over,
});

let posted: unknown[] = [];
function stub(p: DeletionPreview, outcome = { trashed: ["a"], binned: [] as string[], bin_folder: "/x" }) {
  posted = [];
  vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => {
    if (url.endsWith("/deletion")) return Promise.resolve({ ok: true, json: async () => p });
    if (url.endsWith("/delete")) {
      posted.push(JSON.parse(String(init?.body)));
      return Promise.resolve({ ok: true, json: async () => outcome });
    }
    return Promise.resolve({ ok: false, status: 404, json: async () => ({}) });
  }));
}

beforeEach(() => toast.mockClear());

describe("Delete Session's browser confirmation", () => {
  it("says what goes: the quotes, the work, and every file", async () => {
    stub(preview());
    render(<DeleteSessionDialog sessionId="s3" sessionNumber={3} onClose={() => {}} />);
    expect(await screen.findByText("Delete Session 3 from “Rockclimbing”?")).toBeTruthy();
    expect(screen.getByText(/its 12 quotes are deleted from this study, and the files it was made from are moved to the Trash/)).toBeTruthy();
    expect(screen.getByText("Your work on this session will be discarded:")).toBeTruthy();
    expect(screen.getByText("2 tags")).toBeTruthy();
    expect(screen.getByText("1 starred quote")).toBeTruthy();
    expect(screen.queryByText(/edited quote/)).toBeNull(); // a zero count is left out
    expect(screen.getByText("Moved to the Trash:")).toBeTruthy();
    expect(screen.getByText(/added after analysis/)).toBeTruthy();
  });

  it("starts on Cancel and gives Return to nothing: there is no default button", async () => {
    stub(preview());
    render(<DeleteSessionDialog sessionId="s3" sessionNumber={3} onClose={() => {}} />);
    const cancel = await screen.findByTestId("bn-delete-session-cancel");
    await waitFor(() => expect(document.activeElement).toBe(cancel));
    const del = screen.getByTestId("bn-delete-session-confirm");
    expect(del.className).not.toMatch(/primary|danger/);
    fireEvent.keyDown(screen.getByTestId("bn-delete-session-dialog"), { key: "Enter" });
    expect(posted).toEqual([]);
  });

  it("sends the preview's digest back, and says so when a file went to the bin folder", async () => {
    stub(preview(), { trashed: [], binned: ["a.mov"], bin_folder: "/x" });
    const onClose = vi.fn();
    render(<DeleteSessionDialog sessionId="s3" sessionNumber={3} onClose={onClose} />);
    fireEvent.click(await screen.findByTestId("bn-delete-session-confirm"));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(posted).toEqual([{ digest: "abc" }]);
    expect(toast.mock.calls[0][0]).toMatch(/1 file couldn’t go to the Trash.*“Deleted by Bristlenose”/);
  });

  it("can't be cancelled once Delete is pressed: Cancel and Escape wait for the answer", async () => {
    let answer: (v: unknown) => void = () => {};
    vi.stubGlobal("fetch", vi.fn((url: string) => {
      if (url.endsWith("/deletion")) return Promise.resolve({ ok: true, json: async () => preview() });
      return new Promise((r) => { answer = r; });
    }));
    const onClose = vi.fn();
    render(<DeleteSessionDialog sessionId="s3" sessionNumber={3} onClose={onClose} />);
    fireEvent.click(await screen.findByTestId("bn-delete-session-confirm"));
    const cancel = screen.getByTestId("bn-delete-session-cancel") as HTMLButtonElement;
    await waitFor(() => expect(cancel.disabled).toBe(true));
    fireEvent.keyDown(document, { key: "Escape" });
    fireEvent.click(cancel);
    expect(onClose).not.toHaveBeenCalled();
    answer({ ok: true, json: async () => ({ trashed: ["a"], binned: [], bin_folder: "/x" }) });
    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
  });

  it("with no files to move, says only what is deleted", async () => {
    stub(preview({ files: [] }));
    render(<DeleteSessionDialog sessionId="s3" sessionNumber={3} onClose={() => {}} />);
    expect(await screen.findByText("Its transcript and its 12 quotes are deleted from this study.")).toBeTruthy();
    expect(screen.queryByText("Moved to the Trash:")).toBeNull();
  });

  it("says it couldn't count rather than listing nothing", async () => {
    stub(preview({ loss: null }));
    render(<DeleteSessionDialog sessionId="s3" sessionNumber={3} onClose={() => {}} />);
    expect(await screen.findByText(/couldn’t count your stars, tags and edits on this session/)).toBeTruthy();
  });

  it("a refusal closes it and says why the session wasn't deleted", async () => {
    stub(preview({ refusal: "run_in_progress" }));
    const onClose = vi.fn();
    render(<DeleteSessionDialog sessionId="s3" sessionNumber={3} onClose={onClose} />);
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(toast.mock.calls[0][0]).toBe("The study is being analysed. Try again when the analysis has finished.");
    expect(toast.mock.calls[0][3]).toEqual({ title: "Session 3 wasn’t deleted" });
    expect(posted).toEqual([]);
  });

  it("a delete the serve refuses says the reason its answer named", async () => {
    vi.stubGlobal("fetch", vi.fn((url: string) => {
      if (url.endsWith("/deletion")) return Promise.resolve({ ok: true, json: async () => preview() });
      return Promise.resolve({ ok: false, status: 409, json: async () => ({ detail: "files_changed" }) });
    }));
    const onClose = vi.fn();
    render(<DeleteSessionDialog sessionId="s3" sessionNumber={3} onClose={onClose} />);
    fireEvent.click(await screen.findByTestId("bn-delete-session-confirm"));
    await waitFor(() => expect(toast).toHaveBeenCalled());
    expect(toast.mock.calls[0][0]).toMatch(/^Its files changed since you were asked, so nothing was moved/);
    expect(toast.mock.calls[0][3]).toEqual({ title: "Session 3 wasn’t deleted" });
  });

  it("an answer that names no reason falls back to the one line", async () => {
    vi.stubGlobal("fetch", vi.fn((url: string) => {
      if (url.endsWith("/deletion")) return Promise.resolve({ ok: true, json: async () => preview() });
      return Promise.resolve({ ok: false, status: 502, json: async () => { throw new Error("not json"); } });
    }));
    render(<DeleteSessionDialog sessionId="s3" sessionNumber={3} onClose={() => {}} />);
    fireEvent.click(await screen.findByTestId("bn-delete-session-confirm"));
    await waitFor(() => expect(toast).toHaveBeenCalled());
    expect(toast.mock.calls[0][0]).toBe("Session 3 wasn’t deleted. Nothing was changed.");
    expect(toast.mock.calls[0][3]).toBeUndefined();
  });
});
