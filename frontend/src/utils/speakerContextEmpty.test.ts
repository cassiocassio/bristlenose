/**
 * A badge's picker, read fresh from /sessions, where some speakers are not
 * drawn because no paragraph is theirs (design-people.md §L4 P1, P4).
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("./api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./api")>()),
  apiGet: vi.fn(),
}));

import { apiGet } from "./api";
import { paragraphDefaultSpeaker, paragraphOffersNewModerator } from "./personPicker";
import { loadSpeakerContext } from "./speakerPicking";

const sp = (slot: string, code: string, name = "", paragraphs = 1, person = "") => ({
  speaker_code: code, slot_code: slot, name, role: slot.startsWith("m") ? "researcher" : "participant",
  name_confirmed: true, full_name: name, short_name: name, person, paragraphs,
});

function serve(speakers: unknown[], empty: unknown[]): void {
  vi.mocked(apiGet).mockResolvedValue({
    sessions: [{ session_id: "s1", speakers, empty_speakers: empty }],
    moderator_names: [], observer_names: [], source_folder_uri: "",
  });
}

beforeEach(() => vi.mocked(apiGet).mockReset());

describe("loadSpeakerContext with speakers not drawn", () => {
  it("never matches a hidden unknown, which reads the same bare m?", async () => {
    // m1 is the one shown unknown (m?); m2 is hidden and reads m? too.
    serve([sp("m1", "m?", "", 3), sp("p1", "p1", "Simon")], [sp("m2", "m?", "", 0)]);
    const ctx = await loadSpeakerContext("s1", "m?");
    expect(ctx?.slotCode).toBe("m1");
    expect(ctx?.sessionSpeakers.map((s) => s.slot)).toEqual(["m1", "p1"]);
  });

  it("offers a named hidden speaker as a place to put a paragraph back", async () => {
    serve([sp("m3", "m?", "", 2), sp("p1", "p1", "Simon")], [sp("m1", "m1", "Ana", 0, "id-a")]);
    const ctx = await loadSpeakerContext("s1", "p1");
    expect(ctx?.sessionSpeakers.map((s) => [s.slot, s.code, s.name])).toEqual([
      ["m3", "m?", ""], ["p1", "p1", "Simon"], ["m1", "m1", "Ana"],
    ]);
  });

  it("marks a named hidden speaker empty, so Paragraph still opens on the drawn moderator", async () => {
    serve([sp("m3", "m?", "", 2), sp("p1", "p1", "Simon")], [sp("m1", "m1", "Ana", 0, "id-a")]);
    const ctx = await loadSpeakerContext("s1", "p1");
    expect(ctx?.sessionSpeakers.filter((s) => s.empty).map((s) => s.slot)).toEqual(["m1"]);
    // One participant and one drawn moderator: the fix is the other speaker.
    expect(paragraphDefaultSpeaker(ctx!.sessionSpeakers, "p1")?.slot).toBe("m3");
  });

  it("not where the same person already has a drawn row here (two rows would both tick)", async () => {
    serve([sp("m3", "m1", "Ana", 2, "id-a"), sp("p1", "p1", "Simon")], [sp("m1", "m1", "Ana", 0, "id-a")]);
    const ctx = await loadSpeakerContext("s1", "p1");
    expect(ctx?.sessionSpeakers.map((s) => s.slot)).toEqual(["m3", "p1"]);
  });

  it("leaves out New moderator on an unknown moderator's only paragraph (P4)", async () => {
    serve([sp("m1", "mA?", "", 4), sp("m2", "mB?", "", 1), sp("p1", "p1", "Simon")], []);
    expect((await loadSpeakerContext("s1", "mB?"))?.newModerator).toBe(false);
    expect((await loadSpeakerContext("s1", "mA?"))?.newModerator).toBe(true);
    expect((await loadSpeakerContext("s1", "p1"))?.newModerator).toBe(true);
  });
});

describe("paragraphOffersNewModerator (§L4 P4)", () => {
  it("is false only for an unknown moderator with exactly one paragraph", () => {
    expect(paragraphOffersNewModerator({ role: "moderator", name: "", paragraphs: 1 })).toBe(false);
    expect(paragraphOffersNewModerator({ role: "moderator", name: "", paragraphs: 2 })).toBe(true);
    expect(paragraphOffersNewModerator({ role: "moderator", name: "Ana", paragraphs: 1 })).toBe(true);
    expect(paragraphOffersNewModerator({ role: "observer", name: "", paragraphs: 1 })).toBe(true);
    // An older server sends no count: offered, as before.
    expect(paragraphOffersNewModerator({ role: "moderator", name: "" })).toBe(true);
  });
});
