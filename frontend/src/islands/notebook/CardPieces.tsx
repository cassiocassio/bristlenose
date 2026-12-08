/**
 * A generated card made the researcher's own, in the notebook (owner, 8 Dec
 * 2026; docs/design-notebook-editing-generated.md §0, §6). Any card opts in by
 * wrapping itself in <CardPieces> and its parts in <Piece> and <PieceText>:
 *
 * - a <Piece> under the pointer is outlined and shows its own × (one at a
 *   time); the × blows it away (utils/dissolve.ts) and the block hides it;
 * - a <PieceText> is editable where it stands on a click: Return keeps, Escape
 *   puts the words back, leaving it keeps; no field is drawn round it;
 * - one Revert, top right, takes the whole card back to the generated one;
 * - every removal, edit and Revert is one step of Edit ▸ Undo (`UndoStore`,
 *   which the notebook's one timeline already reads).
 *
 * Nothing here knows what a signal is: the card names its piece ids, and the
 * block keeps its version (`cardVersion.ts`, stored as `notebook_blocks.card`).
 */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useMemo,
  useId,
  useRef,
  useState,
  type ElementType,
  type ReactNode,
} from "react";
import { useTranslation } from "react-i18next";
import { Icon } from "../../components/Icon";
import { pushUndo } from "../../contexts/UndoStore";
import { dissolve, undissolve } from "../../utils/dissolve";
import { isEdited, isHidden, sameVersion, textOf, withHidden, withText, type CardVersion } from "./cardVersion";

/** Undo names (`undo.undo.<name>`); the notebook's strings carry them. */
export type PieceUndoName = "removePiece" | "editPiece" | "revertCard";

interface PiecesApi {
  version: CardVersion | null;
  editable: boolean;
  /** Whether the card can still be changed, read when a late act lands. */
  isEditable: () => boolean;
  /** Pieces drawn now, so the last one cannot be removed. */
  register: (id: string) => () => void;
  /** Pieces drawn and not on their way out: what a removal may leave. */
  staying: number;
  leaving: (id: string, going: boolean) => void;
  /** Change the version from the current one, as one undo step. */
  change: (next: (current: CardVersion | null) => CardVersion | null, name: PieceUndoName) => void;
  /** Where focus goes once a piece it was in has gone. */
  focusCard: () => void;
  arriving: ReadonlySet<string>;
}

const PiecesContext = createContext<PiecesApi | null>(null);

export interface CardPiecesProps {
  /** The block's own version of the card; null is as generated. */
  version: CardVersion | null;
  /** Keep a new version. Keyed by block, not by this card's instance: a node
   *  view remounts (a move, an undone deletion, a live follow), and an undo
   *  step recorded before must still reach the block (review, 8 Dec). */
  onChange: (next: CardVersion | null) => void;
  /** Read-only notebook, or an export: the card as the version says, no controls. */
  readOnly?: boolean;
  className?: string;
  children: ReactNode;
}

export function CardPieces({ version, onChange, readOnly, className, children }: CardPiecesProps) {
  const { t } = useTranslation("notebook");
  const root = useRef<HTMLDivElement | null>(null);
  // Undo and redo run later, against whatever the block's setter is then.
  const onChangeRef = useRef(onChange);
  const editableRef = useRef(!readOnly);
  useLayoutEffect(() => {
    onChangeRef.current = onChange;
    editableRef.current = !readOnly;
  });
  const shown = useRef(new Set<string>());
  const going = useRef(new Set<string>());
  // How many pieces may still go: state, so a last piece shows no ×.
  const [staying, setStaying] = useState(0);
  const recount = useCallback(() => {
    setStaying([...shown.current].filter((id) => !going.current.has(id)).length);
  }, []);
  const register = useCallback(
    (id: string) => {
      shown.current.add(id);
      recount();
      return () => {
        shown.current.delete(id);
        going.current.delete(id);
        recount();
      };
    },
    [recount],
  );
  const leaving = useCallback(
    (id: string, on: boolean) => {
      if (on) going.current.add(id);
      else going.current.delete(id);
      recount();
    },
    [recount],
  );
  // Pieces that come back (undo, Revert) arrive rather than pop in: the
  // version before this one, held as state (React's "adjust on a prop change").
  const [prev, setPrev] = useState(version);
  const [arriving, setArriving] = useState<ReadonlySet<string>>(() => new Set());
  if (prev !== version) {
    setPrev(version);
    setArriving(new Set((prev?.hidden ?? []).filter((id) => !isHidden(version, id))));
  }
  // The version an act changes from. Moved on at once by each act, so two acts
  // before the next render (an edit kept during a dissolve) compose (review).
  const current = useRef(version);
  useEffect(() => {
    current.current = version;
  }, [version]);

  const change = useCallback((make: (cur: CardVersion | null) => CardVersion | null, name: PieceUndoName) => {
    if (!editableRef.current) return;
    const was = current.current;
    const next = make(was);
    if (sameVersion(was, next)) return;
    current.current = next;
    onChangeRef.current(next);
    pushUndo({
      action: name,
      undo: () => onChangeRef.current(was),
      redo: () => onChangeRef.current(next),
    });
  }, []);
  const api = useMemo<PiecesApi>(
    () => ({
      version,
      editable: !readOnly,
      isEditable: () => editableRef.current,
      register,
      staying,
      leaving,
      change,
      focusCard: () => root.current?.focus({ preventScroll: true }),
      arriving,
    }),
    [version, readOnly, register, staying, leaving, change, arriving],
  );
  const changed = version !== null;
  return (
    <PiecesContext.Provider value={api}>
      <div
        ref={root}
        // Holds focus when the piece that had it is removed.
        tabIndex={-1}
        className={`bn-pieces${readOnly ? "" : " bn-pieces-editable"}${className ? ` ${className}` : ""}`}
      >
        {changed && !readOnly ? (
          <button
            type="button"
            className="action-btn undo-btn visible bn-piece-revert"
            aria-label={t("revertCard")}
            title={t("revertCard")}
            onClick={() => change(() => null, "revertCard")}
          >
            <Icon name="revert" decorative />
          </button>
        ) : null}
        {children}
      </div>
    </PiecesContext.Provider>
  );
}

export interface PieceProps {
  /** The piece's id in the block's version (stable across re-analysis where it can be). */
  id: string;
  as?: ElementType;
  className?: string;
  children: ReactNode;
}

/** A removable piece of a card. Outside <CardPieces> it draws as it is. */
export function Piece({ id, as: Tag = "div", className, children }: PieceProps) {
  const ctx = useContext(PiecesContext);
  const { t } = useTranslation("notebook");
  const ref = useRef<HTMLElement | null>(null);
  const domId = `bn-piece-${useId().replace(/:/g, "")}`;
  const goingNow = useRef(false);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  const hidden = ctx ? isHidden(ctx.version, id) : false;
  const register = ctx?.register;
  useEffect(() => (register && !hidden ? register(id) : undefined), [register, id, hidden]);
  if (!ctx) return <Tag className={className}>{children}</Tag>;
  if (hidden) return null;
  const remove = () => {
    const el = ref.current;
    // Never the last piece that will be left, counting those already going.
    if (!el || goingNow.current || ctx.staying <= 1) return;
    goingNow.current = true;
    ctx.leaving(id, true);
    const hadFocus = el.contains(document.activeElement);
    void dissolve(el).then(() => {
      goingNow.current = false;
      ctx.leaving(id, false);
      // The card went away, or became read-only, meanwhile: nothing is removed.
      if (!alive.current || !ctx.isEditable()) {
        if (el.isConnected) undissolve(el);
        return;
      }
      if (hadFocus) ctx.focusCard();
      ctx.change((cur) => withHidden(cur, id, true), "removePiece");
    });
  };
  const cls = ["bn-piece", ctx.arriving.has(id) ? "bn-piece-arriving" : "", className ?? ""].filter(Boolean).join(" ");
  return (
    <Tag ref={ref} id={domId} className={cls} data-piece={id}>
      {ctx.editable && ctx.staying > 1 ? (
        <button
          type="button"
          className="bn-piece-remove"
          aria-label={t("removePiece")}
          // Which piece: its words, read after the name.
          aria-describedby={domId}
          title={t("removePiece")}
          onClick={(e) => {
            e.stopPropagation();
            remove();
          }}
        >
          <Icon name="close" decorative />
        </button>
      ) : null}
      {children}
    </Tag>
  );
}

/** The character offset in `el`'s text at a point, for putting the caret where
 *  the click was once the words become editable. */
function offsetAt(el: HTMLElement, x: number, y: number): number | null {
  const doc = el.ownerDocument as Document & {
    caretRangeFromPoint?: (x: number, y: number) => Range | null;
    caretPositionFromPoint?: (x: number, y: number) => { offsetNode: Node; offset: number } | null;
  };
  let node: Node | null = null;
  let offset = 0;
  const pos = doc.caretPositionFromPoint?.(x, y);
  if (pos) {
    node = pos.offsetNode;
    offset = pos.offset;
  } else {
    const range = doc.caretRangeFromPoint?.(x, y);
    if (range) {
      node = range.startContainer;
      offset = range.startOffset;
    }
  }
  if (!node || !el.contains(node)) return null;
  const pre = doc.createRange();
  pre.selectNodeContents(el);
  pre.setEnd(node, offset);
  return pre.toString().length;
}

function placeCaret(el: HTMLElement, at: number | null): void {
  const text = el.firstChild;
  const sel = el.ownerDocument.getSelection();
  if (!sel) return;
  const range = el.ownerDocument.createRange();
  if (text && text.nodeType === Node.TEXT_NODE) {
    const n = Math.min(at ?? text.textContent!.length, text.textContent!.length);
    range.setStart(text, n);
  } else {
    range.selectNodeContents(el);
    range.collapse(false);
  }
  range.collapse(true);
  sel.removeAllRanges();
  sel.addRange(range);
}

export interface PieceTextProps {
  id: string;
  /** The generated words, as plain text: what an edit starts from and Revert returns to. */
  generated: string;
  /** How the generated words draw at rest, if richer than plain text (a highlight). */
  children?: ReactNode;
  as?: ElementType;
  className?: string;
}

/** Words of a card the researcher may change where they stand. */
export function PieceText({ id, generated, children, as: Tag = "span", className }: PieceTextProps) {
  const ctx = useContext(PiecesContext);
  const ref = useRef<HTMLElement | null>(null);
  const [editing, setEditing] = useState<{ at: number | null } | null>(null);
  // Return keeps the words and then leaves the field, whose blur would keep
  // them a second time (two undo steps for one edit): one finish per edit.
  const open = useRef(false);
  // After Return or Escape the focus stays on the words, not on the page.
  const refocus = useRef(false);
  useLayoutEffect(() => {
    if (editing || !refocus.current) return;
    refocus.current = false;
    ref.current?.focus({ preventScroll: true });
  }, [editing]);
  const words = ctx ? textOf(ctx.version, id, generated) : generated;
  const edited = ctx ? isEdited(ctx.version, id) : false;

  // Editing: the element's words are the browser's, not React's, until kept.
  useLayoutEffect(() => {
    const el = ref.current;
    if (!editing || !el) return;
    el.textContent = words;
    el.focus();
    placeCaret(el, editing.at);
    // Only on entering: the words are the browser's from here.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editing]);

  if (!ctx) return <Tag className={className}>{children ?? generated}</Tag>;

  const start = (at: number | null) => {
    if (!ctx.editable || editing) return;
    open.current = true;
    setEditing({ at });
  };
  const finish = (keep: boolean) => {
    const el = ref.current;
    if (!open.current || !el) return;
    open.current = false;
    const typed = (el.textContent ?? "").replace(/\s+/g, " ");
    setEditing(null);
    if (keep) ctx.change((cur) => withText(cur, id, typed, generated), "editPiece");
  };
  const cls = ["bn-piece-text", className ?? ""].filter(Boolean).join(" ");
  // A key per state: the editing element's words are the browser's, so it is
  // never the element React drew at rest. Shared, leaving it would put React's
  // children beside the browser's text (review: words drawn twice).
  if (editing) {
    return (
      <Tag
        key="editing"
        ref={ref}
        className={cls}
        data-piece-text={id}
        contentEditable="true"
        suppressContentEditableWarning
        role="textbox"
        aria-multiline="false"
        onBlur={() => finish(true)}
        onKeyDown={(e: React.KeyboardEvent) => {
          // Return and Escape are the field's, never the page's (or the notebook
          // would select the block, or leave it).
          // An input method's own Return (Japanese, Chinese, Korean) confirms a
          // word: WebKit sends it after compositionend, as keyCode 229
          // (QuoteCard.tsx, review 21 Nov finding 7).
          const composing = e.nativeEvent.isComposing || e.nativeEvent.keyCode === 229;
          if (composing) return;
          if (e.key === "Enter") {
            // Kept, and the focus stays on the words (their resting element).
            e.preventDefault();
            e.stopPropagation();
            refocus.current = true;
            finish(true);
          } else if (e.key === "Escape") {
            e.preventDefault();
            e.stopPropagation();
            refocus.current = true;
            finish(false);
          }
        }}
        onPaste={(e: React.ClipboardEvent) => {
          // Plain words only, on one line.
          e.preventDefault();
          const text = e.clipboardData.getData("text/plain").replace(/\s+/g, " ");
          document.execCommand("insertText", false, text);
        }}
        onDrop={(e: React.DragEvent) => e.preventDefault()}
      />
    );
  }
  return (
    <Tag
      key="resting"
      ref={ref}
      className={cls}
      data-piece-text={id}
      data-edited={edited || undefined}
      tabIndex={ctx.editable ? 0 : undefined}
      onClick={(e: React.MouseEvent) => {
        // A link or a control inside the words keeps its own click.
        if ((e.target as HTMLElement).closest("a, button")) return;
        if (window.getSelection()?.toString()) return;
        start(ref.current ? offsetAt(ref.current, e.clientX, e.clientY) : null);
      }}
      onKeyDown={(e: React.KeyboardEvent) => {
        if ((e.key === "Enter" || e.key === " ") && e.target === ref.current) {
          e.preventDefault();
          e.stopPropagation();
          start(null);
        }
      }}
    >
      {edited ? words : (children ?? words)}
    </Tag>
  );
}
