import { useState, useRef, useMemo, useEffect, useCallback } from "react";
import { reportRequestsStopped } from "../utils/reportTransport";
import { reportGeneration } from "../utils/reportContext";
import { captureFieldCommit, captureReportDraft, discardReportDraft, type ReportFieldCommit } from "../utils/reportDrafts";
import { getTagBg, getGroupBg } from "../utils/colours";
import { Icon } from "./Icon";

/** Small closed-eye icon shown next to autocomplete suggestions whose codebook group is hidden. */
const EyeClosedIcon = (
  <Icon name="hide" px={12} decorative className="tag-suggest-hidden-icon" />
);

/** A codebook group with its tags, used for structured autocomplete. */
export interface TagVocabularyGroup {
  groupName: string;
  colourSet: string;
  tags: { name: string; colourIndex: number }[];
}

/** A single row in the filtered suggestion list (either a group header or a tag). */
interface SuggestRow {
  type: "header" | "tag";
  groupName: string;
  colourSet: string;
  /** Tag name (only for type=tag). */
  tagName?: string;
  /** Colour index within the group (only for type=tag). */
  colourIndex?: number;
}

interface TagInputProps {
  /** All known tag names for auto-suggest (flat list — backward compat). */
  vocabulary: string[];
  /** Enrolled parent context; each mounting gets a separate draft identity. */
  recoveryContext?: string;
  /** Structured vocabulary with group metadata. When provided, takes precedence over vocabulary. */
  groupedVocabulary?: TagVocabularyGroup[];
  /** Tags to exclude from suggestions (already on this target). */
  exclude?: string[];
  /** Lowercased tag names whose codebook groups are currently hidden (eye-toggled off). */
  hiddenTags?: Set<string>;
  /** Called when user commits a tag (Enter, suggestion click, blur with non-empty). */
  onCommit: (tagName: string, recovery?: ReportFieldCommit) => void;
  /** Called when user cancels (Escape, blur with empty). */
  onCancel: () => void;
  /** Called on Tab commit — consumer handles unmount→remount for rapid entry. */
  onCommitAndReopen?: (tagName: string, recovery?: ReportFieldCommit) => void;
  /** Placeholder text. */
  placeholder?: string;
  /** Maximum suggestions shown in dropdown. */
  maxSuggestions?: number;
  className?: string;
  "data-testid"?: string;
}

export function TagInput({
  vocabulary,
  recoveryContext,
  groupedVocabulary,
  exclude,
  hiddenTags,
  onCommit,
  onCancel,
  onCommitAndReopen,
  placeholder = "tag",
  maxSuggestions = 12,
  className,
  "data-testid": testId,
}: TagInputProps) {
  const [inputValue, setInputValue] = useState("");
  const [recoveryField] = useState(() => reportGeneration && recoveryContext
    ? `${recoveryContext}:tag-input:${crypto.randomUUID()}` : undefined);
  const cancel = useCallback(() => {
    if (reportRequestsStopped()) return;
    discardReportDraft(recoveryField);
    onCancel();
  }, [recoveryField, onCancel]);
  const commit = useCallback((value: string, reopen = false) => {
    if (reportRequestsStopped()) return;
    const recovery = captureFieldCommit(recoveryField, "", value);
    const callback = reopen && onCommitAndReopen ? onCommitAndReopen : onCommit;
    if (recovery) callback(value, recovery);
    else callback(value);
  }, [recoveryField, onCommit, onCommitAndReopen]);
  const [suggestIndex, setSuggestIndex] = useState(-1);
  const inputRef = useRef<HTMLInputElement>(null);
  const blurTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const boxRef = useRef<HTMLSpanElement>(null);
  const sizerRef = useRef<HTMLSpanElement>(null);
  const mountedRef = useRef(true);

  // Auto-focus on mount.
  useEffect(() => {
    mountedRef.current = true;
    inputRef.current?.focus();
    return () => {
      mountedRef.current = false;
      clearTimeout(blurTimer.current);
    };
  }, []);

  // ── Build flat filtered list (backward compat, used for ghost text + resolveValue) ──

  const filtered = useMemo(() => {
    const val = inputValue.trim().toLowerCase();
    if (!val) return [];
    const excSet = new Set((exclude ?? []).map((e) => e.toLowerCase()));
    return vocabulary
      .filter((name) => {
        const lower = name.toLowerCase();
        return lower.includes(val) && lower !== val && !excSet.has(lower);
      })
      .slice(0, maxSuggestions);
  }, [inputValue, vocabulary, exclude, maxSuggestions]);

  // ── Build grouped suggestion rows ──────────────────────────────────────

  const suggestRows = useMemo((): SuggestRow[] => {
    if (!groupedVocabulary || groupedVocabulary.length === 0) {
      // Flat mode: no headers, just tag rows.
      return filtered.map((name) => ({
        type: "tag" as const,
        groupName: "",
        colourSet: "",
        tagName: name,
        colourIndex: 0,
      }));
    }

    const val = inputValue.trim().toLowerCase();
    if (!val) return [];
    const excSet = new Set((exclude ?? []).map((e) => e.toLowerCase()));

    const rows: SuggestRow[] = [];
    let tagCount = 0;

    for (const group of groupedVocabulary) {
      const groupNameMatches = group.groupName.toLowerCase().includes(val);

      const matchingTags = group.tags.filter((t) => {
        const lower = t.name.toLowerCase();
        // Show tag if: tag name matches OR group name matches (show all tags in group).
        const matches = lower.includes(val) || groupNameMatches;
        return matches && lower !== val && !excSet.has(lower);
      });

      if (matchingTags.length === 0) continue;
      if (tagCount >= maxSuggestions) break;

      // Add group header.
      rows.push({
        type: "header",
        groupName: group.groupName,
        colourSet: group.colourSet,
      });

      // Add tag rows (up to remaining budget).
      const budget = maxSuggestions - tagCount;
      const tagsToShow = matchingTags.slice(0, budget);
      for (const t of tagsToShow) {
        rows.push({
          type: "tag",
          groupName: group.groupName,
          colourSet: group.colourSet,
          tagName: t.name,
          colourIndex: t.colourIndex,
        });
        tagCount++;
      }
    }

    return rows;
  }, [groupedVocabulary, filtered, inputValue, exclude, maxSuggestions]);

  // ── Flat list of selectable tag indices (skipping headers) ──────────────

  const selectableIndices = useMemo(() => {
    return suggestRows
      .map((row, i) => (row.type === "tag" ? i : -1))
      .filter((i) => i >= 0);
  }, [suggestRows]);

  // Map suggestIndex to the tag name at that position.
  const selectedTagName = useMemo(() => {
    if (suggestIndex < 0 || suggestIndex >= suggestRows.length) return null;
    const row = suggestRows[suggestIndex];
    return row.type === "tag" ? row.tagName ?? null : null;
  }, [suggestIndex, suggestRows]);

  // True when what is typed is, already, the full name of an existing tag.
  // Suggestions drop that exact row (below), so without this the ghost would
  // complete to a longer sibling ("trust" -> "trustworthiness") and Return
  // would apply a tag the researcher did not type, while blur applies what
  // they typed. An arrow-selected suggestion still wins (see resolveValue).
  const typedIsExistingTag = useMemo(() => {
    const val = inputValue.trim().toLowerCase();
    if (!val) return false;
    if (vocabulary.some((n) => n.toLowerCase() === val)) return true;
    return (groupedVocabulary ?? []).some((g) =>
      g.tags.some((t) => t.name.toLowerCase() === val),
    );
  }, [inputValue, vocabulary, groupedVocabulary]);

  // Ghost text: suffix of best prefix match.
  const ghostText = useMemo(() => {
    // Match and slice on the trimmed text: "tru " must not splice a stray
    // character into the completion (the commit uses the trimmed text too).
    const typed = inputValue.trim();
    const val = typed.toLowerCase();
    if (!val) return "";

    // All tag names from suggest rows (for ghost lookup).
    const tagNames = suggestRows
      .filter((r) => r.type === "tag")
      .map((r) => r.tagName!);

    // If a suggestion is highlighted, use that.
    if (selectedTagName && selectedTagName.toLowerCase().startsWith(val)) {
      return selectedTagName.substring(typed.length);
    }
    // A complete existing name is not a prefix to be completed.
    if (typedIsExistingTag) return "";
    // Otherwise find best prefix match from suggestions.
    const prefix = tagNames.find((n) => n.toLowerCase().startsWith(val));
    return prefix ? prefix.substring(typed.length) : "";
  }, [inputValue, selectedTagName, suggestRows, typedIsExistingTag]);

  // Auto-resize input box to fit typed text + ghost.
  useEffect(() => {
    if (!sizerRef.current || !boxRef.current) return;
    const fullText = inputValue + ghostText;
    sizerRef.current.textContent = fullText || placeholder;
    const w = Math.max(sizerRef.current.offsetWidth + 16, 48);
    boxRef.current.style.width = `${w}px`;
  }, [inputValue, ghostText, placeholder]);

  // Resolve the final value: highlighted suggestion wins over ghost text.
  // The user explicitly arrowed to a suggestion — that's their choice,
  // even if ghost text shows a different prefix-match completion.
  const resolveValue = useCallback((): string => {
    if (selectedTagName) {
      return selectedTagName;
    }
    if (ghostText) {
      return inputValue.trim() + ghostText;
    }
    return inputValue.trim();
  }, [inputValue, ghostText, selectedTagName]);

  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent) => {
      const selCount = selectableIndices.length;

      if (e.key === "ArrowRight" && ghostText) {
        e.preventDefault();
        const accepted = inputValue.trim() + ghostText;
        if (recoveryField) void captureReportDraft(recoveryField, "", accepted);
        setInputValue(accepted);
        setSuggestIndex(-1);
      } else if (e.key === "ArrowDown" && selCount > 0) {
        e.preventDefault();
        setSuggestIndex((prev) => {
          const curPos = selectableIndices.indexOf(prev);
          if (curPos < 0 || curPos >= selCount - 1) {
            // Wrap: go to first selectable, or -1 if at end.
            return curPos >= selCount - 1 ? -1 : selectableIndices[0];
          }
          return selectableIndices[curPos + 1];
        });
      } else if (e.key === "ArrowUp" && selCount > 0) {
        e.preventDefault();
        setSuggestIndex((prev) => {
          const curPos = selectableIndices.indexOf(prev);
          if (curPos <= 0) {
            // Wrap: go to last selectable, or -1 if at start.
            return curPos === 0 ? -1 : selectableIndices[selCount - 1];
          }
          return selectableIndices[curPos - 1];
        });
      } else if (e.key === "Enter") {
        e.preventDefault();
        e.stopPropagation();
        const val = resolveValue();
        if (val) {
          commit(val);
        } else {
          cancel();
        }
      } else if (e.key === "Tab") {
        e.preventDefault();
        const val = resolveValue();
        if (val) {
          if (onCommitAndReopen) {
            commit(val, true);
          } else {
            commit(val);
          }
        } else {
          cancel();
        }
      } else if (e.key === "Escape") {
        e.preventDefault();
        cancel();
      }
    },
    [selectableIndices, ghostText, inputValue, resolveValue, commit, cancel, onCommitAndReopen, recoveryField],
  );

  const handleBlur = useCallback(() => {
    clearTimeout(blurTimer.current);
    blurTimer.current = setTimeout(() => {
      if (!mountedRef.current) return;
      const val = inputValue.trim();
      if (val) {
        commit(val);
      } else {
        cancel();
      }
    }, 150);
  }, [inputValue, commit, cancel]);

  const handleSuggestionClick = useCallback(
    (name: string) => (e: React.MouseEvent) => {
      e.preventDefault();
      commit(name);
    },
    [commit],
  );

  const handleChange = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    if (recoveryField) void captureReportDraft(recoveryField, "", e.target.value);
    setInputValue(e.target.value);
    setSuggestIndex(-1);
  }, [recoveryField]);

  const classes = ["tag-input-wrap", className].filter(Boolean).join(" ");

  const hasSuggestions = suggestRows.some((r) => r.type === "tag");

  return (
    <span className={classes} data-testid={testId}>
      <span className="tag-input-box" ref={boxRef}>
        <input
          ref={inputRef}
          data-edit-key={recoveryField}
          data-edit-original={recoveryField ? "" : undefined}
          className="tag-input"
          type="text"
          placeholder={placeholder}
          value={inputValue}
          onChange={handleChange}
          onKeyDown={handleKeyDown}
          onBlur={handleBlur}
          onFocus={() => clearTimeout(blurTimer.current)}
        />
        <span className="tag-ghost-layer">
          <span className="tag-ghost-spacer">{inputValue}</span>
          <span className="tag-ghost">{ghostText}</span>
        </span>
      </span>
      <span className="tag-sizer" ref={sizerRef} />
      {hasSuggestions && (
        <div className="tag-suggest" data-testid={testId ? `${testId}-dropdown` : undefined}>
          {suggestRows.map((row, idx) => {
            if (row.type === "header") {
              return (
                <div
                  key={`header-${row.groupName}`}
                  className="tag-suggest-header"
                  style={{ background: getGroupBg(row.colourSet) }}
                  aria-hidden="true"
                >
                  {row.groupName}
                </div>
              );
            }
            const tagName = row.tagName!;
            const isActive = idx === suggestIndex;
            const bgColour = row.colourSet
              ? getTagBg(row.colourSet, row.colourIndex ?? 0)
              : undefined;
            return (
              // Pointer-select path for an autocomplete suggestion; keyboard selection is handled on the input via handleKeyDown.
              // eslint-disable-next-line jsx-a11y/no-static-element-interactions
              <div
                key={`${row.groupName}:${tagName}`}
                className={`tag-suggest-item${isActive ? " active" : ""}`}
                onMouseDown={handleSuggestionClick(tagName)}
                data-group={row.groupName || undefined}
              >
                <span
                  className="tag-suggest-pill"
                  style={bgColour ? { background: bgColour } : undefined}
                >
                  {tagName}
                </span>
                {hiddenTags?.has(tagName.toLowerCase()) && EyeClosedIcon}
              </div>
            );
          })}
        </div>
      )}
    </span>
  );
}
