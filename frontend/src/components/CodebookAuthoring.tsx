/**
 * The codebook's authoring apparatus — one implementation, two lenses.
 *
 * Add and delete a group; add, rename and delete a tag; drag a tag between
 * groups; drop a tag on another to merge. Extracted verbatim from
 * `islands/CodebookPanel.tsx` on 30 Aug 2026 so that `CodebookV2Page` renders
 * the same tree rather than a second one. The user's instruction was that v2
 * take the apparatus *directly* from the shipped implementation, and two
 * implementations of one behaviour drift from the day they ship.
 *
 * **This is a move, not a redesign.** Every class name, every confirmation, and
 * every absence of one is what the shipped lens already did — including the
 * details a test would not think to ask for:
 *
 * - Deleting a tag nothing points at skips the confirmation — a tag nobody
 *   used is not a loss worth a dialog. "Nothing" is both accepted quotes and
 *   pending AutoCode proposals; the second half was missing until 3 Sep 2026,
 *   so a tag with unreviewed proposals deleted them silently.
 * - Deleting an empty group skips it for the same reason: nothing to move.
 * - The floor group (`is_default`) has no delete button; a framework's groups
 *   have none either. Read-only is one predicate here (`isReadOnly`), so both
 *   lenses inherit the same rule instead of each deciding.
 * - The badge *text* is the rename affordance — not a dialog, not a pencil.
 * - The delete confirmations are absolute-positioned inside the group card
 *   (`.codebook-group .confirm-dialog`), not modal overlays. Only the merge
 *   confirmation is centred, because it names two groups' worth of tags.
 *
 * The CSS lives in `bristlenose/theme/organisms/codebook-panel.css` and was not
 * touched by the extraction: if a class here changes, that file has to change
 * with it, and the point of the move is that neither does.
 *
 * The handler cluster that drives all of this is `hooks/useCodebookAuthoring`.
 */

import { useCallback, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Badge } from "./Badge";
import { ConfirmDialog } from "./ConfirmDialog";
import { Dialog } from "./Dialog";
import { EditableText } from "./EditableText";
import { MicroBar } from "./MicroBar";
import { TagInput } from "./TagInput";
import { getBarColour, getGroupBg, getTagBarColour, getTagBg } from "../utils/colours";
import { inSentimentOrder } from "../utils/sentimentOrder";
import { isExportMode } from "../utils/exportData";
import { requestSoloTag } from "../contexts/SidebarStore";
import {
  focusCodebookGroup,
  focusCodebookTag,
  useCodebookCommand,
  useCodebookFocus,
  type GroupCapabilities,
} from "../contexts/CodebookFocusStore";
import type { TFunction } from "i18next";
import type { CodebookGroupResponse, CodebookTagResponse } from "../utils/types";
import { Icon } from "./Icon";
import { useLiveTagFlash } from "../contexts/AutoCodePlaybackView";

/**
 * A code's histogram bar and count — the same element the tag sidebar draws,
 * so it does the same thing: a click shows the Quotes lens with the tag
 * sidebar open and soloed on this code. Discovery from the codebook to the
 * quotes themselves. Inert at zero, where it would lead to an empty lens.
 */
function CodebookTagBar({
  tag,
  displayName,
  maxCount,
  colourSet,
}: {
  tag: CodebookTagResponse;
  displayName: string;
  maxCount: number;
  colourSet: string;
}) {
  const { t } = useTranslation();
  const barColour = getTagBarColour(colourSet, tag.name);
  const tentative = tag.tentative_count ?? 0;
  const live = tag.count > 0;

  const show = useCallback(
    (e: React.SyntheticEvent) => {
      // The row focuses the code on click; this is a different gesture.
      e.stopPropagation();
      requestSoloTag(tag.name);
      window.switchToTab?.("quotes");
    },
    [tag.name],
  );

  return (
    <span
      className={`tag-bar-area${live ? " tag-bar-area--link" : ""}`}
      role={live ? "button" : undefined}
      // role + tabIndex are conditional; the rule can't statically prove
      // role="button" makes this interactive.
      // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
      tabIndex={live ? 0 : undefined}
      aria-label={live ? t("codebook.showTaggedQuotes", { name: displayName }) : undefined}
      onClick={live ? show : undefined}
      onKeyDown={
        live
          ? (e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                show(e);
              }
            }
          : undefined
      }
      // Starting a drag here would carry the row; this is a link, not a handle.
      draggable={live ? true : undefined}
      onDragStart={live ? (e) => { e.preventDefault(); e.stopPropagation(); } : undefined}
    >
      {/* Fixed-width track, as in the tag sidebar's TagRow: bars end at one edge. */}
      <span className="tag-bar-track">
        {tentative > 0 ? (
          <MicroBar
            value={maxCount > 0 ? tag.count / maxCount : 0}
            tentativeValue={maxCount > 0 ? tentative / maxCount : 0}
            colour={barColour}
            title={`${tentative} tentative + ${tag.count} accepted`}
          />
        ) : live ? (
          <MicroBar value={maxCount > 0 ? tag.count / maxCount : 0} colour={barColour} />
        ) : null}
      </span>
      <span className="tag-count">{tag.count}</span>
    </span>
  );
}

interface TagRowProps {
  tag: CodebookTagResponse;
  maxCount: number;
  colourSet: string;
  groupId: number;
  groupCaps: GroupCapabilities;
  onRequestDelete: (tag: CodebookTagResponse) => void;
  onRenameTag: (tag: CodebookTagResponse, newName: string) => void;
  onDragStart: (tag: CodebookTagResponse, groupId: number) => void;
  onDragEnd: () => void;
  onMergeDrop: (targetTag: CodebookTagResponse) => void;
}

export function TagRow({
  tag,
  maxCount,
  colourSet,
  groupId,
  groupCaps,
  onRequestDelete,
  onRenameTag,
  onDragStart,
  onDragEnd,
  onMergeDrop,
}: TagRowProps) {
  const [isMergeTarget, setIsMergeTarget] = useState(false);
  const [isEditing, setIsEditing] = useState(false);
  const dragOverCount = useRef(0);
  const { focusedTagId } = useCodebookFocus();
  const isFocused = focusedTagId === tag.id;

  // Codes ▸ Rename Code is the twin of clicking the chip's name, so it opens
  // the same field the click opens rather than duplicating the edit path.
  useCodebookCommand(
    "renameTag",
    (c) => c.kind === "renameTag" && c.tagId === tag.id,
    () => setIsEditing(true),
  );
  // Delete Code routes through `onRequestDelete`, NOT `onDeleteTag` — that is
  // what decides whether this tag's removal needs confirming (it does, unless
  // the tag is on no quotes and has no pending proposals).
  useCodebookCommand(
    "deleteTag",
    (c) => c.kind === "deleteTag" && c.tagId === tag.id,
    () => onRequestDelete(tag),
  );

  // Clicking anywhere on the row focuses the code. `stopPropagation` is
  // load-bearing: the group card focuses itself on click, and
  // `focusCodebookGroup` clears `focusedTagId` (one cursor, not two), so
  // without this the bubble would immediately undo the focus just set.
  const handleRowClick = useCallback(
    (e: React.MouseEvent) => {
      e.stopPropagation();
      focusCodebookTag(tag.id, groupId, groupCaps);
    },
    [tag.id, groupId, groupCaps],
  );

  const handleDragStart = useCallback(
    (e: React.DragEvent) => {
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", String(tag.id));
      // Create a custom drag ghost from the badge only (not the whole row)
      const badge = (e.currentTarget as HTMLElement).querySelector(".badge");
      if (badge) {
        const ghost = badge.cloneNode(true) as HTMLElement;
        ghost.classList.add("drag-ghost");
        ghost.style.position = "fixed";
        ghost.style.top = "-1000px";
        document.body.appendChild(ghost);
        e.dataTransfer.setDragImage(ghost, ghost.offsetWidth / 2, ghost.offsetHeight / 2);
        // Clean up the clone after a frame
        requestAnimationFrame(() => document.body.removeChild(ghost));
      }
      onDragStart(tag, groupId);
    },
    [tag, groupId, onDragStart],
  );

  const handleDragOver = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
  }, []);

  const handleDragEnter = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    dragOverCount.current++;
    setIsMergeTarget(true);
  }, []);

  const handleDragLeave = useCallback(() => {
    dragOverCount.current--;
    if (dragOverCount.current <= 0) {
      dragOverCount.current = 0;
      setIsMergeTarget(false);
    }
  }, []);

  const handleDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      dragOverCount.current = 0;
      setIsMergeTarget(false);
      onMergeDrop(tag);
    },
    [tag, onMergeDrop],
  );

  const liveFlash = useLiveTagFlash(tag.id);
  const classes = [
    "tag-row",
    isMergeTarget ? "merge-target" : null,
    isFocused ? "bn-selected" : null,
  ].filter(Boolean).join(" ");

  return (
    // eslint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-static-element-interactions
    <div
      // Where a reopened study comes back to (decision #182; `useAnchorReporter`).
      id={`code-${tag.id}`}
      className={classes}
      draggable={!isEditing}
      onClick={handleRowClick}
      onDragStart={handleDragStart}
      onDragEnd={onDragEnd}
      onDragOver={handleDragOver}
      onDragEnter={handleDragEnter}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
    >
      <div className="tag-name-area">
        {isEditing ? (
          <EditableText
            as="span"
            value={tag.name}
            isEditing={true}
            trigger="external"
            className="badge tag-edit-inline"
            onCommit={(newName) => {
              setIsEditing(false);
              if (newName && newName !== tag.name) onRenameTag(tag, newName);
            }}
            onCancel={() => setIsEditing(false)}
          />
        ) : (
          <Badge
            text={tag.name}
            variant="deletable"
            colour={getTagBg(colourSet, tag.colour_index)}
            // Flashes as a running AutoCode lands an accepted tag on this code (D7).
            className={liveFlash ? "badge-accept-flash" : undefined}
            // Focus first, act second — the Finder / Things idiom, and the
            // reason a stray click on a filename does not drop you into an
            // edit field. Before this, one click both focused the code AND
            // opened its rename field, which had two costs: Codes ▸ Rename
            // Code could not be reached without already having performed it,
            // and every use of Delete Code began with an unrequested text
            // field the researcher then had to dismiss.
            //
            // The collision was created here, not inherited: click-to-rename
            // was unambiguous while the click meant one thing, and the focus
            // cursor gave it a second job.
            onClick={() => {
              if (isFocused) setIsEditing(true);
            }}
            onDelete={() => onRequestDelete(tag)}
          />
        )}
      </div>
      <CodebookTagBar tag={tag} displayName={tag.name} maxCount={maxCount} colourSet={colourSet} />
    </div>
  );
}

/**
 * The handlers a group column needs, as one bundle.
 *
 * Named and exported rather than inlined so that both lenses spread the *same*
 * object: `useCodebookAuthoring` returns exactly this shape, which makes it
 * impossible for one lens to wire a handler the other forgot. Two call sites
 * each listing ten props is how the two implementations this extraction exists
 * to prevent would grow back one prop at a time.
 */
export interface CodebookGroupHandlers {
  onUpdateGroup: (groupId: number, fields: { name?: string; subtitle?: string }) => void;
  onDeleteGroup: (group: CodebookGroupResponse) => void;
  onCreateTag: (name: string, groupId: number) => void;
  onDeleteTag: (tag: CodebookTagResponse) => void;
  onRenameTag: (tag: CodebookTagResponse, newName: string) => void;
  onDragStart: (tag: CodebookTagResponse, groupId: number) => void;
  onDragEnd: () => void;
  onDropTag: (groupId: number) => void;
  onMergeDrop: (targetTag: CodebookTagResponse) => void;
}

interface CodebookGroupColumnProps extends CodebookGroupHandlers {
  group: CodebookGroupResponse;
  allTagNames: string[];
  /** The count a full bar stands for, when the caller scales several groups alike. Omitted:
   *  this group's own largest count (accepted and pending). */
  maxCount?: number;
}

// Placeholder key — resolved at render time via t().

/**
 * Group subtitle with placeholder support.
 *
 * When the subtitle is empty, shows italic placeholder text.
 * On click-to-edit, immediately switches to normal text style
 * (removes placeholder class) and shows an empty field instead
 * of the placeholder hint. Uses external editing control so
 * we can track the editing state and adjust styling/value.
 */
export function GroupSubtitle({
  subtitle,
  onCommit,
}: {
  subtitle: string;
  onCommit: (text: string) => void;
}) {
  const { t } = useTranslation();
  const isEmpty = !subtitle;
  const [isEditing, setIsEditing] = useState(false);

  // When empty and not editing: show placeholder text with placeholder style.
  // When editing: show the actual subtitle (empty string if none) with normal style.
  const displayValue = isEmpty && !isEditing ? t("codebook.addSubtitle") : subtitle;
  const className = `group-subtitle${isEmpty && !isEditing ? " placeholder" : ""}`;

  return (
    // eslint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-static-element-interactions
    <div onClick={() => { if (!isEditing) setIsEditing(true); }}>
      <EditableText
        as="p"
        value={displayValue}
        isEditing={isEditing}
        trigger="external"
        className={className}
        onCommit={(text) => {
          setIsEditing(false);
          onCommit(text);
        }}
        onCancel={() => setIsEditing(false)}
      />
    </div>
  );
}

/**
 * What a tag delete is about to cost, as one line or two.
 *
 * Accepted quotes and pending proposals are counted separately and either can
 * be zero, so neither sentence can carry the other's number — a tag with 12
 * unreviewed proposals and no accepted quotes has plenty to lose and would
 * otherwise render a dialog that names nothing.
 */
function deleteTagBody(t: TFunction, tag: CodebookTagResponse): string {
  const tentative = tag.tentative_count ?? 0;
  return [
    tag.count > 0 ? t("codebook.tagOnQuotes", { count: tag.count }) : null,
    tentative > 0 ? t("codebook.tagProposalsDiscarded", { count: tentative }) : null,
  ].filter(Boolean).join(" ");
}

export function CodebookGroupColumn({
  group,
  allTagNames,
  onUpdateGroup,
  onDeleteGroup,
  onCreateTag,
  onDeleteTag,
  onRenameTag,
  onDragStart,
  onDragEnd,
  onDropTag,
  onMergeDrop,
  maxCount: sharedMax,
}: CodebookGroupColumnProps) {
  const { t } = useTranslation();
  const te = useTranslation("enums").t;
  const [isDragOver, setIsDragOver] = useState(false);
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);
  const [confirmingTag, setConfirmingTag] = useState<CodebookTagResponse | null>(null);
  const [isAddingTag, setIsAddingTag] = useState(false);
  const [isRenaming, setIsRenaming] = useState(false);
  const tagInputKey = useRef(0);
  const dragOverCount = useRef(0);

  // Translate built-in group labels (sentiment + uncategorised)
  const isSentiment = group.colour_set === "sentiment";
  const isUncategorised = group.name === "Uncategorised";
  const displayGroupName = isSentiment ? t("signals.sentiment")
    : isUncategorised ? t("codebook.uncategorised")
    : group.name;
  const displayGroupSubtitle = isSentiment ? t("signals.sentimentSubtitle")
    : isUncategorised ? t("codebook.uncategorisedSubtitle")
    : group.subtitle;

  const maxCount = sharedMax ?? Math.max(1, ...group.tags.map((tg) => tg.count + (tg.tentative_count ?? 0)));

  const handleDragOver = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
  }, []);

  const handleDragEnter = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    dragOverCount.current++;
    setIsDragOver(true);
  }, []);

  const handleDragLeave = useCallback(() => {
    dragOverCount.current--;
    if (dragOverCount.current <= 0) {
      dragOverCount.current = 0;
      setIsDragOver(false);
    }
  }, []);

  const handleDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      dragOverCount.current = 0;
      setIsDragOver(false);
      onDropTag(group.id);
    },
    [group.id, onDropTag],
  );

  const handleTagCommit = useCallback(
    (name: string) => {
      setIsAddingTag(false);
      if (name.trim()) onCreateTag(name.trim(), group.id);
    },
    [group.id, onCreateTag],
  );

  const handleTagCommitAndReopen = useCallback(
    (name: string) => {
      if (name.trim()) onCreateTag(name.trim(), group.id);
      // Increment key to force TagInput remount (fresh empty input)
      tagInputKey.current++;
      setIsAddingTag(true);
    },
    [group.id, onCreateTag],
  );

  const handleRequestDeleteTag = useCallback((tag: CodebookTagResponse) => {
    // `count` is accepted quotes only, so it is not the whole of "affects
    // nothing" — a tag with pending AutoCode proposals is on quotes the
    // researcher has not ruled on yet, and deleting it discards them.
    if (tag.count === 0 && (tag.tentative_count ?? 0) === 0) {
      onDeleteTag(tag);
    } else {
      setConfirmingTag(tag);
    }
  }, [onDeleteTag]);

  const handleRequestDeleteGroup = useCallback(() => {
    if (group.tags.length === 0) {
      // No tags to move — skip confirmation
      onDeleteGroup(group);
    } else {
      setShowDeleteConfirm(true);
    }
  }, [group, onDeleteGroup]);

  const isDefault = group.is_default;
  const isFramework = group.framework_id != null;
  // An exported report is a read-only reference ("the taxonomy we coded
  // against") — no server to persist codebook edits, so gate every authoring
  // affordance (rename/delete/add-tag/drag) the same way built-in groups are.
  const isReadOnly = isDefault || isFramework || isExportMode();

  // The two capabilities the menu dims on. They are NOT the same predicate —
  // the add-tag row below gates on `!isFramework` while rename/delete gate on
  // `isReadOnly`, so `Uncategorised` takes codes but cannot itself be renamed.
  const caps: GroupCapabilities = useMemo(
    () => ({ editable: !isReadOnly, acceptsTags: !isFramework && !isExportMode() }),
    [isReadOnly, isFramework],
  );

  const { focusedGroupId, focusedTagId } = useCodebookFocus();
  const isFocused = focusedGroupId === group.id;

  // Codes ▸ Rename Code Group / New Code are twins of clicking the title and
  // clicking "+ Add code" — so they open the same editors those clicks open.
  useCodebookCommand(
    "renameGroup",
    (c) => c.kind === "renameGroup" && c.groupId === group.id,
    () => setIsRenaming(true),
  );
  useCodebookCommand(
    "addTag",
    (c) => c.kind === "addTag" && c.groupId === group.id,
    () => setIsAddingTag(true),
  );
  // Likewise Delete Code Group goes through the request handler, so a group
  // with tags raises the same "these will move" confirmation the ✕ raises.
  useCodebookCommand(
    "deleteGroup",
    (c) => c.kind === "deleteGroup" && c.groupId === group.id,
    () => handleRequestDeleteGroup(),
  );

  const handleCardClick = useCallback(() => {
    focusCodebookGroup(group.id, caps);
  }, [group.id, caps]);

  const classes = [
    "codebook-group",
    isDragOver ? "drag-over" : null,
    // The card carries the wash only when the cursor is on the GROUP. With a
    // code focused the chip wears it, and two washes would read as two
    // cursors — which is the thing the whole model is careful not to have.
    isFocused && focusedTagId === null ? "bn-selected" : null,
  ].filter(Boolean).join(" ");

  return (
    // eslint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-static-element-interactions
    <div
      className={classes}
      style={{ backgroundColor: getGroupBg(group.colour_set) }}
      onClick={handleCardClick}
      onDragOver={handleDragOver}
      onDragEnter={handleDragEnter}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
    >
      <div className="group-header">
        <div className="group-title-area">
          <div className="group-title">
            {isReadOnly || isSentiment ? (
              <span className="group-title-text">{displayGroupName}</span>
            ) : (
              // `trigger="external"` rather than `"click"`: the menu item must
              // open the SAME field the click opens, and EditableText's own
              // click mode keeps its editing flag private.
              //
              // The span below does NOT reproduce click mode exactly, and an
              // earlier comment here claimed it did. Two real differences:
              // EditableText applied an inline `cursor: text` (restored in
              // codebook-panel.css instead), and it placed the caret at the
              // click point where this selects the whole name. The second is
              // a behaviour change on a field a researcher may want to tweak
              // rather than retype — accepted, because it matches the chip.
              //
              // Focus-then-rename, same as the chip: a first click focuses the
              // card, a second on the title opens the field. Keeping single-
              // click here while the chip took two would fork the two rename
              // affordances on one card.
              isRenaming ? (
                <EditableText
                  as="span"
                  value={group.name}
                  isEditing={true}
                  trigger="external"
                  className="group-title-text"
                  onCommit={(text) => {
                    setIsRenaming(false);
                    onUpdateGroup(group.id, { name: text });
                  }}
                  onCancel={() => setIsRenaming(false)}
                />
              ) : (
                // eslint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-static-element-interactions
                <span
                  className="group-title-text group-title-text--editable"
                  onClick={() => {
                    if (isFocused) setIsRenaming(true);
                  }}
                >
                  {group.name}
                </span>
              )
            )}
          </div>
          {isReadOnly || isSentiment ? (
            <p className="group-subtitle">{displayGroupSubtitle}</p>
          ) : (
            <GroupSubtitle
              subtitle={group.subtitle}
              onCommit={(text) => onUpdateGroup(group.id, { subtitle: text })}
            />
          )}
        </div>
        {!isReadOnly && (
          <button
            className="group-close"
            onClick={handleRequestDeleteGroup}
            aria-label={t("codebook.deleteGroupAriaLabel", { name: group.name })}
          >
            <Icon name="close" decorative />
          </button>
        )}
      </div>

      <div className="tag-list">
        {/* Sentiment's rows in the Sessions grid's order (D15); every other group as it came. */}
        {inSentimentOrder(group.colour_set, group.tags).map((tag) => {
          const tagDisplayName = isSentiment
            ? te(`sentiment.${tag.name}`, { defaultValue: tag.name })
            : tag.name;
          return isFramework ? (
            <div key={tag.id} id={`code-${tag.id}`} className="tag-row">
              <div className="tag-name-area">
                <Badge
                  text={tagDisplayName}
                  variant="readonly"
                  colour={getTagBg(group.colour_set, tag.colour_index)}
                />
              </div>
              <CodebookTagBar
                tag={tag}
                displayName={tagDisplayName}
                maxCount={maxCount}
                colourSet={group.colour_set}
              />
            </div>
          ) : (
            <TagRow
              key={tag.id}
              tag={tag}
              maxCount={maxCount}
              colourSet={group.colour_set}
              groupId={group.id}
              groupCaps={caps}
              onRequestDelete={handleRequestDeleteTag}
              onRenameTag={onRenameTag}
              onDragStart={onDragStart}
              onDragEnd={onDragEnd}
              onMergeDrop={onMergeDrop}
            />
          );
        })}
      </div>

      {group.total_quotes > 0 && (
        <div className="group-total-row">
          <span className="group-total-label">{t("codebook.total")}</span>
          <span className="group-total-count">{group.total_quotes}</span>
        </div>
      )}

      {!isFramework && (isAddingTag ? (
        <div className="tag-add-row">
          <TagInput
            key={tagInputKey.current}
            vocabulary={[]}
            exclude={allTagNames}
            onCommit={handleTagCommit}
            onCommitAndReopen={handleTagCommitAndReopen}
            onCancel={() => setIsAddingTag(false)}
          />
        </div>
      ) : (
        <div
          className="tag-add-row"
          role="button"
          tabIndex={0}
          onClick={() => setIsAddingTag(true)}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              setIsAddingTag(true);
            }
          }}
        >
          <span className="tag-add-badge">{t("codebook.addTag")}</span>
        </div>
      ))}

      {/* Tag-delete confirmation — rendered at group level for correct positioning */}
      {confirmingTag && (
        <ConfirmDialog
          title={t("codebook.deleteTagTitle", { name: confirmingTag.name })}
          body={<span>{deleteTagBody(t, confirmingTag)}</span>}
          confirmLabel={t("buttons.delete")}
          variant="danger"
          accentColour={getBarColour(group.colour_set)}
          onConfirm={() => {
            const tag = confirmingTag;
            setConfirmingTag(null);
            onDeleteTag(tag);
          }}
          onCancel={() => setConfirmingTag(null)}
        />
      )}

      {/* Group-delete confirmation */}
      {showDeleteConfirm && !isReadOnly && (
        <ConfirmDialog
          title={t("codebook.deleteGroupTitle", { name: group.name })}
          body={
            group.tags.length > 0
              ? <span>{t("codebook.tagsWillMove", { count: group.tags.length })}</span>
              : undefined
          }
          confirmLabel={t("codebook.deleteGroup")}
          variant="danger"
          accentColour={getBarColour(group.colour_set)}
          onConfirm={() => {
            setShowDeleteConfirm(false);
            onDeleteGroup(group);
          }}
          onCancel={() => setShowDeleteConfirm(false)}
        />
      )}
    </div>
  );
}

/**
 * The new-group card, which is also a drop target.
 *
 * Dropping a tag here creates the group *and* moves the tag in one gesture —
 * `onDropNewGroup` owns both calls, so the placeholder does not know it is
 * doing two things.
 *
 * The export-mode gate moved inside the component with the markup: creating a
 * group needs a server, and an exported report has none. Hidden rather than
 * disabled, which is the house pattern for export mode.
 */
export function NewGroupPlaceholder({
  onCreateGroup,
  onDropNewGroup,
}: {
  onCreateGroup: () => void;
  onDropNewGroup: (e: React.DragEvent) => void;
}) {
  const { t } = useTranslation();
  if (isExportMode()) return null;
  return (
    <div
      className="codebook-group new-group-placeholder"
      role="button"
      tabIndex={0}
      onClick={onCreateGroup}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onCreateGroup();
        }
      }}
      onDragOver={(e) => { e.preventDefault(); e.dataTransfer.dropEffect = "move"; }}
      onDrop={onDropNewGroup}
    >
      <span className="new-group-icon"><Icon name="add" decorative /></span>
      <span className="new-group-label">{t("codebook.newGroup")}</span>
    </div>
  );
}

/**
 * The merge confirmation — the one dialog here that is *not* inline in a card.
 *
 * It names two tags that may sit in different groups, and it says what the act
 * costs ("all quotes tagged X will be retagged Y. This cannot be undone."), so
 * it is centred over the lens rather than covering one card. Renders nothing
 * when there is no pending merge, so both lenses carry the same single line.
 */
export function MergeConfirm({
  pending,
  onConfirm,
  onCancel,
}: {
  pending: { source: CodebookTagResponse; target: CodebookTagResponse } | null;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  if (!pending) return null;
  const title = t("codebook.mergeTitle", { source: pending.source.name, target: pending.target.name });
  return (
    <Dialog open onClose={onCancel} className="confirm-dialog-modal" testId="bn-merge-confirm" label={title}>
      <ConfirmDialog
        title={title}
        body={
          <span
            dangerouslySetInnerHTML={{
              // Tag names are user data and the global config turns escaping off (React
              // escapes JSX): this string goes to innerHTML, so escape here.
              __html: t("codebook.mergeBody", {
                source: pending.source.name,
                target: pending.target.name,
                interpolation: { escapeValue: true },
              }),
            }}
          />
        }
        confirmLabel={t("codebook.merge")}
        variant="primary"
        onConfirm={onConfirm}
        onCancel={onCancel}
      />
    </Dialog>
  );
}

/**
 * The refused-rename notice — Finder's model: the name is already taken, OK,
 * and the title has already snapped back (the write never happened, so the
 * display never left the stored name). An acknowledgement rather than a
 * choice, hence one button. Renders nothing when there is no clash, so the
 * lens carries a single line, same as `MergeConfirm`.
 */
export function NameClashDialog({
  name,
  onDismiss,
}: {
  name: string | null;
  onDismiss: () => void;
}) {
  const { t } = useTranslation();
  if (name === null) return null;
  const title = t("codebook.nameTaken", { name });
  return (
    <Dialog open onClose={onDismiss} className="confirm-dialog-modal" testId="bn-name-clash" label={title}>
      <ConfirmDialog
        title={title}
        confirmLabel={t("buttons.ok")}
        variant="primary"
        hideCancel
        onConfirm={onDismiss}
        onCancel={onDismiss}
      />
    </Dialog>
  );
}
