/**
 * TagGroupCard — tinted group card with eye toggle, tag rows, and group total.
 *
 * Eye toggle state is read from SidebarStore (persisted to SQLite).
 * Checkbox changes go through to QuotesStore.tagFilter.
 *
 * @module TagGroupCard
 */

import { useCallback, useMemo } from "react";
import { useTranslation } from "react-i18next";
import type { CodebookTagResponse } from "../utils/types";
import { getTagBg, getTagBarColour } from "../utils/colours";
import { inSentimentOrder } from "../utils/sentimentOrder";
import { useSidebarSelector, type SidebarState } from "../contexts/SidebarStore";

const selectHiddenTagGroups = (s: SidebarState) => s.hiddenTagGroups;
import { EyeToggle } from "./EyeToggle";
import { TagRow } from "./TagRow";

interface TagGroupCardProps {
  name: string;
  subtitle: string;
  colourSet: string;
  tags: CodebookTagResponse[];
  groupBg: string;
  /** Tag counts keyed by lowercase tag name (from QuotesStore). */
  tagCounts: Record<string, number>;
  /** Tentative (pending autocode proposal) counts keyed by lowercase tag name. */
  tentativeCounts?: Record<string, number>;
  /** Set of unchecked lowercase tag names. */
  uncheckedSet: Set<string>;
  clearAll: boolean;
  onToggleTag: (tagName: string, checked: boolean) => void;
  /** Called when this group's eye toggle is clicked. */
  onToggleEye?: () => void;
  /** When true, skip the group header row (name, subtitle, group eye).
   *  Used for single-group frameworks where the framework disclosure
   *  already provides collapse + eye toggle, making the group header redundant. */
  hideGroupHeader?: boolean;
  /** Called when a tag badge is clicked to assign the tag to selected quotes. `tagId` is this
   *  row's tag: two tags in different groups can share a name. */
  onAssign?: (tagName: string, tagId?: number) => void;
  /** Whether quotes are selected (enables assign interaction on badges). */
  assignActive?: boolean;
  /** Set of tag names whose sidebar badges should flash. */
  flashingTags?: Set<string>;
  /** Called when a tag's bar area is clicked to solo that tag. */
  onSoloClick?: (tagName: string) => void;
  /** Lowercase name of the currently solo'd tag (for highlight). */
  soloTag?: string | null;
  /** The count a full bar stands for, when the caller scales several groups alike (one
   *  pixel width per quote across them). Omitted: this group's own largest count, so its
   *  longest bar fills the track. */
  maxCount?: number;
  /** Leave out the TOTAL row. */
  hideTotal?: boolean;
}

export function TagGroupCard({
  name,
  subtitle,
  colourSet,
  tags,
  groupBg,
  tagCounts,
  tentativeCounts,
  uncheckedSet,
  clearAll,
  onToggleTag,
  onToggleEye,
  hideGroupHeader,
  onAssign,
  assignActive,
  flashingTags,
  onSoloClick,
  soloTag,
  maxCount: sharedMax,
  hideTotal,
}: TagGroupCardProps) {
  const { t } = useTranslation();
  const hiddenTagGroups = useSidebarSelector(selectHiddenTagGroups);
  const isHidden = hiddenTagGroups.has(name);
  // Sentiment's rows in the Sessions grid's order (D15); every other group as it came.
  const rows = useMemo(() => inSentimentOrder(colourSet, tags), [colourSet, tags]);

  const handleEyeClick = useCallback((e: React.MouseEvent) => {
    e.stopPropagation();
    onToggleEye?.();
  }, [onToggleEye]);

  // Max count across tags in this group (for micro-bar scaling, including tentative),
  // unless the caller scales several groups to one shared count.
  const groupMax = useMemo(
    () => Math.max(0, ...tags.map((tag) => {
      const accepted = tagCounts[tag.name.toLowerCase()] ?? 0;
      const tentative = tentativeCounts?.[tag.name.toLowerCase()] ?? 0;
      return accepted + tentative;
    })),
    [tags, tagCounts, tentativeCounts],
  );
  const maxCount = sharedMax ?? groupMax;

  // Group total (sum of visible tag counts)
  const groupTotal = useMemo(
    () => tags.reduce((sum, tag) => sum + (tagCounts[tag.name.toLowerCase()] ?? 0), 0),
    [tags, tagCounts],
  );


  return (
    <div
      className={`tag-filter-group${isHidden ? " eye-hidden" : ""}`}
      style={{ background: groupBg }}
    >
      {!hideGroupHeader && (
        <div className="tag-filter-group-header-row">
          <div className="tag-filter-group-info">
            <div className="tag-filter-group-name">{name}</div>
            {subtitle && !isHidden && (
              <div className="tag-filter-group-subtitle">{subtitle}</div>
            )}
          </div>
          <EyeToggle
            open={!isHidden}
            onClick={handleEyeClick}
            className="group-eye"
            aria-label={isHidden ? t("tags.showGroup", { group: name }) : t("tags.hideGroup", { group: name })}
          />
        </div>
      )}
      {!isHidden && (
        <>
          <div className="tag-filter-group-tags">
            {rows.map((tag) => {
              const isChecked = !clearAll && !uncheckedSet.has(tag.name.toLowerCase());
              return (
                <TagRow
                  key={tag.id}
                  name={tag.name}
                  checked={isChecked}
                  count={tagCounts[tag.name.toLowerCase()] ?? 0}
                  tentativeCount={tentativeCounts?.[tag.name.toLowerCase()] ?? 0}
                  maxCount={maxCount}
                  badgeBg={getTagBg(colourSet, tag.colour_index)}
                  barColour={getTagBarColour(colourSet, tag.name)}
                  onToggle={onToggleTag}
                  onAssign={onAssign ? (name) => onAssign(name, tag.id) : undefined}
                  assignActive={assignActive}
                  flashing={flashingTags?.has(tag.name)}
                  onSoloClick={onSoloClick}
                  soloFocused={soloTag === tag.name.toLowerCase()}
                />
              );
            })}
          </div>
          {!hideTotal && tags.length > 1 && groupTotal > 0 && (
            <div className="group-total-row">
              <span className="group-total-label">{t("tags.total")}</span>
              <span className="group-total-count">{groupTotal}</span>
            </div>
          )}
        </>
      )}
    </div>
  );
}
