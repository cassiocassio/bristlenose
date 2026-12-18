import { resetNativePicker } from "../utils/speakerPicking";
import { describe, it, expect, vi, beforeAll, beforeEach, afterEach } from "vitest";
import {
  act,
  render as rtlRender,
  screen,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { SessionsTable } from "./SessionsTable";
import { resetConditionStore, startConditionPolling, stopConditionPolling } from "../contexts/ConditionStore";
import { SENTIMENT_ORDER } from "../utils/sentimentOrder";
import { _resetEmbeddedCache } from "../utils/embedded";
import { _resetExportCache } from "../utils/exportData";
import { getUndoState, redo, resetUndoStore, undo } from "../contexts/UndoStore";
import { resetSpeakerNameQueue } from "../utils/speakerNames";
import { loadTapestryView, resetTapestryViews } from "../utils/tapestryScale";
import { resetSignalWorkingStore, setSignalWorkingOpen } from "../contexts/SignalWorkingStore";

// SessionsTable uses useNavigate (journey deep-links) — provide a Router.
const render = (ui: Parameters<typeof rtlRender>[0]) =>
  rtlRender(ui, { wrapper: MemoryRouter });

// ---------------------------------------------------------------------------
// Mock data
// ---------------------------------------------------------------------------

const sessionsResponse = {
  sessions: [
    {
      session_id: "s1",
      session_number: 1,
      session_date: "2026-02-15",
      duration_seconds: 1800,
      has_media: false,
      has_video: false,
      thumbnail_url: null,
      speakers: [
        { speaker_code: "m1", name: "Sarah", role: "researcher" },
        { speaker_code: "p1", name: "Alice", role: "participant" },
      ],
      journey_labels: [],
      journey: [],
      sentiment_counts: {},
      source_files: [],
    },
    {
      session_id: "s2",
      session_number: 2,
      session_date: "2026-02-16",
      duration_seconds: 2400,
      has_media: false,
      has_video: false,
      thumbnail_url: null,
      speakers: [
        { speaker_code: "m1", name: "Sarah", role: "researcher" },
        { speaker_code: "p2", name: "Bob", role: "participant" },
      ],
      journey_labels: [],
      journey: [],
      sentiment_counts: {},
      source_files: [],
    },
  ],
  moderator_names: ["Sarah"],
  observer_names: [],
  source_folder_uri: "",
};

const peopleResponse: Record<string, { full_name: string; short_name: string; role: string }> = {
  m1: { full_name: "Sarah Chen", short_name: "Sarah", role: "UX Researcher" },
  p1: { full_name: "Alice Johnson", short_name: "Alice", role: "Product Manager" },
  p2: { full_name: "Bob", short_name: "Bob", role: "" },
};

// ---------------------------------------------------------------------------
// Fetch mock
// ---------------------------------------------------------------------------

function mockFetchResponses() {
  (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation(
    (url: string) => {
      if (url.includes("/sessions")) {
        return Promise.resolve({
          ok: true,
          json: async () => sessionsResponse,
        });
      }
      if (url.includes("/people")) {
        return Promise.resolve({
          ok: true,
          json: async () => peopleResponse,
        });
      }
      return Promise.resolve({ ok: false, status: 404, json: async () => ({}) });
    },
  );
}

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn());
  // Module-level: an entry from one test must not be undone by the next.
  resetUndoStore();
  resetSpeakerNameQueue();
});

// ---------------------------------------------------------------------------
// Rendering tests
// ---------------------------------------------------------------------------

describe("SessionsTable", () => {
  it("renders session rows", async () => {
    mockFetchResponses();
    render(<SessionsTable projectId="1" />);
    expect(await screen.findByText("#1")).toBeTruthy();
    expect(screen.getByText("#2")).toBeTruthy();
  });

  it("a failed read says so in the lens's words, with Retry, never the wire (R86)", async () => {
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => {});
    try {
      (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation(() =>
        Promise.resolve({ ok: false, status: 500, statusText: "Internal Server Error", json: async () => ({}) }),
      );
      render(<SessionsTable projectId="1" />);
      expect(
        await screen.findByText("This lens couldn’t be shown. Try again, or choose another lens."),
      ).toBeTruthy();
      expect(screen.getByRole("button", { name: "Retry" })).toBeTruthy();
      expect(screen.queryByText(/500|\/sessions|Failed to load/)).toBeNull();
      expect(consoleError).toHaveBeenCalled();
    } finally {
      consoleError.mockRestore();
    }
  });

  it("clears a failed read once the next one answers", async () => {
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => {});
    try {
      (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation(() =>
        Promise.resolve({ ok: false, status: 500, statusText: "busy", json: async () => ({}) }),
      );
      const { rerender } = render(<SessionsTable projectId="1" refreshKey={0} />);
      await screen.findByRole("button", { name: "Retry" });
      mockFetchResponses();
      rerender(<SessionsTable projectId="1" refreshKey={1} />);
      expect(await screen.findByText("#1")).toBeTruthy();
      expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
    } finally {
      consoleError.mockRestore();
    }
  });

  it("keeps the drawn table when a later refetch fails, and logs it (R86 wave 6)", async () => {
    // One failed background refetch (after a run, a speaker write) replaced a good
    // table with the lens's error notice. The table stays; the console says why.
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => {});
    try {
      mockFetchResponses();
      const { rerender } = render(<SessionsTable projectId="1" refreshKey={0} />);
      expect(await screen.findByText("#1")).toBeTruthy();
      (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation(() =>
        Promise.resolve({ ok: false, status: 500, statusText: "busy", json: async () => ({}) }),
      );
      rerender(<SessionsTable projectId="1" refreshKey={1} />);
      await waitFor(() =>
        expect(consoleError).toHaveBeenCalledWith("Sessions read failed:", expect.anything()),
      );
      expect(screen.getByText("#1")).toBeTruthy();
      expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
    } finally {
      consoleError.mockRestore();
    }
  });

  it("renders durations as spans, never as clock times", async () => {
    // The defect this pins: the Duration column used to render MM:SS, so a
    // 30-minute session read "30:00" in a row that also carries a date and a
    // start time — a time of day at a glance. s1 is 1800s, s2 is 2400s.
    mockFetchResponses();
    render(<SessionsTable projectId="1" />);
    expect(await screen.findByText("30m")).toBeTruthy();
    expect(screen.getByText("40m")).toBeTruthy();
    // The invariant, not just the two examples: no duration cell may contain
    // a colon. Anchored on the cell class so a timecode elsewhere on the page
    // (quote positions legitimately use MM:SS) can never satisfy this.
    for (const cell of document.querySelectorAll(".bn-cell-duration")) {
      expect(cell.textContent).not.toContain(":");
    }
  });

  it("renders code-only badges (no name in badge)", async () => {
    mockFetchResponses();
    const { container } = render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    const badgeCodes = container.querySelectorAll(".bn-speaker-badge-code");
    expect(badgeCodes.length).toBeGreaterThanOrEqual(2);
    // Badge should not contain the name span — name is separate
    const badgeNames = container.querySelectorAll(
      ".bn-speaker-badge--split .bn-speaker-badge-name",
    );
    expect(badgeNames.length).toBe(0);
  });

  it("renders editable name text beside badges", async () => {
    mockFetchResponses();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    expect(screen.getByTestId("bn-name-p1")).toBeTruthy();
    expect(screen.getByTestId("bn-name-p1").textContent).toBe("Alice");
  });

  it("renders pencil buttons for each speaker", async () => {
    mockFetchResponses();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    expect(screen.getByTestId("bn-name-pencil-p1")).toBeTruthy();
    // m1 appears in both sessions
    expect(screen.getAllByTestId("bn-name-pencil-m1").length).toBe(2);
  });

  it("shows full_name as title when it differs from short_name", async () => {
    mockFetchResponses();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    // Alice Johnson (full) != Alice (short) → title should show full name
    const nameWrapper = screen.getByTestId("bn-name-p1").parentElement;
    expect(nameWrapper?.getAttribute("title")).toBe("Alice Johnson");
  });

  it("does not show title when full_name equals short_name", async () => {
    mockFetchResponses();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    // Bob (full) == Bob (short) → no title
    const nameWrapper = screen.getByTestId("bn-name-p2").parentElement;
    expect(nameWrapper?.getAttribute("title")).toBeNull();
  });
});

// ---------------------------------------------------------------------------
// Editing tests
// ---------------------------------------------------------------------------

describe("SessionsTable during a first analysis", () => {
  // docs/design-progressive-lenses.md §2: three row states, by markup.
  const fileRow = (id: string, n: number, state: string, name: string) => ({
    session_id: id,
    session_number: n,
    session_date: "2026-02-15",
    duration_seconds: 600,
    has_media: true,
    has_video: true,
    thumbnail_url: null,
    speakers: [],
    journey_labels: [],
    journey: [],
    sentiment_counts: {},
    source_files: [{ path: name, file_type: "", filename: name }],
    state,
  });

  beforeEach(() => {
    const progressive = {
      ...sessionsResponse,
      sessions: [
        sessionsResponse.sessions[0],
        fileRow("s2", 2, "processing", "two.mov"),
        fileRow("s3", 3, "waiting", "three.mov"),
        fileRow("s4", 4, "waiting", "four.mov"),
      ],
    };
    (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation((url: string) =>
      Promise.resolve(
        url.includes("/sessions")
          ? { ok: true, json: async () => progressive }
          : url.includes("/people")
            ? { ok: true, json: async () => peopleResponse }
            : { ok: false, status: 404, json: async () => ({}) },
      ),
    );
  });

  it("only a readable row is a destination", async () => {
    const { container } = render(<SessionsTable projectId="1" />);
    await screen.findByText("#4");
    const rows = [...container.querySelectorAll('[role="row"]')].slice(1);
    expect(rows.map((r) => r.getAttribute("data-session"))).toEqual(["s1", null, null, null]);
    expect(rows.map((r) => r.getAttribute("aria-disabled"))).toEqual([null, "true", "true", "true"]);
    expect(screen.getByText("#1").closest("a")).not.toBeNull();
    expect(screen.getByText("#2").closest("a")).toBeNull();
  });

  it("shimmers exactly one element: the filename of the session being processed", async () => {
    const { container } = render(<SessionsTable projectId="1" />);
    await screen.findByText("#4");
    const shimmering = container.querySelectorAll(".bn-thinking-shimmer");
    expect(shimmering).toHaveLength(1);
    expect(shimmering[0].textContent).toBe("two.mov");
    expect(shimmering[0].closest('[role="row"]')?.querySelector("span")?.textContent).toBe("#2");
  });

  it("shows what ingest knew on a waiting row, and nothing it did not", async () => {
    const { container } = render(<SessionsTable projectId="1" />);
    await screen.findByText("#4");
    const waiting = container.querySelectorAll('[role="row"]')[3];
    expect(waiting.textContent).toContain("three.mov");
    expect(waiting.querySelector(".bn-cell-thumb")?.childElementCount).toBe(0);
    expect(waiting.querySelector(".bn-cell-speakers")?.childElementCount).toBe(0);
    expect(waiting.querySelector("a")).toBeNull();
  });
});

describe("SessionsTable row click", () => {
  function Where() {
    return <output data-testid="where">{useLocation().pathname}</output>;
  }
  const renderWithProbe = () =>
    rtlRender(
      <MemoryRouter initialEntries={["/report/sessions"]}>
        <SessionsTable projectId="1" />
        <Where />
      </MemoryRouter>,
    );
  const row = (n: number) => screen.getByText(`#${n}`).closest('[role="row"]') as HTMLElement;

  it("a click anywhere on a row opens that session's transcript", async () => {
    mockFetchResponses();
    renderWithProbe();
    await screen.findByText("#2");
    fireEvent.click(row(2).querySelector(".bn-cell-duration")!);
    expect(screen.getByTestId("where").textContent).toBe("/report/sessions/s2");
  });

  it("a modifier-click on the row leaves it to the #N link's new tab", async () => {
    mockFetchResponses();
    renderWithProbe();
    await screen.findByText("#2");
    fireEvent.click(row(2).querySelector(".bn-cell-duration")!, { metaKey: true });
    expect(screen.getByTestId("where").textContent).toBe("/report/sessions");
  });

  it("a control inside the row keeps its own click", async () => {
    mockFetchResponses();
    renderWithProbe();
    await screen.findByText("#1");
    fireEvent.click(screen.getByTestId("bn-name-pencil-p1"));
    fireEvent.click(screen.getByTestId("bn-name-p1").parentElement!);
    expect(screen.getByTestId("where").textContent).toBe("/report/sessions");
  });
});

describe("SessionsTable name editing", () => {
  it("enters edit mode on pencil click", async () => {
    mockFetchResponses();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    const pencil = screen.getByTestId("bn-name-pencil-p1");
    fireEvent.click(pencil);
    const nameEl = screen.getByTestId("bn-name-p1");
    expect(nameEl.getAttribute("contenteditable")).toBe("true");
  });

  it("hides pencil during editing and restores it after commit", async () => {
    mockFetchResponses();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");

    // Pencil visible before editing
    expect(screen.getByTestId("bn-name-pencil-p1")).toBeTruthy();

    // Enter edit mode
    fireEvent.click(screen.getByTestId("bn-name-pencil-p1"));

    // Pencil gone during editing
    expect(screen.queryByTestId("bn-name-pencil-p1")).toBeNull();

    // Commit
    const nameEl = screen.getByTestId("bn-name-p1");
    nameEl.textContent = "Alicia";
    fireEvent.keyDown(nameEl, { key: "Enter" });

    // Pencil restored
    await waitFor(() => {
      expect(screen.getByTestId("bn-name-pencil-p1")).toBeTruthy();
    });
  });

  it("a click on the name opens the picker; the pencil is what edits in place", async () => {
    // Changed 4 Oct 2026 (design-people.md § UX iteration 3): the name and its
    // badge ask "who is this?" — the picker — and spelling fixes stay with the
    // pencil.
    mockFetchResponses();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    const nameEl = screen.getByTestId("bn-name-p1");
    fireEvent.click(nameEl.parentElement!);
    expect(nameEl.getAttribute("contenteditable")).not.toBe("true");
    // The picker is loaded on first open, so it arrives a tick after the click.
    await waitFor(() => expect(document.querySelector(".bn-person-picker")).not.toBeNull());
  });

  it("commits on Enter and updates display", async () => {
    mockFetchResponses();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");

    // Enter edit mode
    fireEvent.click(screen.getByTestId("bn-name-pencil-p1"));
    const nameEl = screen.getByTestId("bn-name-p1");

    // Simulate typing a new name
    nameEl.textContent = "Alicia";
    fireEvent.keyDown(nameEl, { key: "Enter" });

    // Name should be updated optimistically
    await waitFor(() => {
      expect(screen.getByTestId("bn-name-p1").textContent).toBe("Alicia");
    });

    // A participant is named through /people (written through to
    // people.yaml), then the slot says yes on the per-session route.
    const putCalls = () =>
      (globalThis.fetch as ReturnType<typeof vi.fn>).mock.calls.filter(
        (call: unknown[]) => (call[1] as { method?: string } | undefined)?.method === "PUT",
      );
    await waitFor(() => expect(putCalls().length).toBe(2));
    expect(putCalls()[0][0]).toMatch(/\/people$/);
    expect(JSON.parse((putCalls()[0][1] as { body: string }).body).p1.short_name).toBe("Alicia");
    expect(putCalls()[1][0]).toMatch(/\/sessions\/s1\/speakers\/p1$/);
    expect(JSON.parse((putCalls()[1][1] as { body: string }).body)).toEqual({ confirmed: true });
  });

  it("cancels on Escape without changing name", async () => {
    mockFetchResponses();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");

    fireEvent.click(screen.getByTestId("bn-name-pencil-p1"));
    const nameEl = screen.getByTestId("bn-name-p1");

    // Type something but then Escape
    nameEl.textContent = "Changed";
    fireEvent.keyDown(nameEl, { key: "Escape" });

    // Should revert — no PUT fired
    await waitFor(() => {
      expect(nameEl.getAttribute("contenteditable")).not.toBe("true");
    });
    // No PUT calls
    const putCalls = (globalThis.fetch as ReturnType<typeof vi.fn>).mock.calls.filter(
      (call: unknown[]) => {
        const opts = call[1] as { method?: string } | undefined;
        return opts?.method === "PUT";
      },
    );
    expect(putCalls.length).toBe(0);
  });

  it("commits on blur", async () => {
    mockFetchResponses();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");

    fireEvent.click(screen.getByTestId("bn-name-pencil-p1"));
    const nameEl = screen.getByTestId("bn-name-p1");

    nameEl.textContent = "Ali";
    fireEvent.blur(nameEl);

    await waitFor(() => {
      expect(screen.getByTestId("bn-name-p1").textContent).toBe("Ali");
    });
  });

  it("m1 appears in both sessions", async () => {
    mockFetchResponses();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");

    // m1 (Sarah) appears in session 1 and session 2
    const m1Names = screen.getAllByTestId("bn-name-m1");
    expect(m1Names.length).toBe(2);
    expect(m1Names[0].textContent).toBe("Sarah");
    expect(m1Names[1].textContent).toBe("Sarah");
  });

  it("renders moderator header", async () => {
    mockFetchResponses();
    render(<SessionsTable projectId="1" />);
    expect(await screen.findByText("Moderated by Sarah")).toBeTruthy();
  });
});

// ---------------------------------------------------------------------------
// Folder proxy (Interviews header) — reveal-in-Finder vs copy-path fork
// ---------------------------------------------------------------------------

describe("SessionsTable folder proxy", () => {
  const FOLDER_URI = "file:///Users/x/Interviews";

  function mockFetchWithFolder() {
    (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation(
      (url: string) => {
        if (url.includes("/sessions")) {
          return Promise.resolve({
            ok: true,
            json: async () => ({ ...sessionsResponse, source_folder_uri: FOLDER_URI }),
          });
        }
        if (url.includes("/people")) {
          return Promise.resolve({ ok: true, json: async () => peopleResponse });
        }
        return Promise.resolve({ ok: false, status: 404, json: async () => ({}) });
      },
    );
  }

  afterEach(() => {
    delete (window as unknown as Record<string, unknown>).__BRISTLENOSE_EMBEDDED__;
    delete (window as unknown as Record<string, unknown>).webkit;
    _resetEmbeddedCache();
  });

  it("copies the folder path to the clipboard in the browser", async () => {
    _resetEmbeddedCache(); // ensure not embedded
    const writeText = vi.fn();
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });
    mockFetchWithFolder();
    const { container } = render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");

    const link = container.querySelector(".bn-interviews-link") as HTMLElement;
    expect(link).toBeTruthy();
    fireEvent.click(link);

    expect(writeText).toHaveBeenCalledWith(FOLDER_URI);
  });

  it("reveals the folder in Finder via the native bridge when embedded", async () => {
    (window as unknown as Record<string, unknown>).__BRISTLENOSE_EMBEDDED__ = true;
    _resetEmbeddedCache();
    const postMessage = vi.fn();
    (window as unknown as Record<string, unknown>).webkit = {
      messageHandlers: { navigation: { postMessage } },
    };
    const writeText = vi.fn();
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });
    mockFetchWithFolder();
    const { container } = render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");

    const link = container.querySelector(".bn-interviews-link") as HTMLElement;
    fireEvent.click(link);

    expect(postMessage).toHaveBeenCalledWith({
      type: "project-action",
      action: "reveal-in-finder",
      data: { uri: FOLDER_URI },
    });
    expect(writeText).not.toHaveBeenCalled();
  });
});

// ---------------------------------------------------------------------------
// Export mode (offline leave-behind) — read-only
// ---------------------------------------------------------------------------

describe("SessionsTable in export mode", () => {
  beforeEach(() => {
    // Export mode has no server: apiGet resolves reads from the embedded blob
    // and throws on a miss, so both endpoints the table fetches must be here.
    (window as unknown as Record<string, unknown>).BRISTLENOSE_EXPORT = {
      version: 1,
      exported_at: "2026-08-15T00:00:00Z",
      health: {},
      endpoints: { "/sessions": sessionsResponse, "/people": peopleResponse },
    };
    _resetExportCache();
  });

  afterEach(() => {
    delete (window as unknown as Record<string, unknown>).BRISTLENOSE_EXPORT;
    _resetExportCache();
  });

  it("does not render the name pencil (removed, not left dead)", async () => {
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");

    // Positive assertion first: without it, this test would also pass if the
    // table failed to render at all — and "nothing rendered" is exactly the
    // failure a queryBy(...).toBeNull() assertion cannot distinguish.
    expect(screen.getByTestId("bn-name-p1").textContent).toBe("Alice");

    expect(screen.queryByTestId("bn-name-pencil-p1")).toBeNull();
    expect(screen.queryByTestId("bn-name-pencil-m1")).toBeNull();
  });

  it("does not enter edit mode when the name text is clicked", async () => {
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");

    const nameEl = screen.getByTestId("bn-name-p1");
    fireEvent.click(nameEl.parentElement!);

    expect(nameEl.getAttribute("contenteditable")).not.toBe("true");
  });
});

// ---------------------------------------------------------------------------
// Degraded reads and assistive-tech exposure
// ---------------------------------------------------------------------------

describe("SessionsTable when /people fails", () => {
  it("still renders speaker names from /sessions, and says so", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation(
      (url: string) => {
        if (url.includes("/people")) {
          return Promise.resolve({ ok: false, status: 500, json: async () => ({}) });
        }
        return Promise.resolve({ ok: true, json: async () => sessionsResponse });
      },
    );

    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");

    // The outcome that matters: a failed /people is a degraded read, not a
    // blank table. /sessions already carries a server-resolved display name,
    // so the names must survive it.
    expect(screen.getByTestId("bn-name-p1").textContent).toBe("Alice");
    // getAll, not get: m1 appears in both sessions and the test id is keyed by
    // speaker code, so two rows carry the same one. That duplication is the
    // per-session/global code split showing through into the DOM.
    const moderators = screen.getAllByTestId("bn-name-m1");
    expect(moderators).toHaveLength(2);
    moderators.forEach((el) => expect(el.textContent).toBe("Sarah"));

    // And it must not be silent. Before this, an empty catch made a broken
    // fetch indistinguishable from speakers who genuinely have no names.
    await waitFor(() => expect(warn).toHaveBeenCalled());
    warn.mockRestore();
  });
});

describe("SessionsTable speaker names and assistive tech", () => {
  beforeEach(mockFetchResponses);

  it("does not hide the narrow-width short name from assistive tech", async () => {
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");

    // Between 750px and 480px container width the CSS ladder hides
    // .bn-speaker-name-full and shows .bn-speaker-name-short. While the short
    // span carried aria-hidden, that band exposed NO speaker name at all — a
    // screen reader heard the badge code and nothing else.
    //
    // Honest about what this can and can't prove: jsdom applies no container
    // queries, so this pins the attribute rather than the announcement. The
    // announcement itself needs a real engine (axe-core in the e2e layer),
    // which does not exist yet. It still fails if the aria-hidden returns.
    const shortNames = document.querySelectorAll(".bn-speaker-name-short");
    expect(shortNames.length).toBeGreaterThan(0);
    shortNames.forEach((el) => {
      expect(el.getAttribute("aria-hidden")).toBeNull();
    });
  });
});

// ---------------------------------------------------------------------------
// Moderators are named per session
// ---------------------------------------------------------------------------
//
// Moderator codes restart in every session, so two sessions' `m1` are two
// people, and /people — keyed by code — holds only one of their names. The
// table must show each session's own (from /sessions), open one editor at a
// time, and rename one session's moderator without touching the other.

const twoModerators = {
  ...sessionsResponse,
  sessions: [
    {
      ...sessionsResponse.sessions[0],
      speakers: [
        { speaker_code: "m1", name: "Martin", role: "researcher", person: "id-martin" },
        { speaker_code: "p1", name: "Alice", role: "participant" },
      ],
    },
    {
      ...sessionsResponse.sessions[1],
      speakers: [
        { speaker_code: "m1", name: "Jo", role: "researcher", person: "id-jo" },
        { speaker_code: "p2", name: "Bob", role: "participant" },
      ],
    },
  ],
  moderator_names: ["Martin", "Jo"],
};

function mockTwoModerators() {
  (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation(
    (url: string) => {
      if (url.includes("/sessions")) {
        return Promise.resolve({ ok: true, json: async () => twoModerators });
      }
      if (url.includes("/people")) {
        // What the server sends: one m1, whichever session's came last.
        return Promise.resolve({
          ok: true,
          json: async () => ({ ...peopleResponse, m1: { full_name: "Jo Lee", short_name: "Jo", role: "" } }),
        });
      }
      return Promise.resolve({ ok: false, status: 404, json: async () => ({}) });
    },
  );
}

function putCalls(): Array<{ url: string; body: unknown }> {
  return (globalThis.fetch as ReturnType<typeof vi.fn>).mock.calls
    .filter((call: unknown[]) => (call[1] as { method?: string } | undefined)?.method === "PUT")
    .map((call: unknown[]) => ({
      url: call[0] as string,
      body: JSON.parse((call[1] as { body: string }).body),
    }));
}

// Route C Phase 1: the server shows each moderator under the identity's code
// (session 2's reads m2) and reports the transcript's own token as slot_code.
const identityCodes = {
  ...twoModerators,
  sessions: [
    {
      ...twoModerators.sessions[0],
      speakers: [
        { speaker_code: "m1", slot_code: "m1", name: "Martin", role: "researcher", person: "id-martin" },
        { speaker_code: "p1", slot_code: "p1", name: "Alice", role: "participant" },
      ],
    },
    {
      ...twoModerators.sessions[1],
      speakers: [
        { speaker_code: "m2", slot_code: "m1", name: "Jo", role: "researcher", person: "id-jo" },
        { speaker_code: "p2", slot_code: "p2", name: "Bob", role: "participant" },
      ],
    },
  ],
};

describe("SessionsTable addresses a slot by its slot code", () => {
  it("writes to the slot, not to the identity code the badge shows, and undo follows", async () => {
    (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation((url: string) =>
      Promise.resolve(
        url.includes("/sessions")
          ? { ok: true, json: async () => identityCodes }
          : url.includes("/people")
            ? { ok: true, json: async () => peopleResponse }
            : { ok: false, status: 404, json: async () => ({}) },
      ),
    );
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    fireEvent.click(screen.getByTestId("bn-name-pencil-m2"));
    const editing = screen.getByTestId("bn-name-m2");
    editing.textContent = "Joanna";
    fireEvent.keyDown(editing, { key: "Enter" });

    // A pick can renumber identities, so m2 is never an address: the slot is.
    await waitFor(() => expect(putCalls()).toHaveLength(1));
    expect(putCalls()[0].url).toMatch(/\/sessions\/s2\/speakers\/m1$/);

    await act(async () => {
      await undo();
    });
    await waitFor(() => expect(putCalls()).toHaveLength(2));
    expect(putCalls()[1].url).toMatch(/\/sessions\/s2\/speakers\/m1$/);
    expect(screen.getByTestId("bn-name-m2").textContent).toBe("Jo");
  });
});

describe("SessionsTable moderators are named per session", () => {
  it("shows each session's own moderator, not /people's single m1", async () => {
    mockTwoModerators();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    await waitFor(() => {
      const [s1, s2] = screen.getAllByTestId("bn-name-m1");
      expect(s1.textContent).toBe("Martin");
      expect(s2.textContent).toBe("Jo");
    });
  });

  it("opens one editor, in the session clicked", async () => {
    mockTwoModerators();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    fireEvent.click(screen.getAllByTestId("bn-name-pencil-m1")[1]);
    const [s1, s2] = screen.getAllByTestId("bn-name-m1");
    expect(s2.getAttribute("contenteditable")).toBe("true");
    expect(s1.getAttribute("contenteditable")).not.toBe("true");
  });

  it("renames one session's moderator with one per-session PUT", async () => {
    mockTwoModerators();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    fireEvent.click(screen.getAllByTestId("bn-name-pencil-m1")[1]);
    const editing = screen.getAllByTestId("bn-name-m1")[1];
    editing.textContent = "Joanna";
    fireEvent.keyDown(editing, { key: "Enter" });

    await waitFor(() => {
      const [s1, s2] = screen.getAllByTestId("bn-name-m1");
      expect(s2.textContent).toBe("Joanna");
      expect(s1.textContent).toBe("Martin");
    });
    // The wire, not just the render: exactly one write, to this session,
    // carrying the slot's whole state (what an undo puts back). This fixture
    // predates /sessions reporting full_name, so none is sent — the stored
    // one is left alone rather than blanked.
    await waitFor(() => expect(putCalls()).toHaveLength(1));
    const puts = putCalls();
    expect(puts[0].url).toMatch(/\/sessions\/s2\/speakers\/m1$/);
    expect(puts[0].body).toEqual({ person: "id-jo", short_name: "Joanna", confirmed: true, kind: "moderator" });
  });

  it("Edit ▸ Undo puts the session's moderator back, name and flag", async () => {
    mockTwoModerators();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    fireEvent.click(screen.getAllByTestId("bn-name-pencil-m1")[1]);
    const editing = screen.getAllByTestId("bn-name-m1")[1];
    editing.textContent = "Joanna";
    fireEvent.keyDown(editing, { key: "Enter" });
    await waitFor(() => expect(putCalls()).toHaveLength(1));
    expect(getUndoState().undoAction).toBe("renameModerator");

    await act(async () => {
      await undo();
    });
    expect(screen.getAllByTestId("bn-name-m1").map((n) => n.textContent)).toEqual(["Martin", "Jo"]);
    expect(putCalls()[1].url).toMatch(/\/sessions\/s2\/speakers\/m1$/);
    // The fixture's slot carries no flag, which the grid reads as confirmed.
    expect(putCalls()[1].body).toEqual({ person: "id-jo", short_name: "Jo", confirmed: true, kind: "moderator" });

    await act(async () => {
      await redo();
    });
    expect(screen.getAllByTestId("bn-name-m1")[1].textContent).toBe("Joanna");
  });

  it("still renames a participant through /people", async () => {
    mockTwoModerators();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    fireEvent.click(screen.getByTestId("bn-name-pencil-p1"));
    const nameEl = screen.getByTestId("bn-name-p1");
    nameEl.textContent = "Alicia";
    fireEvent.keyDown(nameEl, { key: "Enter" });
    await waitFor(() => expect(putCalls()).toHaveLength(2));
    const [put] = putCalls();
    expect(put.url).toMatch(/\/people$/);
    expect((put.body as Record<string, { short_name: string }>).p1.short_name).toBe("Alicia");
  });
});

// The grid draws a rename at once and writes after. A write that failed toasted
// but left the new name on screen, so the grid showed a name the server never
// took (20 Oct 2026).
describe("SessionsTable — a rename that fails", () => {
  function mockFailing(fail: { put?: boolean; people?: () => boolean }) {
    (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation(
      (url: string, opts?: { method?: string }) => {
        if (opts?.method === "PUT" && fail.put) {
          return Promise.resolve({ ok: false, status: 500, json: async () => ({}) });
        }
        if (url.includes("/sessions")) return Promise.resolve({ ok: true, json: async () => twoModerators });
        if (url.includes("/people")) {
          return fail.people?.()
            ? Promise.resolve({ ok: false, status: 500, json: async () => ({}) })
            : Promise.resolve({ ok: true, json: async () => peopleResponse });
        }
        return Promise.resolve({ ok: false, status: 404, json: async () => ({}) });
      },
    );
  }

  it("puts a moderator's name back when the write is refused, and says so", async () => {
    mockFailing({ put: true });
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    fireEvent.click(screen.getAllByTestId("bn-name-pencil-m1")[1]);
    const editing = screen.getAllByTestId("bn-name-m1")[1];
    editing.textContent = "Joanna";
    fireEvent.keyDown(editing, { key: "Enter" });
    expect(screen.getAllByTestId("bn-name-m1")[1].textContent).toBe("Joanna");

    expect(await screen.findByText("Couldn’t save your change.")).toBeTruthy();
    await waitFor(() =>
      expect(screen.getAllByTestId("bn-name-m1").map((n) => n.textContent)).toEqual(["Martin", "Jo"]),
    );
  });

  it("puts a participant's name back when /people can't be read", async () => {
    let failing = false;
    mockFailing({ people: () => failing });
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    failing = true;
    fireEvent.click(screen.getByTestId("bn-name-pencil-p1"));
    const nameEl = screen.getByTestId("bn-name-p1");
    nameEl.textContent = "Alicia";
    fireEvent.keyDown(nameEl, { key: "Enter" });
    expect(screen.getByTestId("bn-name-p1").textContent).toBe("Alicia");

    await waitFor(() => expect(screen.getByTestId("bn-name-p1").textContent).toBe("Alice"));
    expect(putCalls()).toHaveLength(0);
  });
});

// ---------------------------------------------------------------------------
// Person picker — who is this speaker? (design-people.md § UX iteration 3)
// ---------------------------------------------------------------------------

describe("SessionsTable person picker", () => {
  // The native pick path lazy-loads the picker bridge on first use. On a cold CI
  // runner that first load can outlast waitFor's 1 s, so the first native-pick
  // test failed there while passing locally (5 Oct 2026). Load it once up front,
  // so each test measures the handler, not the module transform.
  beforeAll(async () => {
    await import("../utils/personPickerBridge");
  });

  // s1's moderator is a pipeline guess; s2's was confirmed by a person.
  const pickerSessions = {
    ...sessionsResponse,
    sessions: [
      {
        ...sessionsResponse.sessions[0],
        speakers: [
          { speaker_code: "m1", name: "Sarah", role: "researcher", name_confirmed: false, person: "id-sarah" },
          { speaker_code: "p1", name: "Alice", role: "participant", name_confirmed: true },
        ],
      },
      {
        ...sessionsResponse.sessions[1],
        speakers: [
          { speaker_code: "m1", name: "Kerri", role: "researcher", name_confirmed: true, person: "id-kerri" },
          { speaker_code: "p2", name: "Bob", role: "participant", name_confirmed: true },
        ],
      },
    ],
  };

  // A server that remembers what was written: a pick re-reads /sessions
  // (codes may renumber), so a frozen fixture would undo every pick.
  function mockPicker() {
    const server = structuredClone(pickerSessions) as typeof pickerSessions;
    (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation(
      (url: string, init?: RequestInit) => {
        const slot = /\/sessions\/([^/]+)\/speakers\/([^/]+)$/.exec(url);
        if (slot && init?.method === "PUT") {
          const body = JSON.parse(init.body as string) as Record<string, unknown>;
          const sp = server.sessions
            .find((sess) => sess.session_id === slot[1])
            ?.speakers.find((x) => x.speaker_code === slot[2]) as Record<string, unknown> | undefined;
          if (sp && body.clear) Object.assign(sp, { person: "", name: "", name_confirmed: false });
          else if (sp) {
            const holder = server.sessions.flatMap((x) => x.speakers)
              .find((x) => (x as Record<string, unknown>).person === body.person) as Record<string, unknown> | undefined;
            const name = (body.short_name ?? body.full_name ?? holder?.name ?? sp.name) as string;
            Object.assign(sp, { person: body.person ?? sp.person, name, name_confirmed: body.confirmed ?? true });
          }
          return Promise.resolve({ ok: true, json: async () => ({ status: "ok" }) });
        }
        if (url.includes("/sessions") && !url.includes("/speakers/")) {
          return Promise.resolve({ ok: true, json: async () => structuredClone(server) });
        }
        if (url.includes("/people")) {
          return Promise.resolve({ ok: true, json: async () => peopleResponse });
        }
        return Promise.resolve({ ok: true, json: async () => ({ status: "ok" }) });
      },
    );
  }

  // The picker is loaded on first open, so it arrives a tick after the click.
  const pickerMenu = () =>
    waitFor(() => {
      const el = document.querySelector<HTMLElement>(".bn-person-picker");
      if (!el) throw new Error("picker not open yet");
      return el;
    });

  function puts(): { url: string; body: unknown }[] {
    return (globalThis.fetch as ReturnType<typeof vi.fn>).mock.calls
      .filter(([, init]) => (init as RequestInit | undefined)?.method === "PUT")
      .map(([url, init]) => ({ url: url as string, body: JSON.parse((init as RequestInit).body as string) }));
  }

  afterEach(() => {
    delete (window as unknown as Record<string, unknown>).__BRISTLENOSE_EMBEDDED__;
    delete (window as unknown as Record<string, unknown>).__BRISTLENOSE_NATIVE_PERSON_PICKER__;
    delete (window as unknown as Record<string, unknown>).webkit;
    _resetEmbeddedCache();
    resetNativePicker();
  });

  /** Open the Mac app's picker on one speaker, as a click in the app does,
   *  then send what native would answer. A reply nobody asked for is ignored. */
  async function nativeReply(index: number, choice: Record<string, unknown>, sessionId: string) {
    (window as unknown as Record<string, unknown>).__BRISTLENOSE_EMBEDDED__ = true;
    (window as unknown as Record<string, unknown>).__BRISTLENOSE_NATIVE_PERSON_PICKER__ = true;
    _resetEmbeddedCache();
    const postMessage = vi.fn();
    (window as unknown as Record<string, unknown>).webkit = { messageHandlers: { navigation: { postMessage } } };
    mockPicker();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    fireEvent.click(screen.getAllByTestId("bn-picker-trigger-m1")[index]);
    await waitFor(() => expect(postMessage.mock.calls.some(([m]) => m.type === "person-picker")).toBe(true));
    window.dispatchEvent(new CustomEvent("bn:menu-action", {
      detail: { action: "personPickerChoose", payload: { sessionId, code: "m1", choice } },
    }));
  }

  it("a native reply nobody asked for is ignored", async () => {
    mockPicker();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    window.dispatchEvent(new CustomEvent("bn:menu-action", {
      detail: { action: "personPickerChoose", payload: { sessionId: "s2", code: "m1", choice: { kind: "new", name: "Mike" } } },
    }));
    await new Promise((r) => setTimeout(r, 50));
    expect(puts()).toHaveLength(0);
  });

  it("draws a proposed name with the dotted ring and the grey name", async () => {
    mockPicker();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    const [s1Mod, s2Mod] = screen.getAllByTestId("bn-picker-trigger-m1");
    expect(s1Mod.classList.contains("bn-person-proposed")).toBe(true);
    expect(s2Mod.classList.contains("bn-person-proposed")).toBe(false);
    const [s1Name] = screen.getAllByTestId("bn-name-m1");
    expect(s1Name.classList.contains("proposed")).toBe(true);
    // The ring and the grey are visual; the badge says it in words too.
    expect(s1Mod.getAttribute("aria-label")).toMatch(/^m1, proposed name \S/);
    expect(s2Mod.getAttribute("aria-label")).toBeNull();
  });

  it("an exported report draws a proposed name plain, with no picker", async () => {
    (window as unknown as Record<string, unknown>).BRISTLENOSE_EXPORT = {
      version: 1,
      exported_at: "2026-10-04T00:00:00Z",
      health: {},
      endpoints: { "/sessions": pickerSessions, "/people": peopleResponse },
    };
    _resetExportCache();
    try {
      render(<SessionsTable projectId="1" />);
      await screen.findByText("#1");
      // The proposed name is there, just not drawn as proposed.
      expect(screen.getAllByTestId("bn-name-m1")[0].textContent).not.toBe("");
      expect(screen.queryByTestId("bn-picker-trigger-m1")).toBeNull();
      expect(document.querySelector(".bn-person-proposed")).toBeNull();
      expect(document.querySelector(".bn-speaker-editable-name.proposed")).toBeNull();
    } finally {
      delete (window as unknown as Record<string, unknown>).BRISTLENOSE_EXPORT;
      _resetExportCache();
    }
  });

  it("the badge opens the picker with every moderator name in the study", async () => {
    mockPicker();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    fireEvent.click(screen.getAllByTestId("bn-picker-trigger-m1")[0]);
    const picker = await pickerMenu();
    const names = Array.from(picker.querySelectorAll(".bn-speaker-badge-name")).map((n) => n.textContent);
    expect(names.slice(0, 2)).toEqual(["Sarah", "Kerri"]);
  });

  it("Enter on the proposed name confirms it, keeping the name", async () => {
    mockPicker();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    fireEvent.click(screen.getAllByTestId("bn-picker-trigger-m1")[0]);
    await pickerMenu();
    // The picker opens on the name as a field; Return on it unchanged is yes.
    fireEvent.keyDown(document.activeElement as HTMLElement, { key: "Enter" });
    await waitFor(() => expect(puts()).toHaveLength(1));
    expect(puts()[0].url).toContain("/sessions/s1/speakers/m1");
    expect(puts()[0].body).toEqual({ person: "id-sarah", short_name: "Sarah", confirmed: true, kind: "moderator" });
    expect(screen.getAllByTestId("bn-picker-trigger-m1")[0].classList.contains("bn-person-proposed")).toBe(false);
  });

  it("undoing a confirm returns the name to proposed", async () => {
    mockPicker();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    fireEvent.click(screen.getAllByTestId("bn-picker-trigger-m1")[0]);
    await pickerMenu();
    // The picker opens on the name as a field; Return on it unchanged is yes.
    fireEvent.keyDown(document.activeElement as HTMLElement, { key: "Enter" });
    await waitFor(() => expect(puts()).toHaveLength(1));
    expect(getUndoState().undoAction).toBe("confirmName");

    await act(async () => {
      await undo();
    });
    expect(puts()[1].url).toContain("/sessions/s1/speakers/m1");
    expect(puts()[1].body).toEqual({ person: "id-sarah", short_name: "Sarah", confirmed: false, kind: "moderator" });
    expect(screen.getAllByTestId("bn-picker-trigger-m1")[0].classList.contains("bn-person-proposed")).toBe(true);
    expect(screen.getAllByTestId("bn-name-m1")[0].textContent).toBe("Sarah");
  });

  it("'Moderated by' names the moderators the grid shows, and follows a rename", async () => {
    mockPicker(); // the payload's moderator_names says only "Sarah"
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    const header = () => document.querySelector(".bn-session-moderators")?.textContent;
    expect(header()).toBe("Moderated by Sarah and Kerri");
    fireEvent.click(screen.getAllByTestId("bn-picker-trigger-m1")[0]);
    const kerri = Array.from((await pickerMenu()).querySelectorAll<HTMLElement>(".export-dropdown-item"))[1];
    fireEvent.click(kerri);
    await waitFor(() => expect(header()).toBe("Moderated by Kerri"));
  });

  it("picking another moderator points this session's at them, by person (§J8)", async () => {
    mockPicker();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    fireEvent.click(screen.getAllByTestId("bn-picker-trigger-m1")[0]);
    const kerri = Array.from((await pickerMenu()).querySelectorAll<HTMLElement>(".export-dropdown-item"))[1];
    fireEvent.click(kerri);
    await waitFor(() => expect(puts()).toHaveLength(1));
    expect(puts()[0].url).toContain("/sessions/s1/speakers/m1");
    expect(puts()[0].body).toEqual({ person: "id-kerri", short_name: "Kerri", confirmed: true, kind: "moderator" });
    expect(screen.getAllByTestId("bn-name-m1").map((n) => n.textContent)).toEqual(["Kerri", "Kerri"]);
  });

  it("the pencil still edits the name in place", async () => {
    mockPicker();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    fireEvent.click(screen.getAllByTestId("bn-picker-trigger-m1")[0]);
    await pickerMenu();
    fireEvent.mouseDown(screen.getAllByTestId("bn-name-pencil-m1")[0]);
    fireEvent.click(screen.getAllByTestId("bn-name-pencil-m1")[0]);
    expect(document.querySelector(".bn-person-picker")).toBeNull();
  });

  it("in the Mac app the badge asks native for its picker instead", async () => {
    (window as unknown as Record<string, unknown>).__BRISTLENOSE_EMBEDDED__ = true;
    (window as unknown as Record<string, unknown>).__BRISTLENOSE_NATIVE_PERSON_PICKER__ = true;
    _resetEmbeddedCache();
    const postMessage = vi.fn();
    (window as unknown as Record<string, unknown>).webkit = {
      messageHandlers: { navigation: { postMessage } },
    };
    mockPicker();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    fireEvent.click(screen.getAllByTestId("bn-picker-trigger-m1")[0]);
    expect(document.querySelector(".bn-person-picker")).toBeNull();
    // The bridge module loads on demand, so the message follows a tick later.
    await waitFor(() =>
      expect(postMessage.mock.calls.some(([m]) => m.type === "person-picker")).toBe(true),
    );
    const msg = postMessage.mock.calls.map(([m]) => m).find((m) => m.type === "person-picker");
    expect(msg).toMatchObject({
      sessionId: "s1",
      slot: { code: "m1", role: "moderator", name: "Sarah", confirmed: false },
      names: ["Sarah", "Kerri"],
    });
  });

  it("an app without a native picker opens the web one: no message goes unanswered", async () => {
    (window as unknown as Record<string, unknown>).__BRISTLENOSE_EMBEDDED__ = true;
    _resetEmbeddedCache();
    const postMessage = vi.fn();
    (window as unknown as Record<string, unknown>).webkit = {
      messageHandlers: { navigation: { postMessage } },
    };
    mockPicker();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    fireEvent.click(screen.getAllByTestId("bn-picker-trigger-m1")[0]);
    await pickerMenu();
    expect(postMessage.mock.calls.some(([m]) => m.type === "person-picker")).toBe(false);
  });

  it("native picking the slot's own proposed name is a yes, not a rename", async () => {
    await nativeReply(0, { kind: "name", name: "Sarah" }, "s1");
    await waitFor(() => expect(puts()).toHaveLength(1));
    expect(puts()[0].url).toContain("/sessions/s1/speakers/m1");
    expect((puts()[0].body as { confirmed?: boolean }).confirmed).toBe(true);
    await waitFor(() =>
      expect(screen.getAllByTestId("bn-picker-trigger-m1")[0].classList.contains("bn-person-proposed")).toBe(false),
    );
  });

  it("native picking the slot's own confirmed name sends nothing", async () => {
    await nativeReply(1, { kind: "name", name: "Kerri" }, "s2");
    // Give the on-demand bridge module time to load and answer.
    await new Promise((r) => setTimeout(r, 50));
    expect(puts()).toHaveLength(0);
  });

  it("native's choice comes back as a menu action and is applied", async () => {
    await nativeReply(1, { kind: "new", name: "Mike" }, "s2");
    await waitFor(() => expect(puts()).toHaveLength(1));
    expect(puts()[0].url).toContain("/sessions/s2/speakers/m1");
    expect(puts()[0].body).toMatchObject({ create: true, full_name: "Mike", short_name: "Mike", confirmed: true });
    expect(typeof (puts()[0].body as { person?: unknown }).person).toBe("string");
    await waitFor(() =>
      expect(screen.getAllByTestId("bn-name-m1").map((n) => n.textContent)).toEqual(["Sarah", "Mike"]),
    );
  });

  it("native's typed name another moderator goes by is refused, and nothing is written (§J8.11)", async () => {
    await nativeReply(1, { kind: "new", name: "sarah" }, "s2");
    await new Promise((r) => setTimeout(r, 50));
    expect(puts()).toHaveLength(0);
    expect(screen.getAllByTestId("bn-name-m1").map((n) => n.textContent)).toEqual(["Sarah", "Kerri"]);
  });

  it("the ✕ clears this session's moderator, and undo points back (§J8.8)", async () => {
    mockPicker();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    fireEvent.click(screen.getAllByTestId("bn-picker-trigger-m1")[1]);
    const picker = await pickerMenu();
    fireEvent.click(picker.querySelector(".bn-picker-clear") as HTMLElement);
    await waitFor(() => expect(puts()).toHaveLength(1));
    expect(puts()[0].url).toContain("/sessions/s2/speakers/m1");
    expect(puts()[0].body).toEqual({ clear: true });
    expect(getUndoState().undoAction).toBe("clearName");
    await waitFor(() => expect(screen.getAllByTestId("bn-name-m1")[1].textContent).toBe("Moderator"));

    await act(async () => {
      await undo();
    });
    await waitFor(() => expect(puts()).toHaveLength(2));
    expect(puts()[1].body).toEqual({ person: "id-kerri", short_name: "Kerri", confirmed: true, kind: "moderator" });
  });

  it("two unknown moderators read Moderator A and Moderator B (§J8.9)", async () => {
    const lettered = {
      ...pickerSessions,
      sessions: [
        {
          ...pickerSessions.sessions[0],
          speakers: [
            { speaker_code: "mA?", slot_code: "m1", name: "", role: "researcher", name_confirmed: false },
            { speaker_code: "mB?", slot_code: "m2", name: "", role: "researcher", name_confirmed: false },
            { speaker_code: "p1", name: "Alice", role: "participant", name_confirmed: true },
          ],
        },
        pickerSessions.sessions[1],
      ],
    };
    (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation((url: string) =>
      Promise.resolve(
        url.includes("/sessions")
          ? { ok: true, json: async () => lettered }
          : { ok: true, json: async () => peopleResponse },
      ),
    );
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    expect(screen.getByTestId("bn-name-mA?").textContent).toBe("Moderator A");
    expect(screen.getByTestId("bn-name-mB?").textContent).toBe("Moderator B");
  });

  it("another session's guess is not offered, but still holds its name (§J8.10)", async () => {
    mockPicker(); // s1's Sarah is a pipeline guess; s2's Kerri was confirmed
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    fireEvent.click(screen.getAllByTestId("bn-picker-trigger-m1")[1]);
    const picker = await pickerMenu();
    const names = Array.from(picker.querySelectorAll(".export-dropdown-item .bn-speaker-badge-name"))
      .map((n) => n.textContent)
      .filter((n) => n !== "New moderator");
    expect(names).toEqual(["Kerri"]);
    const field = screen.getByPlaceholderText("New moderator");
    fireEvent.change(field, { target: { value: "Sarah" } });
    fireEvent.keyDown(field, { key: "Enter" });
    expect(screen.getByRole("alert").textContent).toContain("Sarah");
    expect(puts()).toHaveLength(0);
  });

  it("renaming in the picker fixes that person's spelling everywhere (§J8.8)", async () => {
    mockPicker();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    fireEvent.click(screen.getAllByTestId("bn-picker-trigger-m1")[1]);
    const kerriRow = Array.from((await pickerMenu()).querySelectorAll<HTMLElement>(".export-dropdown-item"))
      .find((li) => li.textContent?.includes("Kerri")) as HTMLElement;
    fireEvent.click(kerriRow);
    const field = kerriRow.querySelector("input") as HTMLInputElement;
    fireEvent.change(field, { target: { value: "Keri" } });
    fireEvent.keyDown(field, { key: "Enter" });
    await waitFor(() => expect(puts()).toHaveLength(1));
    expect(puts()[0].url).toContain("/sessions/s2/speakers/m1");
    expect(puts()[0].body).toEqual({ person: "id-kerri", short_name: "Keri", confirmed: true, kind: "moderator" });
  });

  it("recoding a moderator as an observer is one write with the role, and undo puts it back (§J7 R1)", async () => {
    mockPicker();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    fireEvent.click(screen.getAllByTestId("bn-picker-trigger-m1")[1]);
    const picker = await pickerMenu();
    fireEvent.click(picker.querySelectorAll<HTMLButtonElement>(".dimension-btn")[2]);
    fireEvent.click(picker.querySelectorAll<HTMLElement>(".export-dropdown-item")[0]);
    await waitFor(() => expect(puts()).toHaveLength(1));
    expect(puts()[0].url).toContain("/sessions/s2/speakers/m1");
    expect(puts()[0].body).toEqual({ person: "id-kerri", short_name: "Kerri", confirmed: true, kind: "observer" });
    expect(getUndoState().undoAction).toBe("changeRole");
    await act(async () => {
      await undo();
    });
    await waitFor(() => expect(puts()).toHaveLength(2));
    expect(puts()[1].body).toMatchObject({ person: "id-kerri", kind: "moderator" });
  });

  it("the pencil cannot give a moderator someone else's name (§J8.11)", async () => {
    mockPicker();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    fireEvent.click(screen.getAllByTestId("bn-name-pencil-m1")[1]);
    const editing = screen.getAllByTestId("bn-name-m1")[1];
    editing.textContent = "Sarah";
    fireEvent.keyDown(editing, { key: "Enter" });
    await new Promise((r) => setTimeout(r, 20));
    expect(puts()).toHaveLength(0);
  });
});

// ---------------------------------------------------------------------------
// Session tapestry: the timeline slice under each row
// ---------------------------------------------------------------------------

describe("SessionsTable — session tapestry", () => {
  beforeEach(() => resetTapestryViews());

  const tapestryResponse = {
    sessions: [
      {
        session_id: "s1",
        duration_seconds: 1800,
        turns: [
          { t0: 0, t1: 60, speaker: "m1", colour: null },
          { t0: 60, t1: 1800, speaker: "p1", colour: "#c4a893" },
        ],
        sections: [{ t0: 120, label: "Checkout" }],
        quotes: [
          { t0: 120, t1: 140, text: "I can't find the basket", sentiment: "frustration", intensity: 2, section: "Checkout", theme: null },
        ],
      },
    ],
  };

  function mockWithTapestry(tapestry: unknown) {
    (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation((url: string) => {
      if (url.includes("/tapestry")) {
        return tapestry
          ? Promise.resolve({ ok: true, json: async () => tapestry })
          : Promise.resolve({ ok: false, status: 500, json: async () => ({}) });
      }
      if (url.includes("/sessions")) return Promise.resolve({ ok: true, json: async () => sessionsResponse });
      if (url.includes("/people")) return Promise.resolve({ ok: true, json: async () => peopleResponse });
      return Promise.resolve({ ok: false, status: 404, json: async () => ({}) });
    });
  }

  it("refetches the tapestry while serve is still computing scene strips, then stops", async () => {
    vi.useFakeTimers();
    try {
      let calls = 0;
      (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation((url: string) => {
        if (url.includes("/tapestry")) {
          calls += 1;
          // Pending on the first answer only: the second carries the strips.
          const body = { ...tapestryResponse, strips_pending: calls === 1 };
          return Promise.resolve({ ok: true, json: async () => body });
        }
        if (url.includes("/sessions")) return Promise.resolve({ ok: true, json: async () => sessionsResponse });
        if (url.includes("/people")) return Promise.resolve({ ok: true, json: async () => peopleResponse });
        return Promise.resolve({ ok: false, status: 404, json: async () => ({}) });
      });
      render(<SessionsTable projectId="1" />);
      await act(async () => {
        await Promise.resolve();
        await Promise.resolve();
      });
      expect(calls).toBe(1);
      await act(() => vi.advanceTimersByTimeAsync(5000));
      expect(calls).toBe(2);
      await act(() => vi.advanceTimersByTimeAsync(20000));
      expect(calls).toBe(2); // not pending any more: no further poll
    } finally {
      vi.useRealTimers();
    }
  });

  it("keeps an open quote popover through a strip poll", async () => {
    // Each poll builds new session objects; the slice must keep the ones it holds, or the popover
    // resting on the quotes array's identity closes every few seconds while strips are pending.
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      let calls = 0;
      (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation((url: string) => {
        if (url.includes("/tapestry")) {
          calls += 1;
          // A fresh object graph per answer, as a real fetch gives: a shared one keeps the
          // quotes array's identity however the grid folds it in, and the test could not fail.
          const body = { ...structuredClone(tapestryResponse), strips_pending: calls === 1 };
          return Promise.resolve({ ok: true, json: async () => body });
        }
        if (url.includes("/sessions")) return Promise.resolve({ ok: true, json: async () => sessionsResponse });
        if (url.includes("/people")) return Promise.resolve({ ok: true, json: async () => peopleResponse });
        return Promise.resolve({ ok: false, status: 404, json: async () => ({}) });
      });
      render(<SessionsTable projectId="1" />);
      fireEvent.click(await screen.findByRole("button", { name: "Timeline for session 1" }));
      const bar = await waitFor(() => {
        const b = document.querySelector<SVGElement>(".bn-tp-bar");
        if (!b) throw new Error("no bar yet");
        return b;
      });
      fireEvent.click(bar);
      expect(document.querySelector(".bn-tp-popover")).not.toBeNull();
      await act(() => vi.advanceTimersByTimeAsync(5000));
      expect(calls).toBe(2);
      expect(document.querySelector(".bn-tp-popover")).not.toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it("offers a disclosure only for sessions the tapestry covers, closed by default", async () => {
    mockWithTapestry(tapestryResponse);
    render(<SessionsTable projectId="1" />);
    const toggle = await screen.findByRole("button", { name: "Timeline for session 1" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("button", { name: "Timeline for session 2" })).not.toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "Session timeline" })).not.toBeInTheDocument();
  });

  it("opens the slice under its row and shows the zoom control", async () => {
    mockWithTapestry(tapestryResponse);
    render(<SessionsTable projectId="1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Timeline for session 1" }));
    // Lazy-loaded: the slice arrives a tick after the click.
    expect(await screen.findByRole("group", { name: "Session timeline" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Timeline for session 1" })).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("slider", { name: "Timeline zoom" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Zoom Out" })).toBeDisabled(); // already at fit
    // The slice is a row of the grid, right after its session's row.
    const row = document.querySelector('[data-session="s1"]');
    expect(row?.nextElementSibling?.id).toBe("bn-tapestry-s1");
  });

  it("draws a strip under the row whose click opens the timeline, not the transcript", async () => {
    // jsdom lays nothing out and has no ResizeObserver; the strip needs the grid's width.
    const was = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientWidth");
    Object.defineProperty(HTMLElement.prototype, "clientWidth", { configurable: true, get: () => 1000 });
    const hadRO = globalThis.ResizeObserver;
    globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver;
    try {
      mockWithTapestry(tapestryResponse);
      function Where() {
        return <output data-testid="where">{useLocation().pathname}</output>;
      }
      rtlRender(
        <MemoryRouter initialEntries={["/report/sessions"]}>
          <SessionsTable projectId="1" />
          <Where />
        </MemoryRouter>,
      );
      const strip = await waitFor(() => {
        const el = document.querySelector('[data-session="s1"] .bn-tapestry-preview');
        expect(el).not.toBeNull();
        return el!;
      });
      // A click near the strip's end opens the timeline scrolled to that moment.
      fireEvent.click(strip, { clientX: 1000 - 20 });
      expect(loadTapestryView("1").scroll.s1).toBeGreaterThan(0);
      expect(await screen.findByRole("group", { name: "Session timeline" })).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Timeline for session 1" })).toHaveAttribute("aria-expanded", "true");
      expect(screen.getByTestId("where").textContent).toBe("/report/sessions");
      // Closing without motion (jsdom has no Web Animations) is immediate, and the close is
      // saved at the click, before any fold, so leaving mid-fold comes back closed.
      fireEvent.click(screen.getByRole("button", { name: "Timeline for session 1" }));
      expect(loadTapestryView("1").open).not.toContain("s1");
      await waitFor(() => expect(document.getElementById("bn-tapestry-s1")).toBeNull());
    } finally {
      if (was) Object.defineProperty(HTMLElement.prototype, "clientWidth", was);
      globalThis.ResizeObserver = hadRO;
    }
  });

  it("keeps a timeline open across a visit to a transcript and back", async () => {
    mockWithTapestry(tapestryResponse);
    const first = render(<SessionsTable projectId="1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Timeline for session 1" }));
    fireEvent.change(screen.getByRole("slider", { name: "Timeline zoom" }), { target: { value: "40" } });
    first.unmount(); // the lens unmounts when the router goes to the transcript
    render(<SessionsTable projectId="1" />);
    const toggle = await screen.findByRole("button", { name: "Timeline for session 1" });
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(await screen.findByRole("group", { name: "Session timeline" })).toBeInTheDocument();
    expect(screen.getByRole("slider", { name: "Timeline zoom" })).toHaveValue("40");
  });

  it("scrolls each open timeline on its own", async () => {
    const two = { sessions: [tapestryResponse.sessions[0], { ...tapestryResponse.sessions[0], session_id: "s2" }] };
    mockWithTapestry(two);
    render(<SessionsTable projectId="1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Timeline for session 1" }));
    fireEvent.click(screen.getByRole("button", { name: "Timeline for session 2" }));
    await waitFor(() => expect(document.querySelectorAll(".bn-tapestry-scroll")).toHaveLength(2));
    const [a, b] = Array.from(document.querySelectorAll<HTMLElement>(".bn-tapestry-scroll"));
    a.scrollLeft = 300;
    fireEvent.scroll(a);
    expect(b.scrollLeft).toBe(0);
  });

  // docs/design-progressive-lenses.md §2 and Phase 4: during a first analysis.
  function mockRun(state: { s2: string; tapestry: unknown }) {
    (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation((url: string) => {
      if (url.includes("/tapestry")) return Promise.resolve({ ok: true, json: async () => state.tapestry });
      if (url.includes("/sessions")) {
        const body = {
          ...sessionsResponse,
          sessions: sessionsResponse.sessions.map((sess) =>
            sess.session_id === "s2" ? { ...sess, state: state.s2 } : sess),
        };
        return Promise.resolve({ ok: true, json: async () => body });
      }
      if (url.includes("/people")) return Promise.resolve({ ok: true, json: async () => peopleResponse });
      return Promise.resolve({ ok: false, status: 404, json: async () => ({}) });
    });
  }

  it("option-click opens the readable rows only; a row readable later arrives closed", async () => {
    const two = { sessions: [tapestryResponse.sessions[0], { ...tapestryResponse.sessions[0], session_id: "s2" }] };
    const state = { s2: "waiting", tapestry: two as unknown };
    mockRun(state);
    const view = render(<SessionsTable projectId="1" refreshKey={0} />);
    fireEvent.click(await screen.findByRole("button", { name: "Timeline for session 1" }), { altKey: true });
    expect(screen.getByRole("button", { name: "Timeline for session 1" })).toHaveAttribute("aria-expanded", "true");

    state.s2 = "readable";
    view.rerender(<SessionsTable projectId="1" refreshKey={1} />);
    const s2 = await screen.findByRole("button", { name: "Timeline for session 2" });
    expect(s2).toHaveAttribute("aria-expanded", "false");
  });

  it("keeps an open quote popover through a session arriving during the run", async () => {
    const state = { s2: "processing", tapestry: tapestryResponse as unknown };
    mockRun(state);
    const view = render(<SessionsTable projectId="1" refreshKey={0} />);
    fireEvent.click(await screen.findByRole("button", { name: "Timeline for session 1" }));
    const bar = await waitFor(() => {
      const b = document.querySelector<SVGElement>(".bn-tp-bar");
      if (!b) throw new Error("no bar yet");
      return b;
    });
    fireEvent.click(bar);
    expect(document.querySelector(".bn-tp-popover")).not.toBeNull();

    // Session 2 is imported: a new answer for every session, s1's unchanged.
    state.s2 = "readable";
    state.tapestry = JSON.parse(JSON.stringify({
      sessions: [tapestryResponse.sessions[0], { ...tapestryResponse.sessions[0], session_id: "s2" }],
    }));
    view.rerender(<SessionsTable projectId="1" refreshKey={1} />);
    await screen.findByRole("button", { name: "Timeline for session 2" });
    expect(document.querySelector(".bn-tp-popover")).not.toBeNull();
  });

  it("keeps each project's open timelines to itself", async () => {
    mockWithTapestry(tapestryResponse);
    const first = render(<SessionsTable projectId="1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Timeline for session 1" }));
    first.unmount();
    render(<SessionsTable projectId="2" />);
    expect(await screen.findByRole("button", { name: "Timeline for session 1" })).toHaveAttribute("aria-expanded", "false");
  });

  it("degrades to no timelines when /tapestry fails", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    mockWithTapestry(null);
    render(<SessionsTable projectId="1" />);
    await screen.findAllByText("Alice");
    await waitFor(() => expect(warn).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: /Timeline for session/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("slider", { name: "Timeline zoom" })).not.toBeInTheDocument();
    warn.mockRestore();
  });

  describe("transcription diagnostics", () => {
    const quality = {
      sessions: {
        s1: {
          version: 1, session_id: "s1", duration_s: 1800, audio: null,
          recognition: { backend: "mlx", decode_windows: 10, fallback_windows: 1,
            mean_confidence: 0.9, low_confidence_share: 0.05 },
          repair: { inaudible_gaps: 0, inaudible_seconds: 0, still_empty: [] },
          text: { words: 3000, wpm: 100, sentence_ends_per_100: 8, longest_unpunctuated: 20 },
          series: { bin_s: 10, level_p90: [], wpm: [], low_conf: [] },
        },
      },
    };
    const urls: string[] = [];

    function mockWithQuality() {
      urls.length = 0;
      (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation((url: string) => {
        urls.push(url);
        if (url.includes("/transcription-quality")) return Promise.resolve({ ok: true, json: async () => quality });
        if (url.includes("/tapestry")) return Promise.resolve({ ok: true, json: async () => tapestryResponse });
        if (url.includes("/sessions")) return Promise.resolve({ ok: true, json: async () => sessionsResponse });
        if (url.includes("/people")) return Promise.resolve({ ok: true, json: async () => peopleResponse });
        return Promise.resolve({ ok: false, status: 404, json: async () => ({}) });
      });
    }

    afterEach(() => {
      delete (window as unknown as Record<string, unknown>).__BRISTLENOSE_DIAGNOSTICS__;
    });

    it("are neither fetched nor shown with the diagnostics preference off", async () => {
      mockWithQuality();
      render(<SessionsTable projectId="1" />);
      fireEvent.click(await screen.findByRole("button", { name: "Timeline for session 1" }));
      await waitFor(() => expect(document.querySelector(".bn-tapestry-scroll")).not.toBeNull());
      expect(urls.some((u) => u.includes("/transcription-quality"))).toBe(false);
      expect(screen.queryByRole("button", { name: /Diagnostics/ })).not.toBeInTheDocument();
    });

    it("sit under the timeline with the preference on", async () => {
      (window as unknown as Record<string, unknown>).__BRISTLENOSE_DIAGNOSTICS__ = true;
      mockWithQuality();
      render(<SessionsTable projectId="1" />);
      fireEvent.click(await screen.findByRole("button", { name: "Timeline for session 1" }));
      const toggle = await screen.findByRole("button", { name: /Diagnostics/ });
      // Inside the timeline's scroll container, so its lanes scroll with the timeline.
      expect(toggle.closest(".bn-tapestry-scroll")).not.toBeNull();
      expect(screen.getByText("10% of windows retried · no stretch with sound and no words found")).toBeInTheDocument();
    });
  });
});

describe("SessionsTable — a recoded session (§J7 R3)", () => {
  it("offers no per-session act: the next Analyse re-reads it", async () => {
    // Owner, 23 Oct 2026: the per-session Re-analyse folds into Analyse, so a
    // session that needs it carries no button and no sheet.
    const needs = {
      ...sessionsResponse,
      sessions: [{ ...sessionsResponse.sessions[0], needs_reanalysis: true }, sessionsResponse.sessions[1]],
    };
    (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation((url: string) => {
      if (url.includes("/sessions")) return Promise.resolve({ ok: true, json: async () => needs });
      if (url.includes("/people")) return Promise.resolve({ ok: true, json: async () => peopleResponse });
      return Promise.resolve({ ok: false, status: 404, json: async () => ({}) });
    });
    render(<SessionsTable projectId="1" />);
    expect(await screen.findByText("#1")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Re-analyse/ })).toBeNull();
    const asked = (globalThis.fetch as ReturnType<typeof vi.fn>).mock.calls.map(([url]) => String(url));
    expect(asked.some((url) => url.includes("/reanalyse"))).toBe(false);
  });
});

// BR-15: a session that produced no transcript keeps its number and says why.
describe("SessionsTable: a failed session", () => {
  const failedRow = (reason: string | null) => ({
    session_id: "s2", session_number: 2, session_date: null, duration_seconds: 0,
    has_media: false, has_video: false, speakers: [], journey_labels: [], journey: [],
    sentiment_counts: {}, source_files: [{ path: "empty.vtt", file_type: "", filename: "empty.vtt" }],
    state: "failed", failure_reason: reason,
  });
  const serve = (reason: string | null) =>
    (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation((url: string) =>
      Promise.resolve(
        url.includes("/sessions")
          ? { ok: true, json: async () => ({ ...sessionsResponse, sessions: [sessionsResponse.sessions[0], failedRow(reason)] }) }
          : url.includes("/people")
            ? { ok: true, json: async () => peopleResponse }
            : { ok: false, status: 404, json: async () => ({}) },
      ),
    );

  it("keeps #2 as a muted, non-link row and gives the reason", async () => {
    serve("empty");
    const { container } = render(<SessionsTable projectId="1" />);
    await screen.findByText("#2");
    const row = screen.getByText("#2").closest('[role="row"]') as HTMLElement;
    expect(row.getAttribute("aria-disabled")).toBe("true");
    expect(row.getAttribute("data-session")).toBeNull();
    expect(screen.getByText("#2").closest("a")).toBeNull();
    expect(container.querySelector('[data-testid="bn-session-failed-reason"]')?.textContent).toBe(
      "Not analysed: the file is empty.",
    );
    expect(row.textContent).toContain("empty.vtt");
  });

  it("an unnamed or unknown reason reads as unreadable, never as a key", async () => {
    serve(null);
    const { container } = render(<SessionsTable projectId="1" />);
    await screen.findByText("#2");
    expect(container.querySelector('[data-testid="bn-session-failed-reason"]')?.textContent).toBe(
      "Not analysed: the file could not be read.",
    );
  });
});

// D15: the sparkline's order is the one the tag sidebar and the Codebook lens list
// sentiment in, declared once in utils/sentimentOrder.
describe("SessionsTable sentiment sparkline", () => {
  it("draws its bars in SENTIMENT_ORDER, whatever order the counts arrive in", async () => {
    const counts = {
      satisfaction: 1, delight: 2, confidence: 3, surprise: 4, doubt: 5, confusion: 6, frustration: 7,
    };
    const withCounts = {
      ...sessionsResponse,
      sessions: [{ ...sessionsResponse.sessions[0], sentiment_counts: counts }],
    };
    (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation((url: string) =>
      Promise.resolve(
        url.includes("/sessions")
          ? { ok: true, json: async () => withCounts }
          : url.includes("/people")
            ? { ok: true, json: async () => peopleResponse }
            : { ok: false, status: 404, json: async () => ({}) },
      ),
    );
    const { container } = render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    const bars = [...container.querySelectorAll(".bn-session-sentiment .bn-sparkline-bar")];
    expect(bars.map((b) => b.getAttribute("style") ?? "")).toEqual(
      SENTIMENT_ORDER.map((name) => expect.stringContaining(`--bn-sentiment-${name})`)),
    );
    expect([...SENTIMENT_ORDER]).toEqual([
      "frustration", "confusion", "doubt", "surprise", "confidence", "delight", "satisfaction",
    ]);
  });
});

// ---------------------------------------------------------------------------
// Delete Session: the row's trash (docs/design-delete-session.md)
// ---------------------------------------------------------------------------

describe("the row's trash", () => {
  afterEach(() => {
    delete (window as unknown as Record<string, unknown>).__BRISTLENOSE_EMBEDDED__;
    delete (window as unknown as Record<string, unknown>).webkit;
    _resetEmbeddedCache();
  });

  it("is on every row, named for its session, and opens the confirmation in the browser", async () => {
    mockFetchResponses();
    const base = (globalThis.fetch as ReturnType<typeof vi.fn>).getMockImplementation() as (
      url: string,
    ) => Promise<unknown>;
    (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation((url: string) =>
      url.endsWith("/deletion")
        ? Promise.resolve({ ok: false, status: 503, json: async () => ({}) })
        : base(url),
    );
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    const trash = screen.getByRole("button", { name: "Delete Session 2" });
    expect(screen.getByRole("button", { name: "Delete Session 1" })).toBeTruthy();
    fireEvent.click(trash);
    // The dialog reads its preview: the browser's confirmation is the web's.
    await waitFor(() =>
      expect((globalThis.fetch as ReturnType<typeof vi.fn>).mock.calls.some(
        ([url]) => String(url).endsWith("/sessions/s2/deletion"),
      )).toBe(true),
    );
  });

  it("asks the Mac app for its native sheet when embedded", async () => {
    (window as unknown as Record<string, unknown>).__BRISTLENOSE_EMBEDDED__ = true;
    _resetEmbeddedCache();
    const postMessage = vi.fn();
    (window as unknown as Record<string, unknown>).webkit = {
      messageHandlers: { navigation: { postMessage } },
    };
    mockFetchResponses();
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    fireEvent.click(screen.getByRole("button", { name: "Delete Session 2" }));
    expect(postMessage).toHaveBeenCalledWith({
      type: "project-action", action: "delete-session", data: { session_id: "s2" },
    });
    expect((globalThis.fetch as ReturnType<typeof vi.fn>).mock.calls.some(
      ([url]) => String(url).includes("/deletion"),
    )).toBe(false);
  });

  it("is not drawn while a row is still being analysed", async () => {
    (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation((url: string) => {
      if (url.includes("/sessions")) {
        const [a, b] = sessionsResponse.sessions;
        return Promise.resolve({
          ok: true,
          json: async () => ({ ...sessionsResponse, sessions: [a, { ...b, state: "processing" }] }),
        });
      }
      if (url.includes("/people")) return Promise.resolve({ ok: true, json: async () => peopleResponse });
      return Promise.resolve({ ok: false, status: 404, json: async () => ({}) });
    });
    render(<SessionsTable projectId="1" />);
    await screen.findByText("#1");
    expect(screen.queryByRole("button", { name: /^Delete Session/ })).toBeNull();
  });

  it("is withheld while a run is in progress, its place kept so the row doesn't reflow", async () => {
    mockFetchResponses();
    const base = (globalThis.fetch as ReturnType<typeof vi.fn>).getMockImplementation() as (
      url: string,
    ) => Promise<unknown>;
    let state = "in_progress";
    (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation((url: string) =>
      url.endsWith("/condition")
        ? Promise.resolve({
            ok: true,
            json: async () => ({ data_version: 1, lenses: {}, condition: { latest: { state } } }),
          })
        : base(url),
    );
    startConditionPolling("1");
    try {
      const { container } = render(<SessionsTable projectId="1" />);
      await screen.findByText("#1");
      await waitFor(() => expect(container.querySelectorAll(".bn-session-delete-reserved").length).toBe(2));
      expect(screen.queryByRole("button", { name: /^Delete Session/ })).toBeNull();
      // The run ends: the trash comes back in the same place.
      state = "completed";
      stopConditionPolling();
      startConditionPolling("1"); // polls at once rather than in 3 s
      await waitFor(() => expect(screen.getByRole("button", { name: "Delete Session 2" })).toBeTruthy());
      expect(container.querySelector(".bn-session-delete-reserved")).toBeNull();
    } finally {
      resetConditionStore();
    }
  });

  it("is offered with the Signals metrics chart left open, a reading preference and not work", async () => {
    mockFetchResponses();
    setSignalWorkingOpen(true);
    try {
      render(<SessionsTable projectId="1" />);
      expect(await screen.findByRole("button", { name: "Delete Session 2" })).toBeTruthy();
    } finally {
      resetSignalWorkingStore();
    }
  });
});
