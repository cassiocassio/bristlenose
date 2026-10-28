import { useRef, useEffect, useCallback, useState } from "react";
import { isExportMode } from "../utils/exportData";
import { discardReportDraft } from "../utils/reportDrafts";
import { reportRequestsStopped } from "../utils/reportTransport";
import { reportGeneration } from "../utils/reportContext";
import { sameWords } from "../utils/sameWords";

const srOnlyStyle: React.CSSProperties = {
  position: "absolute",
  width: 1,
  height: 1,
  padding: 0,
  margin: -1,
  overflow: "hidden",
  clip: "rect(0,0,0,0)",
  whiteSpace: "nowrap",
  border: 0,
};

interface EditableTextProps {
  value: string;
  originalValue?: string;
  isEditing?: boolean;
  committed?: boolean;
  onCommit: (newValue: string, saveToken?: string) => void;
  onCancel: () => void;
  trigger?: "external" | "click";
  as?: "span" | "p";
  className?: string;
  committedClassName?: string;
  /**
   * Shown (muted/italic via `placeholderClassName`) when the field is empty and
   * not being edited — a display-only hint, like a PowerPoint title placeholder.
   * It is never the edit buffer and never the commit baseline: clicking to edit
   * opens an empty field, and committing an untouched placeholder is a no-op.
   */
  placeholder?: string;
  placeholderClassName?: string;
  "data-testid"?: string;
  "data-edit-key"?: string;
  /** When true (set synchronously by a parent), blur is suppressed. */
  suppressBlurRef?: React.RefObject<boolean>;
  /**
   * Display text, where a change only in spacing is no edit (decision #30):
   * leaving it with the same words as it showed, or as the original, cancels.
   * Off for names matched as typed (codebook tags and groups).
   */
  spacingIsNoEdit?: boolean;
}

export function EditableText({
  value,
  originalValue,
  isEditing: isEditingProp,
  committed = false,
  onCommit,
  onCancel,
  trigger = "external",
  as: Tag = "span",
  className,
  committedClassName = "edited",
  placeholder,
  placeholderClassName,
  "data-testid": testId,
  "data-edit-key": editKey,
  suppressBlurRef,
  spacingIsNoEdit = false,
}: EditableTextProps) {
  const ref = useRef<HTMLElement>(null);
  const awaitingSave = useRef<{ text: string; token: string } | null>(null);
  const [internalEditing, setInternalEditing] = useState(false);
  const [announcement, setAnnouncement] = useState("");
  const clickCoordsRef = useRef<{ x: number; y: number } | null>(null);

  const isEditing = trigger === "click" ? internalEditing : (isEditingProp ?? false);

  const baseline = originalValue ?? value;

  const finishEdit = useCallback(
    (newText: string) => {
      if (reportRequestsStopped()) return;
      if (trigger === "click") setInternalEditing(false);
      const unchanged = spacingIsNoEdit
        ? sameWords(newText, value) || sameWords(newText, baseline)
        : newText === baseline;
      if (!unchanged) {
        if (reportGeneration && editKey) {
          const token = crypto.randomUUID();
          awaitingSave.current = { text: newText, token };
          setAnnouncement("");
          onCommit(newText, token);
        } else {
          setAnnouncement("Saved");
          onCommit(newText);
        }
      } else {
        awaitingSave.current = null;
        setAnnouncement("Cancelled");
        discardReportDraft(editKey);
        onCancel();
      }
    },
    [trigger, baseline, value, spacingIsNoEdit, onCommit, onCancel, editKey],
  );

  useEffect(() => {
    if (!reportGeneration || !editKey) return;
    const saved = (event: Event) => {
      const detail = (event as CustomEvent<{ field: string; text: string | null; saveToken?: string }>).detail;
      if (detail?.field === editKey && awaitingSave.current !== null
          && detail.text === awaitingSave.current.text && detail.saveToken === awaitingSave.current.token) {
        awaitingSave.current = null;
        setAnnouncement("Saved");
      }
    };
    document.addEventListener("bn:report-edit-saved", saved);
    return () => document.removeEventListener("bn:report-edit-saved", saved);
  }, [editKey]);

  // Announce edit mode entry to screen readers.
  useEffect(() => {
    if (isEditing) {
      awaitingSave.current = null;
      setAnnouncement("Editing");
    }
  }, [isEditing]);

  // When entering edit mode: focus, set text content, place caret.
  useEffect(() => {
    if (!isEditing || !ref.current) return;
    const el = ref.current;
    el.textContent = value;
    el.focus();

    // If we have click coordinates, place caret at the click position.
    // Otherwise (external trigger), select all text.
    const coords = clickCoordsRef.current;
    if (coords) {
      clickCoordsRef.current = null;
      try {
        let range: Range | null = null;
        if (document.caretRangeFromPoint) {
          range = document.caretRangeFromPoint(coords.x, coords.y);
        } else if ("caretPositionFromPoint" in document) {
          const pos = (document as unknown as { caretPositionFromPoint: (x: number, y: number) => { offsetNode: Node; offset: number } }).caretPositionFromPoint(coords.x, coords.y);
          if (pos) {
            range = document.createRange();
            range.setStart(pos.offsetNode, pos.offset);
            range.collapse(true);
          }
        }
        if (range) {
          const sel = window.getSelection();
          if (sel) {
            sel.removeAllRanges();
            sel.addRange(range);
          }
        }
      } catch {
        // Fallback: caret at end (focus already placed above)
      }
    } else {
      const range = document.createRange();
      range.selectNodeContents(el);
      const sel = window.getSelection();
      if (sel) {
        sel.removeAllRanges();
        sel.addRange(range);
      }
    }
    // Only run when isEditing flips — not when value changes during editing.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isEditing]);

  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent) => {
      if (!isEditing || reportRequestsStopped()) return;
      if (e.key === "Escape") {
        e.preventDefault();
        if (trigger === "click") setInternalEditing(false);
        awaitingSave.current = null;
        setAnnouncement("Cancelled");
        discardReportDraft(editKey);
        onCancel();
      } else if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        const newText = ref.current?.textContent?.trim() ?? "";
        finishEdit(newText);
      }
    },
    [isEditing, trigger, onCancel, finishEdit, editKey],
  );

  const handleBlur = useCallback(() => {
    if (!isEditing || reportRequestsStopped()) return;
    if (suppressBlurRef?.current) return;
    const newText = ref.current?.textContent?.trim() ?? "";
    finishEdit(newText);
  }, [isEditing, finishEdit, suppressBlurRef]);

  const handleClick = useCallback(
    (e: React.MouseEvent) => {
      if (isExportMode() || reportRequestsStopped()) return; // Read-only in exported reports
      if (trigger === "click" && !internalEditing) {
        clickCoordsRef.current = { x: e.clientX, y: e.clientY };
        setInternalEditing(true);
      }
    },
    [trigger, internalEditing],
  );

  const showPlaceholder = !isEditing && !value && !!placeholder;

  const classes = [
    className,
    committed && committedClassName,
    showPlaceholder && placeholderClassName,
  ]
    .filter(Boolean)
    .join(" ") || undefined;

  const style = trigger === "click" && !isEditing && !isExportMode()
    ? { cursor: "text" as const }
    : undefined;

  return (
    <>
      <Tag
        ref={ref as React.Ref<never>}
        className={classes}
        style={style}
        contentEditable={isEditing || undefined}
        suppressContentEditableWarning={isEditing}
        onKeyDown={isEditing ? handleKeyDown : undefined}
        onBlur={isEditing ? handleBlur : undefined}
        onClick={trigger === "click" ? handleClick : undefined}
        data-testid={testId}
        data-edit-key={editKey}
        role={isEditing ? "textbox" : undefined}
        aria-label={isEditing ? "Edit text" : undefined}
      >
        {isEditing ? undefined : showPlaceholder ? placeholder : value}
      </Tag>
      <span aria-live="assertive" aria-atomic="true" style={srOnlyStyle}>
        {announcement}
      </span>
    </>
  );
}
