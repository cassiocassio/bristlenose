import { act, render, screen, fireEvent } from "@testing-library/react";
import { vi } from "vitest";
import { NewBadge } from "./NewBadge";
import { NEW_DISMISSED_EVENT } from "../utils/newMaterial";

const exportMode = vi.hoisted(() => ({ on: false }));
vi.mock("../utils/exportData", async (importOriginal) => ({
  ...((await importOriginal()) as Record<string, unknown>),
  isExportMode: () => exportMode.on,
}));

const KEY = "section-cluster-5";
const STORAGE = "bn-new-dismissed:" + KEY;

beforeEach(() => {
  localStorage.clear();
});

describe("NewBadge", () => {
  it("renders the marker when isNew and not dismissed", () => {
    render(<NewBadge isNew dismissKey={KEY} newSince="t1" />);
    expect(screen.getByText("New")).toBeInTheDocument();
  });

  it("renders nothing when not isNew", () => {
    render(<NewBadge isNew={false} dismissKey={KEY} newSince="t1" />);
    expect(screen.queryByText("New")).not.toBeInTheDocument();
  });

  it("renders nothing when newSince is null (no new material generation)", () => {
    render(<NewBadge isNew dismissKey={KEY} newSince={null} />);
    expect(screen.queryByText("New")).not.toBeInTheDocument();
  });

  it("on click, fades out with its Contents dot and persists the dismissal for this token", () => {
    const heard: unknown[] = [];
    const listen = (e: Event) => heard.push((e as CustomEvent).detail);
    document.addEventListener(NEW_DISMISSED_EVENT, listen);
    render(<NewBadge isNew dismissKey={KEY} newSince="t1" />);
    const badge = screen.getByText("New");
    fireEvent.click(badge);
    // Fading: out of the pointer and the tab order at once.
    expect(badge).toHaveAttribute("data-dismissing");
    expect(badge).toHaveAttribute("tabindex", "-1");
    expect(localStorage.getItem(STORAGE)).toBe("t1");
    // The Contents sidebar hears it, under this import's token.
    expect(heard).toEqual([{ key: KEY, newSince: "t1" }]);
    fireEvent.animationEnd(badge);
    expect(screen.queryByText("New")).not.toBeInTheDocument();
    document.removeEventListener(NEW_DISMISSED_EVENT, listen);
  });

  it("goes even if the fade never reports its end", () => {
    vi.useFakeTimers();
    try {
      render(<NewBadge isNew dismissKey={KEY} newSince="t1" />);
      fireEvent.click(screen.getByText("New"));
      act(() => { vi.advanceTimersByTime(700); });
      expect(screen.queryByText("New")).not.toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("leaves a keyboard user on the heading, not at the top of the page", () => {
    render(<h3>Delivery Options <NewBadge isNew dismissKey={KEY} newSince="t1" /></h3>);
    const badge = screen.getByText("New");
    badge.focus();
    fireEvent.click(badge);
    fireEvent.animationEnd(badge);
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: /Delivery Options/ }));
  });

  it("draws its stroke from where it is on screen, and scrolling never dismisses it", () => {
    const raf = vi.spyOn(window, "requestAnimationFrame").mockImplementation((cb) => { cb(0); return 1; });
    let top = 700; // near the bottom of jsdom's 768px viewport
    const rect = vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(
      () => ({ top, bottom: top + 20, height: 20, left: 0, right: 40, width: 40, x: 0, y: top, toJSON: () => ({}) }) as DOMRect,
    );
    // A page taller than the viewport, scrolled to the top (jsdom says 0).
    Object.defineProperty(document.documentElement, "scrollHeight", { value: 5000, configurable: true });
    try {
      render(<h3>Delivery <NewBadge isNew dismissKey={KEY} newSince="t1" /></h3>);
      const badge = screen.getByText("New");
      const low = Number(badge.style.getPropertyValue("--bn-new-to"));
      expect(low).toBeLessThan(1);
      top = 300; // scrolled up into the reading area
      fireEvent.scroll(window);
      expect(badge.style.getPropertyValue("--bn-new-to")).toBe("1.0000");
      expect(badge.style.getPropertyValue("--bn-new-from")).toBe("0.0000");
      // Scrolling spent nothing.
      expect(badge).not.toHaveAttribute("data-dismissing");
      expect(localStorage.getItem(STORAGE)).toBeNull();
    } finally {
      delete (document.documentElement as unknown as Record<string, unknown>).scrollHeight;
      rect.mockRestore();
      raf.mockRestore();
    }
  });

  it("is not drawn in an exported report", () => {
    exportMode.on = true;
    try {
      render(<NewBadge isNew dismissKey={KEY} newSince="t1" />);
      expect(screen.queryByText("New")).not.toBeInTheDocument();
    } finally {
      exportMode.on = false;
    }
  });

  it("re-arms on a fresh import while mounted", () => {
    const { rerender } = render(<NewBadge isNew dismissKey={KEY} newSince="t1" />);
    fireEvent.click(screen.getByText("New"));
    fireEvent.animationEnd(screen.getByText("New"));
    expect(screen.queryByText("New")).not.toBeInTheDocument();
    rerender(<NewBadge isNew dismissKey={KEY} newSince="t2" />);
    expect(screen.getByText("New")).not.toHaveAttribute("data-dismissing");
  });

  it("stays dismissed on remount for the same token", () => {
    localStorage.setItem(STORAGE, "t1");
    render(<NewBadge isNew dismissKey={KEY} newSince="t1" />);
    expect(screen.queryByText("New")).not.toBeInTheDocument();
  });

  it("re-shows when a genuinely-fresh import brings a new token", () => {
    localStorage.setItem(STORAGE, "t1"); // dismissed the previous generation
    render(<NewBadge isNew dismissKey={KEY} newSince="t2" />);
    expect(screen.getByText("New")).toBeInTheDocument();
  });
});
