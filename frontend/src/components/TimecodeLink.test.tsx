import { render, screen, fireEvent } from "@testing-library/react";
import { vi } from "vitest";
import { PlayerContext } from "../contexts/PlayerContext";
import { TimecodeLink } from "./TimecodeLink";

// A link carries its place only inside the Mac app (utils/contextPlace.ts).
let mockEmbedded = false;
vi.mock("../utils/embedded", () => ({ isEmbedded: () => mockEmbedded }));

describe("TimecodeLink", () => {
  it("renders formatted timecode", () => {
    render(
      <TimecodeLink
        seconds={83}
        participantId="p1"
        formatted="[01:23]"
        data-testid="tc"
      />,
    );
    const link = screen.getByTestId("tc");
    expect(link.textContent).toBe("[01:23]");
  });

  it("auto-formats when no formatted prop", () => {
    render(
      <TimecodeLink seconds={83} participantId="p1" data-testid="tc" />,
    );
    const link = screen.getByTestId("tc");
    expect(link.textContent).toBe("[01:23]");
  });

  it("auto-formats hours when >= 3600", () => {
    render(
      <TimecodeLink seconds={3723} participantId="p1" data-testid="tc" />,
    );
    expect(screen.getByTestId("tc").textContent).toBe("[1:02:03]");
  });

  it("has correct data attributes", () => {
    render(
      <TimecodeLink
        seconds={90}
        endSeconds={120}
        participantId="p2"
        data-testid="tc"
      />,
    );
    const link = screen.getByTestId("tc");
    expect(link).toHaveAttribute("data-participant", "p2");
    expect(link).toHaveAttribute("data-seconds", "90");
    expect(link).toHaveAttribute("data-end-seconds", "120");
  });

  it("renders as anchor element", () => {
    render(
      <TimecodeLink seconds={10} participantId="p1" data-testid="tc" />,
    );
    expect(screen.getByTestId("tc").tagName).toBe("A");
  });

  it("omits data-end-seconds when not provided", () => {
    render(
      <TimecodeLink seconds={10} participantId="p1" data-testid="tc" />,
    );
    expect(screen.getByTestId("tc")).not.toHaveAttribute("data-end-seconds");
  });

  // --- Player context integration ---

  it("shows and seeks its own time, whatever the paragraph's", () => {
    const seekTo = vi.fn();
    render(
      <PlayerContext.Provider value={{ seekTo, sendCommand: vi.fn() }}>
        <TimecodeLink seconds={29.4} paragraphSeconds={26} participantId="p1" data-testid="tc" />
      </PlayerContext.Provider>,
    );
    const link = screen.getByTestId("tc");
    expect(link.textContent).toBe("[00:29]");
    expect(link).toHaveAttribute("data-seconds", "29.4");
    fireEvent.click(link);
    expect(seekTo).toHaveBeenCalledWith("p1", 29.4);
  });

  it("its place links to the paragraph and plays from its own time", () => {
    mockEmbedded = true;
    try {
      render(
        <TimecodeLink seconds={29.4} paragraphSeconds={26} participantId="p1" sessionId="s1" data-testid="tc" />,
      );
      const place = JSON.parse(screen.getByTestId("tc").getAttribute("data-bn-place")!);
      expect(place.path).toBe("/report/sessions/s1#t-26");
      expect(place.media).toEqual({ key: "p1", seconds: 29.4 });
    } finally {
      mockEmbedded = false;
    }
  });

  it("calls seekTo on click when PlayerProvider is present", () => {
    const seekTo = vi.fn();
    render(
      <PlayerContext.Provider value={{ seekTo, sendCommand: vi.fn() }}>
        <TimecodeLink seconds={42} participantId="p1" data-testid="tc" />
      </PlayerContext.Provider>,
    );
    const link = screen.getByTestId("tc");
    fireEvent.click(link);
    expect(seekTo).toHaveBeenCalledWith("p1", 42);
  });

  it("does not call seekTo on modifier-key click", () => {
    const seekTo = vi.fn();
    render(
      <PlayerContext.Provider value={{ seekTo, sendCommand: vi.fn() }}>
        <TimecodeLink seconds={42} participantId="p1" data-testid="tc" />
      </PlayerContext.Provider>,
    );
    const link = screen.getByTestId("tc");
    fireEvent.click(link, { metaKey: true });
    expect(seekTo).not.toHaveBeenCalled();
  });

  it("has no onClick handler without PlayerProvider", () => {
    render(
      <TimecodeLink seconds={10} participantId="p1" data-testid="tc" />,
    );
    // No error, no crash — just renders normally
    const link = screen.getByTestId("tc");
    fireEvent.click(link); // Should not throw
  });
});
