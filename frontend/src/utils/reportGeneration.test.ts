import { afterEach, expect, it, vi } from "vitest";

const reportWindow = window as unknown as Record<string, unknown>;

afterEach(() => {
  delete reportWindow.__BRISTLENOSE_REPORT_GENERATION__;
  vi.resetModules();
});

it("keeps delayed old-document saves bound to their original generation", async () => {
  reportWindow.__BRISTLENOSE_REPORT_GENERATION__ = "old-document";
  vi.resetModules();
  const oldDocument = await import("./api");
  const delayedSaveHeaders = () => oldDocument.authHeaders();
  expect(oldDocument.reportGenerationUrl("/api/projects/1/export?format=html")).toBe(
    "/api/projects/1/export?format=html&bn_generation=old-document",
  );
  reportWindow.__BRISTLENOSE_REPORT_GENERATION__ = "replacement-document";
  expect(delayedSaveHeaders()["X-Bristlenose-Report-Generation"]).toBe("old-document");
  vi.resetModules();
  const replacementDocument = await import("./api");
  expect(replacementDocument.authHeaders()["X-Bristlenose-Report-Generation"]).toBe("replacement-document");
  expect(delayedSaveHeaders()["X-Bristlenose-Report-Generation"]).toBe("old-document");
  expect(oldDocument.reportGenerationUrl("/api/projects/1/export")).toBe(
    "/api/projects/1/export?bn_generation=old-document",
  );
});

it("leaves ordinary and exported documents without a workspace generation", async () => {
  vi.resetModules();
  const { authHeaders } = await import("./api");
  expect(authHeaders()).not.toHaveProperty("X-Bristlenose-Report-Generation");
});
