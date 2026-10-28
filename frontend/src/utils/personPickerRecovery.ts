/** One picker opening owns its buffers; unmounting is not cancellation. */
import { reportGeneration } from "./reportContext";
import { discardReportDraft } from "./reportDrafts";
import { PICKER_ROLES, type PickerRole } from "./personPicker";

export function personPickerDraftBase(sessionId: string, slot: string): string | undefined {
  return reportGeneration
    ? `person-picker:${encodeURIComponent(sessionId)}:${encodeURIComponent(slot)}:${crypto.randomUUID()}` : undefined;
}

export function pickerDraftField(base: string | undefined, kind: "rename" | PickerRole): string | undefined {
  return base ? `${base}:${kind}` : undefined;
}

export function discardPickerDrafts(base: string | undefined, keep?: string): void {
  for (const kind of ["rename", ...PICKER_ROLES] as const) {
    const field = pickerDraftField(base, kind);
    if (field && field !== keep) discardReportDraft(field);
  }
}
