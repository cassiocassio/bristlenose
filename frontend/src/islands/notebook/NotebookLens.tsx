/**
 * The Notebook lens (docs/design-notebook.md): one editable page per project,
 * the researcher's prose with live evidence between the paragraphs.
 *
 * The document holds block ids; each evidence block is drawn by the shipped
 * QuoteCard through the same host the Discussion and Screens lenses use, so a
 * star, a tag or an edit made here is the Quotes lens's own (§7). The saver sends
 * the whole document against a base revision; a refusal never merges blindly
 * (§4.5). One editor holds the lease; another window reads.
 */

import {
  Suspense,
  createContext,
  lazy,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useTranslation, type UseTranslationOptions } from "react-i18next";
import i18n from "../../i18n";
import { EditorContent, NodeViewWrapper, useEditor, type Editor, type ReactNodeViewProps } from "@tiptap/react";
import { Placeholder, UndoRedo } from "@tiptap/extensions";
import { useQuoteCards, useReportQuotes } from "../quoteCardHost";
import { useNotebookRevision } from "../../contexts/ConditionStore";
import { toggleStar } from "../../contexts/QuotesContext";
import type { QuoteResponse } from "../../utils/types";
import { baseExtensions, evidenceIds, toServerDoc } from "./schema";
import { EvidenceGuard, FROM_SERVER, REMOVE_EVIDENCE, evidenceNode } from "./evidence";
import { NodeSelection, type Transaction } from "@tiptap/pm/state";
import { Mapping } from "@tiptap/pm/transform";
import { postNotebookCopyState, postNotebookMoveState, postNotebookUndoState } from "./notebookBridge";
import { inNotebookPage, momentPlace, type BlockMenuEvent } from "../../utils/contextPlace";
import { copyQuotesToClipboard } from "../../utils/exportActions";
import { quotesPath } from "../../utils/quotesLink";
import { reportHref } from "../../utils/reportHref";
import { navigateTo, scrollToAnchor } from "../../shims/navigation";
import { signalDomId } from "../../utils/signalDedup";
import { postOpenInNewWindow } from "../../shims/bridge";
import {
  BlockSelection,
  BlockSelectionExt,
  blockStart,
  holdMenuPlaces,
  menuClickedBlock,
  menuTarget,
  moveBlockBy,
  armPaste,
  holdPaste,
  pickedBlocks,
} from "./blockSelection";
import { blockMenu, blockMenuWire, type BlockCommand, type BlockFacts, type BlockMenu as BlockMenuList } from "./blockMenu";
import { BlockMenuPanel } from "./BlockMenuPanel";
import { blocksForClipboard, copyBlocks, readClipboard } from "./pasteFromClipboard";
import { clipboardMarkdown, clipboardText, notebookClipboardSerializer } from "./notebookClipboard";
import type { WriterContext } from "./notebookWriters";
import type { QuotesState } from "../../contexts/QuotesContext";
import { FormatBar } from "./FormatBar";
import { GutterPlus, addBelow } from "./GutterPlus";
import { UndoNamesExt } from "./undoNames";
import { NewestUndoKeys, newest, newestLabels, runNewest, watchUndoStore } from "./undoTimeline";
import { subscribe as subscribeUndo } from "../../contexts/UndoStore";
import { isEditing } from "../../utils/editing";
import { isEmbedded } from "../../utils/embedded";
import { LiveMention, LiveTag, chipNames, setChipNames } from "./chips";
import { AutoCapitalExt } from "./autoCapital";
import { WordCountExt, readingMinutes, wordCountKey, type WordState } from "./wordCount";
import { setNotebookSubtitle } from "../../utils/notebookSubtitle";
import { InsertMenu, InsertMenuExt, type Person, type TagItem } from "./insertMenu";
import { getCodebook, getPeople } from "../../utils/api";
import { getTagBg } from "../../utils/colours";
import { NotebookSaver, type SaveState } from "./saver";
import {
  dispatchKeepingPlace,
  liveReplace,
  openLiveChannel,
  type LiveChannel,
  type LiveFields,
  type LiveMessage,
  type LiveSnapshot,
  nextEpoch,
} from "./liveChannel";
import {
  dismissNotice,
  getNotebook,
  newClientId,
  releaseLease,
  renewLease,
  takeLease,
  type NotebookBlock,
  type NotebookDocNode,
  type NotebookResponse,
  type SaveBody,
  getSignalCards,
  NotebookRequestError,
  postSignalBlock,
  type SignalDisplay,
} from "./notebookApi";
import { adaptCodebookSignal } from "../../utils/signalAdapt";
import { CardPieces, Piece, PieceText } from "./CardPieces";
import { sameVersion, type CardVersion } from "./cardVersion";
import type { SignalCardPieces } from "../SignalsPage";
import "./notebook.css";
import { NotebookTypeMeasure } from "./notebookTypeMeasure";
import { ensureNotebookStrings } from "./notebookStrings";
import { setNotebookBlock, setNotebookDirty, setNotebookFlusher } from "./notebookFlush";
import { prepareNotebookSave } from "./notebookSavePrepare";

const LEASE_RENEW_MS = 30_000;
/** Save states the status line names, by key; the others are said by a banner. */
const SAVE_KEYS: Partial<Record<SaveState["kind"], string>> = {
  saved: "save.saved",
  saving: "save.saving",
  failed: "save.failed",
  conflict: "save.conflict",
};

interface NotebookCtx {
  blocks: Map<string, NotebookBlock>;
  byId: Map<string, QuoteResponse>;
  renderCard: (q: QuoteResponse) => ReactNode;
  setField: (blockId: string, field: "title" | "note", value: string) => void;
  /** This notebook's own version of a generated card (CardPieces.tsx). */
  setCard: (blockId: string, card: CardVersion | null) => void;
  setClipOpen: (blockId: string, open: boolean) => void;
  readOnly: boolean;
}

const NotebookContext = createContext<NotebookCtx | null>(null);

/** One evidence block: the researcher's title, the shipped card, their note. */
const ClipPlayer = lazy(() => import("./ClipPlayer").then((m) => ({ default: m.ClipPlayer })));

/** Whether a session has a video recording to show a clip from (§10: a session
 *  recorded as sound only has no clip). */
function useHasVideo(session: string | undefined): boolean {
  const [has, setHas] = useState(false);
  useEffect(() => {
    if (!session) return;
    let alive = true;
    void import("./ClipPlayer")
      .then((m) => m.sessionMedia())
      .then((media) => alive && setHas(media.has(session)))
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [session]);
  return has;
}

/** The Signals lens's own card, loaded when a notebook first shows one. */
const SignalCard = lazy(() => import("../SignalsPage").then((m) => ({ default: m.SignalCard })));

/** A signal card in the page, drawn by the lens's component on the lens's
 *  data, so it reads as it does there (docs/design-notebook.md §5.2). */
function SignalEvidence({
  card,
  version,
  onChange,
  readOnly,
}: {
  card: SignalDisplay;
  version: CardVersion | null;
  onChange: (next: CardVersion | null) => void;
  readOnly: boolean;
}) {
  const signal = useMemo(
    () =>
      adaptCodebookSignal(
        {
          codebook_name: card.codebook_name,
          colour_set: card.codebook_colour_set,
          tag_colour_indices: card.tag_colour_indices,
        },
        card,
      ),
    [card],
  );
  // The researcher's own version of the card, for sharing: every piece
  // removable, every run of words editable, one Revert (owner, 8 Dec 2026;
  // docs/design-notebook-editing-generated.md §0). The place it is about,
  // which the lens says once above its run of cards, joins the finding.
  const pieces = useMemo<SignalCardPieces>(
    () => ({
      place: card.location,
      piece: (id, node, as) => (
        <Piece key={id} id={id} as={as}>
          {node}
        </Piece>
      ),
      text: (id, generated, rich) => (
        <PieceText id={id} generated={generated}>
          {rich}
        </PieceText>
      ),
    }),
    [card.location],
  );
  return (
    <CardPieces version={version} onChange={onChange} readOnly={readOnly} className="signal-cards bn-nb-signal">
      <Suspense fallback={null}>
        <SignalCard signal={signal} allPids={card.participant_ids} isSentiment={false} elaborationsIn pieces={pieces} />
      </Suspense>
    </CardPieces>
  );
}

/** Re-render when the notebook's strings for a new language arrive: they are
 *  added after i18next's languageChanged, which alone would leave English. */
const STRINGS_OPTS = { bindI18nStore: "added" } as UseTranslationOptions<undefined>;

/** What a copy writes from: the page's cards, and the words, names and tags
 *  as the page shows them now (the Quotes lens's edits included). */
function copyContext(rows: ReadonlyMap<string, NotebookBlock>, store: QuotesState): WriterContext {
  const shown = new Map((store.quotes ?? []).map((q) => [q.dom_id, q]));
  return {
    rows,
    speaker: (q) => shown.get(q.id)?.speaker_name || chipNames().people.get(q.participant) || "",
    tagName: (id) => chipNames().tags.get(id),
    quoteText: (q) => store.edits?.[q.id] ?? shown.get(q.id)?.edited_text ?? shown.get(q.id)?.text ?? q.text,
  };
}

function EvidenceView({ node, selected, editor, getPos }: ReactNodeViewProps) {
  const ctx = useContext(NotebookContext);
  const { t } = useTranslation("notebook", STRINGS_OPTS);
  // Escape inside the block goes back to the document, with the block selected (§7.3).
  const backToDocument = (e: React.KeyboardEvent) => {
    if (e.key !== "Escape") return;
    const pos = getPos();
    if (typeof pos !== "number") return;
    e.preventDefault();
    editor.chain().setNodeSelection(pos).focus().run();
  };
  const blockId = String(node.attrs.blockId);
  const block = ctx?.blocks.get(blockId);
  const hasVideo = useHasVideo(block?.quote?.session);
  const q = block?.quote ? ctx?.byId.get(block.quote.id) : undefined;
  let body: ReactNode;
  if (block?.status === "ok" && block.signal) {
    body = (
      <SignalEvidence
        card={block.signal}
        version={block.card ?? null}
        onChange={(next) => ctx?.setCard(blockId, next)}
        readOnly={ctx?.readOnly ?? true}
      />
    );
  } else if (!block || (block.status === "ok" && !q)) {
    body = <p className="bn-nb-status">{t("status.loading")}</p>;
  } else if (block.status === "ok" && q && ctx) {
    body = <div className="quote-group">{ctx.renderCard(q)}</div>;
  } else {
    body = (
      <p className="bn-nb-status" data-status={block.status}>
        {t(`status.${block.status}`)}
      </p>
    );
  }
  // A card with no title is named without one: "Quote by p1", never "Quote by
  // p1:" (i18n review, 6 Dec; the untitled strings are each locale's own, cut).
  const titled = Boolean(block?.title?.trim());
  const label = block?.quote
    ? t(titled ? "blockLabel" : "blockLabelUntitled", { code: block.quote.participant, title: block.title })
    : block?.signal
      ? t(titled ? "blockLabelSignal" : "blockLabelSignalUntitled", {
          label: block.signal.label || block.signal.group_name,
          title: block.title,
        })
      : t("blockLabelUnknown");
  return (
    <NodeViewWrapper
      className={`bn-nb-evidence${selected ? " bn-selected" : ""}`}
      data-status={block?.status ?? "loading"}
      role="group"
      aria-label={label}
      onKeyDown={backToDocument}
    >
      <span className="bn-nb-grip" data-drag-handle="" contentEditable={false} aria-hidden="true" title={t("grip.move")} />
      <input
        className="bn-nb-embed-title"
        value={block?.title ?? ""}
        placeholder={t("blockTitlePlaceholder")}
        aria-label={t("blockTitleLabel")}
        readOnly={ctx?.readOnly}
        onChange={(e) => ctx?.setField(blockId, "title", e.target.value)}
      />
      {body}
      {block?.status === "ok" && block.quote && hasVideo ? (
        <>
          <button
            type="button"
            className="bn-nb-clip-toggle"
            // The label says the state (Show Clip / Hide Clip); data-open turns the arrow.
            data-open={block.clipOpen || undefined}
            onClick={() => ctx?.setClipOpen(blockId, !block.clipOpen)}
          >
            {block.clipOpen ? t("hideClip") : t("showClip")}
          </button>
          {block.clipOpen ? (
            <Suspense fallback={null}>
              <ClipPlayer
                session={block.quote.session}
                start={Number(block.quote.start ?? 0)}
                end={Number(block.quote.end ?? 0)}
                language={i18n.language}
              />
            </Suspense>
          ) : null}
        </>
      ) : null}
      <textarea
        className="bn-nb-note"
        rows={1}
        value={block?.note ?? ""}
        placeholder={t("notePlaceholder")}
        aria-label={t("noteLabel")}
        readOnly={ctx?.readOnly}
        onChange={(e) => ctx?.setField(blockId, "note", e.target.value)}
      />
    </NodeViewWrapper>
  );
}

/** Show the server's notebook in place of this one: a change from the server,
 *  so the evidence guard lets it take out quotes another window removed (a bare
 *  setContent was refused, and the stale page then counted as agreed), and
 *  never undone here. No update is emitted: it is not this window's edit. */
function takeServerDoc(editor: Editor, doc: NotebookDocNode): void {
  // Only the blocks that differ are replaced (the same document results), so a
  // reader's caret and place outside them are kept (§4.5.1).
  const change = liveReplace(editor.state, editor.schema.nodeFromJSON(doc));
  if (!change) return;
  change.tr.setMeta(FROM_SERVER, true).setMeta("addToHistory", false).setMeta("preventUpdate", true);
  dispatchKeepingPlace(editor.view, change);
}

/** How long a following window waits after the last snapshot from the window
 *  that edits before it trusts its own check of the server again. By then the
 *  editing window has saved what it showed (800 ms, at least every 5 s). */
let liveQuietMs = 10_000;
/** Tests wait less than ten seconds for the channel to go quiet. */
export function setLiveQuietMsForTests(ms: number): void {
  liveQuietMs = ms;
}
/** Snapshots go out at most this often while typing continues. */
const LIVE_POST_MS = 50;
/** No answer to "pen?" in this long: no window holds the pen on the channel
 *  (it closed, or it is in another browser), so the lease is taken from the
 *  server. */
const PEN_SILENCE_MS = 300;
/** The holder said "wait" and is saving: this long without "pen" or "no"
 *  means it went away mid-save. */
const PEN_SAVE_MS = 8000;
/** After handing the pen over, this long without "taken" means the taker went
 *  away: the giver edits again. */
const PEN_TAKEN_MS = 1500;
/** The pen's epoch, per page: every editor a page mounts shares it. Keyed by
 *  the page's client id (one per window, kept across a reload). */
const pens = new Map<string, { current: number }>();
function penOf(client: string): { current: number } {
  let pen = pens.get(client);
  if (!pen) pens.set(client, (pen = { current: 0 }));
  return pen;
}

/** The lens: loads the notebook, then mounts the editor with it. */
export function NotebookLens() {
  const { t } = useTranslation("notebook", STRINGS_OPTS);
  const [client] = useState(newClientId);
  const [loaded, setLoaded] = useState<NotebookResponse | null>(null);
  const [failed, setFailed] = useState(false);
  const [generation, setGeneration] = useState(0);
  const [stringsReady, setStringsReady] = useState(false);
  const [carried, setCarried] = useState<Carried | null>(null);
  /** Whether this lens is still open. Text drained from a closed editor waits in
   *  `unmerged` (module state) until a lens that is still open takes it: a load
   *  that fails, or a lens left while loading, must not drop it (review, 6 Dec:
   *  it waited in this lens's own ref, and went with the lens). */
  const live = useRef(true);
  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
    };
  }, []);

  useEffect(() => {
    // A failure here falls back to English keys; it must never leave the lens blank.
    void ensureNotebookStrings()
      .catch(() => {})
      .finally(() => setStringsReady(true));
  }, []);

  const reload = useCallback(() => {
    // A save left behind by an editor that was closed goes first, so what loads includes it.
    // What it cannot send waits in `unmerged`, unsent (the window's close,
    // exports and the page's unload all wait), until an open lens's editor merges it.
    void drainDetached()
      .then(() => getNotebook(client))
      .then((nb) => {
        // Left while loading: the text stays where it is, for the next open.
        if (!live.current) return;
        const carry = takeUnmerged();
        // Unsent from here until the editor has merged it (silent-failure review, 6 Dec).
        setNotebookBlock("carried", carry !== null);
        setCarried(carry);
        setLoaded(nb);
        setFailed(false);
        setGeneration((g) => g + 1);
      })
      .catch(() => {
        if (live.current) setFailed(true);
      });
  }, [client]);

  useEffect(() => {
    reload();
  }, [reload]);

  if (!stringsReady) return null;
  if (failed) {
    return (
      <p className="bn-empty-state">
        {t("loadFailed")}{" "}
        <button type="button" className="bn-nb-banner-btn" onClick={reload}>
          {t("tryAgain")}
        </button>
      </p>
    );
  }
  if (!loaded) return <p className="bn-empty-state" aria-busy="true">{t("status.loading")}</p>;
  return (
    <NotebookEditor key={generation} initial={loaded} carried={carried} client={client} onReload={reload} />
  );
}

/** What a closed editor could not send: its document, its block fields, and the
 *  evidence it last agreed with the server on (so a later merge knows which side
 *  removed what). */
interface Carried {
  doc: NotebookDocNode;
  blocks: SaveBody["blocks"];
  agreed: string[];
  /** The prose the closed editor last agreed with the server on (see proseOf). */
  agreedProse: string;
}

/** A saver whose editor has gone with text still unsent: kept retrying, and
 *  drained before the lens loads again. Whatever it still cannot send is carried
 *  into the next editor, which merges and saves it (never discarded). */
let detached: { saver: NotebookSaver; carried: Carried } | null = null;

/** Carried text whose editor closed before its merge was done. It is not sent
 *  as it stands: it was written against an older notebook than the load it met,
 *  so sending it could put it over another window's newer writing. The next
 *  editor is handed it and merges it then (silent-failure review, 6 Dec). */
let unmerged: Carried | null = null;

/** A closed editor's saver being drained as the lens opens: still unsent until
 *  its flush answers, so the page's close and the Mac's quit wait for it. */
let draining = false;

function keepUnmerged(next: Carried | null): void {
  unmerged = next;
  setNotebookBlock("carried", Boolean(next));
  if (next) window.addEventListener("beforeunload", guardUnload);
  else if (!detached) window.removeEventListener("beforeunload", guardUnload);
}

function takeUnmerged(): Carried | null {
  const kept = unmerged;
  unmerged = null;
  return kept;
}

/** While unsent text waits with no editor open, closing the page asks first. */
function guardUnload(e: BeforeUnloadEvent): void {
  if (detached || unmerged || draining) e.preventDefault();
}

function setDetached(next: { saver: NotebookSaver; carried: Carried } | null): void {
  detached = next;
  setNotebookBlock("detached", Boolean(next));
  if (next) window.addEventListener("beforeunload", guardUnload);
  else if (!unmerged) window.removeEventListener("beforeunload", guardUnload);
}

function keepDetached(saver: NotebookSaver, carried: Carried): void {
  detached?.saver.dispose();
  setDetached({ saver, carried });
}

/** Send what a closed editor left unsent. What it still cannot send is kept in
 *  `unmerged` for the next editor; it is never unguarded on the way (review,
 *  6 Dec: the page could close, and the Mac quit, during the flush). */
async function drainDetached(): Promise<void> {
  const pending = detached;
  if (!pending) return;
  // Not drained twice; still counted unsent (its block and the unload guard stay).
  detached = null;
  draining = true;
  const done = await Promise.race([
    pending.saver.flush(),
    new Promise<boolean>((resolve) => setTimeout(() => resolve(false), 8000)),
  ]);
  pending.saver.dispose();
  if (!done) keepUnmerged(pending.carried);
  draining = false;
  // Only now is it off: sent, or held in `unmerged`. A saver kept meanwhile keeps its own.
  if (!detached) setDetached(null);
}

/** The document's prose: everything but its evidence and withdrawal markers,
 *  in the server's form. Two windows agree on the prose when these are equal. */
function proseOf(doc: NotebookDocNode): string {
  const server = toServerDoc(doc);
  const content = (server.content ?? []).filter(
    (n) => n.type !== "evidence" && n.type !== "removedEvidence",
  );
  return JSON.stringify(content);
}

function countMarkers(doc: NotebookDocNode): number {
  return (doc.content ?? []).filter((n) => n.type === "removedEvidence").length;
}

function blocksMap(list: NotebookBlock[]): Map<string, NotebookBlock> {
  return new Map(list.map((b) => [b.blockId, b]));
}

function NotebookEditor({
  initial,
  carried,
  client,
  onReload,
}: {
  initial: NotebookResponse;
  carried: Carried | null;
  client: string;
  onReload: () => void;
}) {
  const { t } = useTranslation("notebook", STRINGS_OPTS);
  const host = useReportQuotes("Notebook");
  const [blocks, setBlocks] = useState(() => {
    const map = blocksMap(initial.blocks);
    for (const [id, f] of Object.entries(carried?.blocks ?? {})) {
      const b = map.get(id);
      if (b) {
        map.set(id, {
          ...b,
          title: f.title ?? b.title,
          note: f.note ?? b.note,
          clipOpen: f.clipOpen ?? b.clipOpen,
          card: f.card !== undefined ? f.card : b.card,
        });
      }
    }
    return map;
  });
  const blocksRef = useRef(blocks);
  useLayoutEffect(() => {
    blocksRef.current = blocks;
  }, [blocks]);
  /** The quotes as shown now, for a copy (the editor's props are made once). */
  const storeRef = useRef(host.store);
  useLayoutEffect(() => {
    storeRef.current = host.store;
  }, [host.store]);
  const [saveState, setSaveState] = useState<SaveState>({ kind: "saved" });
  const [notice, setNotice] = useState(initial.removedNotice);
  // A message about an act ("can't be typed over", "nothing was moved"). `n`
  // counts them, so the same message said twice is a new node in the live
  // region (announced again) and restarts its clock (accessibility review, 6 Dec).
  const [status, setStatusState] = useState({ text: "", n: 0 });
  const setStatus = useCallback(
    (text: string) => setStatusState((s) => ({ text, n: text ? s.n + 1 : s.n })),
    [],
  );
  const [leaseLost, setLeaseLost] = useState(initial.lease.heldByOther);
  const editorRef = useRef<Editor | null>(null);
  /** Block ids the server held when this editor last agreed with it. */
  const agreedIds = useRef(new Set(carried ? carried.agreed : evidenceIds(initial.doc)));
  /** The prose this editor last agreed with the server on. A server whose prose
   *  has moved past it was written by another window: this one's unsaved text is
   *  never sent over that (§4.5), only offered to copy. */
  const agreedProse = useRef(carried ? carried.agreedProse : proseOf(initial.doc));
  const [diverged, setDiverged] = useState(false);
  const startDoc = carried?.doc ?? initial.doc;
  const syncing = useRef(false);
  /** When the last snapshot from the window that edits arrived (§4.5.1). */
  const lastLiveAt = useRef(0);

  const scope = useMemo(
    () => [...blocks.values()].flatMap((b) => (b.status === "ok" && b.quote ? [b.quote.id] : [])),
    [blocks],
  );
  const { renderCard } = useQuoteCards(host, scope);

  const saver = useMemo(
    () =>
      new NotebookSaver({
        client,
        revision: initial.revision,
        lineage: initial.lineage,
        source: {
          snapshot: () => {
            const ed = editorRef.current;
            const doc = toServerDoc((ed?.getJSON() ?? startDoc) as NotebookDocNode);
            const fields: Record<string, { title: string; note: string; clipOpen: boolean; card: CardVersion | null }> = {};
            for (const b of blocksRef.current.values()) {
              fields[b.blockId] = { title: b.title, note: b.note, clipOpen: b.clipOpen, card: b.card ?? null };
            }
            return { doc, blocks: fields };
          },
        },
        onState: setSaveState,
        onSaved: (sent) => {
          const now = new Set(evidenceIds(sent.doc));
          const quotesOf = (ids: string[]) =>
            ids.flatMap((id) => {
              const q = blocksRef.current.get(id)?.quote?.id;
              return q ? [q] : [];
            });
          // Blocks this editor took out: the quote cards stop showing them as in.
          const out = quotesOf([...agreedIds.current].filter((id) => !now.has(id)));
          // And blocks it put back (a cut card pasted in again, an undone removal):
          // the cards show them as in again (review, 6 Dec).
          const back = quotesOf([...now].filter((id) => !agreedIds.current.has(id)));
          if (out.length || back.length) {
            void import("./NotebookToggle").then((m) => {
              if (out.length) m.noteMembership(out, false);
              if (back.length) m.noteMembership(back, true);
            });
          }
          agreedIds.current = now;
          agreedProse.current = proseOf(sent.doc);
        },
        onDropped: (ids) => {
          const ed = editorRef.current;
          if (!ed) return;
          const drop = new Set(ids);
          const tr = ed.state.tr.setMeta(FROM_SERVER, true).setMeta("addToHistory", false);
          const positions: number[] = [];
          const count = new Map<string, number>();
          ed.state.doc.forEach((child) => {
            if (child.type.name !== "evidence") return;
            const id = String(child.attrs.blockId);
            count.set(id, (count.get(id) ?? 0) + 1);
          });
          const seen = new Set<string>();
          ed.state.doc.forEach((child, offset) => {
            if (child.type.name !== "evidence") return;
            const id = String(child.attrs.blockId);
            if (!drop.has(id)) return;
            // A duplicated block: the server kept its first copy and reported the
            // id; only the extra copies go. A block it no longer has at all goes.
            const duplicate = (count.get(id) ?? 0) > 1;
            if (!duplicate || seen.has(id)) positions.push(offset);
            seen.add(id);
          });
          for (const pos of positions.reverse()) {
            const n = tr.doc.nodeAt(pos);
            if (n) tr.delete(pos, pos + n.nodeSize);
          }
          ed.view.dispatch(tr);
          setStatus(t("droppedBlocks", { count: ids.length }));
        },
      }),
    // The saver lives as long as this editor, which is remounted on a reload.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [],
  );

  // A refused document stays editable: the researcher's next edit may be the fix,
  // and an editor that locks can't even be selected and copied from.
  const readOnly =
    diverged || leaseLost || saveState.kind === "leaseHeld" || saveState.kind === "replaced" ||
    saveState.kind === "paused";
  const readOnlyRef = useRef(readOnly);
  useLayoutEffect(() => {
    readOnlyRef.current = readOnly;
  }, [readOnly]);
  // A transient message ("can't be typed over", "taken out") gives the line back after a while.
  useEffect(() => {
    if (!status.text) return;
    const timer = setTimeout(() => setStatus(""), 6000);
    return () => clearTimeout(timer);
  }, [status.text, status.n, setStatus]);

  const setClipOpen = useCallback(
    (blockId: string, open: boolean) => {
      setBlocks((prev) => {
        const b = prev.get(blockId);
        if (!b) return prev;
        const next = new Map(prev);
        next.set(blockId, { ...b, clipOpen: open });
        return next;
      });
      // Opening a clip to watch is a view: a window that only reads may do it,
      // and it is saved only by the window that edits.
      if (!readOnlyRef.current) saver.changed();
    },
    [saver],
  );

  const setCard = useCallback(
    (blockId: string, card: CardVersion | null) => {
      // Undo and redo arrive here too, and may come after the page went
      // read-only: only the window that edits changes the page.
      if (readOnlyRef.current) return;
      setBlocks((prev) => {
        const b = prev.get(blockId);
        if (!b) return prev;
        const next = new Map(prev);
        next.set(blockId, { ...b, card });
        return next;
      });
      saver.changed();
    },
    [saver],
  );

  const setField = useCallback(
    (blockId: string, field: "title" | "note", value: string) => {
      setBlocks((prev) => {
        const b = prev.get(blockId);
        if (!b) return prev;
        const next = new Map(prev);
        next.set(blockId, { ...b, [field]: value });
        return next;
      });
      saver.changed();
    },
    [saver],
  );

  // The subtitle (owner, 8 Dec 2026): "1,240 words · 5 min read", or while
  // something is selected "120 of 1,240 words"; none on an empty page. Read
  // through a ref, so it speaks the language the page is in now.
  const wordsLabel = useRef<(s: WordState) => string | null>(() => null);
  useLayoutEffect(() => {
    wordsLabel.current = ({ words, selected }) => {
      if (!words) return null;
      const n = new Intl.NumberFormat(i18n.language);
      if (selected !== null) return t("words.selected", { count: words, words: n.format(words), selected: n.format(selected) });
      return `${t("words.count", { count: words, words: n.format(words) })} · ${t("words.readingTime", { count: readingMinutes(words) })}`;
    };
  }, [t]);

  const editor = useEditor({
    extensions: [
      // Person and tag chips drawn live, by code and id (chips.ts).
      ...baseExtensions().filter((e) => e.name !== "mention" && e.name !== "tag"),
      LiveMention,
      LiveTag,
      InsertMenuExt,
      evidenceNode(EvidenceView),
      EvidenceGuard.configure({
        onRefused: () => setStatus(t("cannotTypeOver")),
        onCardKey: (blockId, key) => {
          const quoteId = blocksRef.current.get(blockId)?.quote?.id;
          if (!quoteId) return false;
          if (key === "s") {
            toggleStar(quoteId, !host.store.starred[quoteId]);
            return true;
          }
          return false;
        },
      }),
      BlockSelectionExt.configure({ onMoveRefused: () => setStatus(t("notMoved")) }),
      WordCountExt.configure({
        blocks: () => blocksRef.current,
        locale: () => i18n.language,
        // In the Mac app the count is the window's subtitle, not the page's
        // (owner, 8 Dec 2026); a browser has no title bar for it.
        label: (s) => (isEmbedded() ? null : wordsLabel.current(s)),
        publish: (s) => setNotebookSubtitle(s ? (wordsLabel.current(s) ?? "") : ""),
      }),
      // Capitals at a sentence's start, as you type (autoCapital.ts).
      AutoCapitalExt.configure({ locale: () => i18n.language }),
      UndoRedo,
      UndoNamesExt,
      NewestUndoKeys,
      Placeholder.configure({
        placeholder: ({ node }) => (node.type.name === "title" ? t("titlePlaceholder") : ""),
        showOnlyCurrent: false,
      }),
    ],
    content: startDoc as unknown as Record<string, unknown>,
    shouldRerenderOnTransaction: false,
    editorProps: {
      attributes: { class: "bn-nb-doc", "aria-label": t("editorLabel"), "aria-multiline": "true" },
      // A copy writes what the export writes, with the references a paste
      // into a notebook reads back (notebookClipboard.ts, §9.4).
      clipboardSerializer: notebookClipboardSerializer(() => copyContext(blocksRef.current, storeRef.current)),
      clipboardTextSerializer: (slice) => clipboardText(slice, copyContext(blocksRef.current, storeRef.current)),
    },
    onUpdate: () => saver.changed(),
  });
  // The cards' words arrived or changed, or the language did: count again.
  const language = i18n.language;
  // The lens gone, the window's count goes with it: TipTap destroys the editor
  // a moment after React lets it go, too late for the window.
  useEffect(() => () => setNotebookSubtitle(""), []);
  useEffect(() => {
    if (!editor || editor.isDestroyed) return;
    editor.view.dispatch(editor.state.tr.setMeta(wordCountKey, true));
    // And to the window now: the editor's first count came before the label
    // could be written (the label is set in a layout effect).
    const count = wordCountKey.getState(editor.state);
    setNotebookSubtitle(count ? (wordsLabel.current(count) ?? "") : "");
  }, [editor, blocks, language]);
  useLayoutEffect(() => {
    editorRef.current = editor;
    // The loaded document is the server's: TipTap's normalising of it is not an edit.
    // Carried text is not the server's, so it is never taken as already saved.
    if (editor && !carried) saver.baseline();
  }, [editor, saver, carried]);
  // The block menu (blockMenu.ts; mockup notebook-block-menus.html, ruled 7 Dec):
  // a right-click on picked blocks, or on a card, picks as the Finder does
  // (menuTarget) and gets the one list. The Mac app draws it from the
  // right-click message; a browser draws it here. Nothing here tells the app
  // editing ended, so ⌘Z stays the page's however the block was picked
  // (review: a posted "editing ended" outlived the menu and sent ⌘Z to the
  // report).
  const [blockMenuAt, setBlockMenuAt] = useState<{ menu: BlockMenuList; x: number; y: number } | null>(null);
  const menuFor = useCallback(
    (target: Element): BlockMenuList | null => {
      if (!editor || !inNotebookPage(target) && !target.closest(".bn-nb-evidence")) return null;
      const view = editor.view;
      const at = menuTarget(view, target);
      if (!at) return null;
      if (!at.selection.eq(view.state.selection)) view.dispatch(view.state.tr.setSelection(at.selection));
      // The page has the keyboard, so the app's Paste (the web view's own
      // `paste:`) and the Edit menu after it reach the page, not a card's field.
      if (!view.hasFocus()) view.focus();
      const state = view.state;
      holdMenuPlaces(state, at.clicked, at.pasteGap);
      const facts = pickedBlocks(state.selection).map((i): BlockFacts => {
        const node = state.doc.child(i);
        if (node.type.name === "heading") return { kind: "heading" };
        if (node.type.name === "paragraph") return { kind: "text" };
        if (node.type.name !== "evidence") return { kind: "other" };
        const block = blocksRef.current.get(String(node.attrs.blockId));
        if (block?.status === "ok" && block.signal) return { kind: "signal" };
        if (block?.status !== "ok" || !block.quote) return { kind: "other" };
        // The clip's state as its card shows it: no button, no recording.
        const dom = view.nodeDOM(blockStart(state.doc, i));
        const clip = dom instanceof Element ? dom.querySelector<HTMLElement>(".bn-nb-clip-toggle") : null;
        return {
          kind: "quote",
          starred: Boolean(host.store.starred[block.quote.id]),
          clip: clip ? (clip.dataset.open ? "open" : "closed") : undefined,
          transcript: Boolean(block.quote.session),
        };
      });
      return blockMenu(facts, {
        edit: editor.isEditable && !readOnlyRef.current,
        moveUp: moveBlockBy(state, true) !== null,
        moveDown: moveBlockBy(state, false) !== null,
      });
    },
    [editor, host],
  );

  // What each item does. On the Mac, Cut and Copy answer the blocks for the app
  // to put on the pasteboard (WebView.swift), and Paste is the web view's own
  // `paste:`, sent only when the page answers that it has a place, so a paste
  // with no place never falls through to replacing the picked blocks.
  /** The Mac's Cut, waiting for the app to say the pasteboard holds the blocks. */
  const pendingCut = useRef<(() => void) | null>(null);
  const runBlockCommand = useCallback(
    (command: BlockCommand | "cutWritten"): boolean | { html: string; text: string } | { markdown: string } => {
      if (!editor) return false;
      const view = editor.view;
      const state = view.state;
      const clicked = menuClickedBlock(state);
      const quotes = pickedBlocks(state.selection)
        .map((i) => state.doc.child(i))
        .filter((n) => n.type.name === "evidence")
        .map((n) => blocksRef.current.get(String(n.attrs.blockId)))
        .filter((b): b is NotebookBlock & { quote: NonNullable<NotebookBlock["quote"]> } => !!b?.quote && b.status === "ok");
      const one = quotes.length === 1 ? quotes[0] : null;
      switch (command) {
        case "cut":
        case "copy": {
          // The page writes out the picked blocks as the editor's own copy
          // would, so neither needs the keyboard, and a window only reading can
          // copy too. On the Mac the app puts them on the pasteboard (its answer
          // is the words); in a browser the page writes the clipboard itself.
          // Cut removes what it put on the clipboard: the blocks picked at the
          // choice, and only while the page and the pick are as they were then
          // (a key, a click or the server's word in between leaves the page
          // alone; review, 8 Dec).
          const picked = state.selection;
          const cut = () => {
            if (command === "cut" && view.editable && view.state.doc === state.doc && view.state.selection.eq(picked)) {
              view.dispatch(view.state.tr.deleteSelection().setMeta("uiEvent", "cut").scrollIntoView());
            }
          };
          if (isEmbedded()) {
            // The app writes the pasteboard from this answer, then says so
            // (`cutWritten`), and only then do the blocks go.
            const words = blocksForClipboard(view);
            if (!words) return false;
            pendingCut.current = command === "cut" ? cut : null;
            return words;
          }
          // Cut removes the blocks only once the clipboard holds them whole.
          void copyBlocks(view).then((wrote) => {
            if (wrote === "blocks") cut();
          });
          return true;
        }
        case "paste":
          if (!view.editable) return false;
          // The place is taken now, at the choice; on the Mac the app's
          // `paste:` follows at once, in a browser once the clipboard is read,
          // however long the browser's own question took.
          if (!holdPaste(state)) return false;
          if (isEmbedded()) return armPaste();
          void readClipboard().then((words) => {
            if (!words || !view.editable || !armPaste()) return;
            if (words.html !== undefined) view.pasteHTML(words.html);
            else if (words.text !== undefined) view.pasteText(words.text);
          });
          return true;
        case "copyAsMarkdown": {
          // The export's Markdown of what is selected, as plain text (§9.4). On
          // the Mac the app writes the pasteboard from the answer (with the
          // Markdown type too); in a browser the page writes it in the click.
          if (state.selection.empty) return false;
          const markdown = clipboardMarkdown(state.selection.content(), copyContext(blocksRef.current, storeRef.current));
          if (isEmbedded()) return { markdown };
          void navigator.clipboard?.writeText(markdown).catch(() => {});
          return true;
        }
        case "copyQuotes":
          void copyQuotesToClipboard(host.store, quotes.map((b) => b.quote.id), i18n.t);
          return true;
        case "moveUp":
        case "moveDown": {
          const tr = moveBlockBy(state, command === "moveUp");
          if (tr) view.dispatch(tr);
          return true;
        }
        case "star": {
          const unstar = quotes.every((b) => host.store.starred[b.quote.id]);
          for (const b of quotes) toggleStar(b.quote.id, !unstar);
          return true;
        }
        case "toggleClip":
          if (one) setClipOpen(one.blockId, !one.clipOpen);
          return true;
        case "showInTranscript":
        case "openTranscriptInNewWindow": {
          const place = one ? momentPlace("navigate", one.quote.session, one.quote.start, null) : null;
          if (!place) return false;
          if (command === "showInTranscript") navigateTo(place.path);
          else if (isEmbedded()) postOpenInNewWindow(place, false);
          else window.open(reportHref(place.path), "_blank", "noopener");
          return true;
        }
        case "showInQuotes":
          if (one) navigateTo(quotesPath("", one.quote.id));
          return true;
        case "heading":
          editor.chain().focus(null, { scrollIntoView: false }).toggleHeading({ level: 2 }).run();
          return true;
        case "insert":
          if (clicked !== null) addBelow(editor, clicked);
          return true;
        case "remove":
        case "delete":
          if (view.editable) view.dispatch(state.tr.deleteSelection().setMeta(REMOVE_EVIDENCE, true).scrollIntoView());
          return true;
        case "cutWritten": {
          const run = pendingCut.current;
          pendingCut.current = null;
          run?.();
          return true;
        }
        case "showInSignals": {
          // The Signals lens lands a card by its id, as it does for a reopened
          // study coming back to one (decision #182: `bn:reveal-anchor`).
          const n = clicked !== null ? state.doc.child(clicked) : null;
          const card = n?.type.name === "evidence" ? blocksRef.current.get(String(n.attrs.blockId))?.signal : undefined;
          if (!card) return false;
          const id = signalDomId(
            adaptCodebookSignal(
              { codebook_name: card.codebook_name, colour_set: card.codebook_colour_set, tag_colour_indices: card.tag_colour_indices },
              card,
            ),
          );
          navigateTo("/report/signals/");
          scrollToAnchor(id, { highlight: true });
          return true;
        }
      }
    },
    [editor, host, setClipOpen],
  );

  useEffect(() => {
    if (!editor) return;
    // The Mac app: the right-click message carries the menu (useKeyboardShortcuts).
    if (isEmbedded()) {
      const onRightClick = (e: MouseEvent) => {
        if (!(e.target instanceof Element)) return;
        const menu = menuFor(e.target);
        if (menu?.length) (e as BlockMenuEvent).bnBlocks = blockMenuWire(menu);
      };
      window.addEventListener("contextmenu", onRightClick, true);
      const stop = () => window.removeEventListener("contextmenu", onRightClick, true);
      const onMenu = (e: Event) => {
        const detail = (e as CustomEvent<{ action?: string; payload?: { command?: BlockCommand | "cutWritten" }; result?: unknown }>).detail;
        // The answer goes back to the app (bridge.ts `menuAction`): Paste's says
        // whether the page has a place for it.
        if (detail?.action === "notebookBlock" && detail.payload?.command) detail.result = runBlockCommand(detail.payload.command);
        // (`cutWritten` is the app's word after the block menu's Cut, not an item.)
      };
      window.addEventListener("bn:menu-action", onMenu);
      return () => {
        stop();
        window.removeEventListener("bn:menu-action", onMenu);
      };
    }
    // A browser: the page draws it, in place of the browser's own menu.
    const dom = editor.view.dom;
    const onContext = (e: MouseEvent) => {
      const target = e.target instanceof Element ? e.target : null;
      const menu = target ? menuFor(target) : null;
      if (!menu?.length) return;
      e.preventDefault();
      setBlockMenuAt({ menu, x: e.clientX, y: e.clientY });
    };
    dom.addEventListener("contextmenu", onContext, true);
    return () => dom.removeEventListener("contextmenu", onContext, true);
  }, [editor, menuFor, runBlockCommand]);
  const closeBlockMenu = useCallback(() => setBlockMenuAt(null), []);

  // The card menu's commands, run on the selected quote's block: Star, and
  // Remove from Notebook (as `n` does). Copy Quote and Show in Transcript act
  // anywhere already. Off this lens the Quotes keys handle them.
  useEffect(() => {
    if (!editor) return;
    const onMenu = (e: Event) => {
      const action = (e as CustomEvent<{ action?: string }>).detail?.action;
      if (action !== "star" && action !== "toggleNotebook") return;
      if (!window.location.pathname.startsWith("/report/notebook")) return;
      const sel = editor.state.selection;
      if (!(sel instanceof NodeSelection) || sel.node.type.name !== "evidence") return;
      const blockId = String(sel.node.attrs.blockId);
      const quoteId = blocksRef.current.get(blockId)?.quote?.id;
      if (action === "star") {
        if (quoteId) toggleStar(quoteId, !host.store.starred[quoteId]);
      } else if (editor.isEditable) {
        editor.view.dispatch(editor.state.tr.deleteSelection().setMeta(REMOVE_EVIDENCE, true).scrollIntoView());
      }
    };
    window.addEventListener("bn:menu-action", onMenu);
    return () => window.removeEventListener("bn:menu-action", onMenu);
  }, [editor, host]);

  // The study's people and tags, for the @ and # menus and the chips' names.
  const [people, setPeople] = useState<Person[]>([]);
  const [tags, setTags] = useState<TagItem[]>([]);
  // The study's signal cards, for the insert menu's Signals › (§9.2): the
  // lens's own stored report, read when the page opens and when it comes back.
  const [signals, setSignals] = useState<SignalDisplay[]>([]);
  useEffect(() => {
    let live = true;
    const load = () =>
      getSignalCards()
        .then((cards) => live && setSignals(cards))
        .catch(() => {}); // a failed read keeps the list it had
    void load();
    const onVisible = () => document.visibilityState === "visible" && void load();
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      live = false;
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, []);

  const analysisGen = useRef(initial.analysisGen);
  // Signals › chose a card: make its block on the server, then put it where the
  // trigger was (mapped through whatever was typed meanwhile). A card already in
  // the page moves here instead, as a quote does (§4.3).
  const addSignal = useCallback(
    (card: SignalDisplay, range: { from: number; to: number }) => {
      if (!editor || !editor.isEditable) return;
      editor.chain().focus(null, { scrollIntoView: false }).deleteRange(range).run();
      const mapping = new Mapping();
      const track = ({ transaction }: { transaction: Transaction }) => mapping.appendMapping(transaction.mapping);
      editor.on("transaction", track);
      const refused = () => {
        editor.off("transaction", track);
        if (!editor.isDestroyed) setStatus(t("signalNotAdded"));
      };
      const place = (blockId: string, answer: { title?: string; note?: string; card?: CardVersion | null } | null) => {
        editor.off("transaction", track);
        if (editor.isDestroyed) return;
        // Read-only since (another window took the page): it cannot go in; say so.
        if (!editor.isEditable) return refused();
        if (answer) {
          // A card removed before comes back with its title and note (the
          // server's answer): blanks here would be saved over them (review).
          setBlocks((prev) =>
            new Map(prev).set(blockId, {
              blockId,
              kind: "signal",
              title: answer.title ?? "",
              note: answer.note ?? "",
              clipOpen: false,
              card: answer.card ?? null,
              attached: false,
              status: "ok",
              reason: null,
              signal: card,
            }),
          );
        }
        const at = mapping.map(range.from);
        const { state } = editor;
        const node = state.schema.nodes.evidence.create({ blockId });
        let tr = state.tr;
        // Already in the page: take it from where it is (one step, so the
        // evidence guard sees a move, not a removal).
        let found: { pos: number; size: number } | null = null;
        state.doc.descendants((n, pos) => {
          if (found) return false;
          if (n.type.name === "evidence" && n.attrs.blockId === blockId) found = { pos, size: n.nodeSize };
          return !found;
        });
        let target = at;
        if (found) {
          const { pos, size } = found as { pos: number; size: number };
          tr = tr.delete(pos, pos + size);
          target = tr.mapping.map(at);
        }
        // An evidence block goes between blocks: where the trigger's line was
        // left empty, in its place; otherwise after that line.
        const $at = tr.doc.resolve(Math.min(target, tr.doc.content.size));
        const line = $at.depth >= 1 ? $at.node(1) : null;
        let placed: number;
        if (line && line.isTextblock && line.content.size === 0 && line.type.name !== "title") {
          placed = $at.before(1);
          tr = tr.replaceWith(placed, $at.after(1), node);
        } else {
          placed = $at.depth >= 1 ? $at.after(1) : $at.pos;
          tr = tr.insert(placed, node);
        }
        // The card selected, as Show in Notebook leaves one: the next key acts on it.
        tr = tr.setSelection(NodeSelection.create(tr.doc, placed));
        editor.view.dispatch(tr.scrollIntoView());
      };
      // Re-analysed since the page opened: the analysis id is read again, once.
      const post = () =>
        postSignalBlock(card.codebook_id, card.key, "detached", analysisGen.current).catch(async (e) => {
          if (!(e instanceof NotebookRequestError) || e.refusal.reason !== "stale_reference") throw e;
          analysisGen.current = (await getNotebook(client)).analysisGen;
          return postSignalBlock(card.codebook_id, card.key, "detached", analysisGen.current);
        });
      post()
        .then((answer) => place(answer.blockId, answer))
        .catch((e) => {
          if (e instanceof NotebookRequestError && e.refusal.reason === "already_in_notebook") {
            const bid = String(e.refusal.body.blockId ?? "");
            if (bid) return place(bid, null);
          }
          refused();
        })
        // The page changed under it past mapping (a server document taken
        // meanwhile): said, never an unhandled rejection.
        .catch(refused);
    },
    [editor, client, t, setStatus],
  );
  useEffect(() => {
    let live = true;
    // The role is the code's (p, m, o), as anonymise.py reads it: `/people`'s
    // `role` is a person's job title (found by review).
    const roleOf = (code: string): Person["role"] =>
      code.startsWith("m") ? "moderator" : code.startsWith("o") ? "observer" : "participant";
    const load = () =>
      Promise.all([getPeople().catch(() => null), getCodebook().catch(() => null)]).then(([who, book]) => {
      // A read that failed keeps what was read before: chips never go blank on a hiccup.
      if (!live || (!who && !book)) return;
      // An answer of another shape (an error body) gives no people and no tags.
      const list: Person[] = Object.entries(who && typeof who === "object" ? who : {})
        .filter(([, p]) => p && typeof p === "object")
        .map(([code, p]) => ({
        code,
        name: p.short_name || p.full_name || "",
        role: roleOf(code),
      }));
      list.sort((a, b) => a.code.localeCompare(b.code, undefined, { numeric: true }));
      const tagList: TagItem[] = [
        ...(book?.groups ?? []).flatMap((g) => (g.tags ?? []).map((tag) => ({ tag, set: g.colour_set }))),
        ...(book?.ungrouped ?? []).map((tag) => ({ tag, set: "" })),
      ]
        .filter(({ tag }) => typeof tag?.id === "number" && typeof tag.name === "string")
        // Coloured as Quotes colours a researcher's tag: its group's tint, or
        // the plain badge for a tag with no group colour (Uncategorised).
        .map(({ tag, set }) => ({ id: tag.id, name: tag.name, bg: set ? getTagBg(set, tag.colour_index ?? 0) : undefined }));
      const before = chipNames();
      if (who) setPeople(list);
      if (book) setTags(tagList);
      setChipNames({
        people: who ? new Map(list.filter((p) => p.name).map((p) => [p.code, p.name])) : before.people,
        tags: book ? new Map(tagList.map((tag) => [tag.id, tag.name])) : before.tags,
        tints: book ? new Map(tagList.map((tag) => [tag.id, tag.bg ?? ""])) : before.tints,
      });
      // The subtitle counts a quote's speaker and a tag by these names.
      const ed = editorRef.current;
      if (ed && !ed.isDestroyed) ed.view.dispatch(ed.state.tr.setMeta(wordCountKey, true));
      });
    void load();
    // A tag added, renamed or merged elsewhere; a person renamed while away.
    const onVisible = () => document.visibilityState === "visible" && void load();
    document.addEventListener("bn:tags-changed", load);
    window.addEventListener("codebook-changed", load);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      live = false;
      document.removeEventListener("bn:tags-changed", load);
      window.removeEventListener("codebook-changed", load);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, []);

  // The Mac's Save Notebook As… asks before its save panel (§12.3): the page
  // saves what is on screen and answers with the title and the open clips.
  useEffect(() => {
    if (!editor) return;
    const onMenu = (e: Event) => {
      const detail = (e as CustomEvent<{ action?: string; result?: unknown }>).detail;
      if (detail?.action !== "prepareNotebookSave") return;
      detail.result = prepareNotebookSave(() => editor.state.doc.firstChild?.textContent.trim() ?? "");
    };
    window.addEventListener("bn:menu-action", onMenu);
    return () => window.removeEventListener("bn:menu-action", onMenu);
  }, [editor]);

  // Format ▸ Insert… (§9.2; no key for now, owner 8 Dec 2026): a "/" at the caret, which opens the menu.
  useEffect(() => {
    if (!editor) return;
    const onMenu = (e: Event) => {
      if ((e as CustomEvent<{ action?: string }>).detail?.action !== "formatInsert" || !editor.isEditable) return;
      // A quote's title or note has the keyboard: Format ▸ Insert… is not the page's then.
      const here = document.activeElement;
      if (here instanceof HTMLInputElement || here instanceof HTMLTextAreaElement) return;
      // A card or blocks selected: a new line below them, as the + beside a block
      // makes. With no text caret there was no keyboard way to write after a card
      // at the page's end or between two cards (accessibility review, 6 Dec).
      const sel = editor.state.selection;
      if (sel instanceof BlockSelection) return addBelow(editor, sel.range[1]);
      if (sel instanceof NodeSelection && sel.$from.depth === 0) return addBelow(editor, sel.$from.index(0));
      const { $from, empty } = sel;
      if (!empty || !$from.parent.isTextblock || $from.parent.type.name === "title") return;
      const before = $from.parent.textBetween(0, $from.parentOffset, undefined, "\ufffc");
      editor.chain().focus(null, { scrollIntoView: false }).insertContent(before && !/\s$/.test(before) ? " /" : "/").run();
    };
    window.addEventListener("bn:menu-action", onMenu);
    return () => window.removeEventListener("bn:menu-action", onMenu);
  }, [editor]);

  // The Mac holds a window's close for the save while this has writing not yet
  // on the server (§4.5, NotebookCloseGuard.swift); otherwise closing is as ever.
  // With the text waiting anywhere else (notebookFlush.ts tells it all).
  useEffect(() => {
    setNotebookDirty(saver.hasUnsaved);
  }, [saver, saveState]);
  useEffect(() => () => setNotebookDirty(false), []);

  // Edit ▸ Undo and Redo on this page (§13): one timeline, newest act wins,
  // between the page's own history and the report's (star, hide, tag and edit
  // on a card here); `undoTimeline.ts`. A card's title or note has its own
  // undo, so they dim while one has the keyboard.
  useEffect(() => {
    if (!editor) return;
    const unwatch = watchUndoStore(editor);
    // A card's title, note or quote words have the keyboard: their own undo.
    const inField = () => {
      const here = document.activeElement;
      return (
        here instanceof HTMLInputElement ||
        here instanceof HTMLTextAreaElement ||
        (here instanceof HTMLElement &&
          here !== editor.view.dom &&
          (here.isContentEditable || here.getAttribute("contenteditable") === "true"))
      );
    };
    let last = "";
    const post = () => {
      const field = inField();
      const now = newestLabels(editor);
      const canUndo = !field && now.canUndo;
      const canRedo = !field && now.canRedo;
      // "Undo Typing", "Undo Star"… each history's own name for its act.
      // A card piece's act is named in the notebook's own strings (CardPieces.tsx).
      const name = (kind: "undo" | "redo", act: string) =>
        i18n.t([`notebook:undo.${kind}.${act}`, `common:undo.${kind}.${act}`]);
      const undoLabel = canUndo && now.undo ? name("undo", now.undo) : null;
      const redoLabel = canRedo && now.redo ? name("redo", now.redo) : null;
      const key = `${canUndo}${canRedo}${undoLabel}${redoLabel}`;
      if (key === last) return;
      last = key;
      postNotebookUndoState(canUndo, canRedo, undoLabel, redoLabel);
    };
    const onMenu = (e: Event) => {
      const action = (e as CustomEvent<{ action?: string }>).detail?.action;
      if ((action !== "notebookUndo" && action !== "notebookRedo") || inField()) return;
      runNewest(editor, action === "notebookUndo" ? "undo" : "redo");
    };
    // In a browser, ⌘Z with a card's button (not the page) focused would go
    // to the report's stack alone (UndoSync): the timeline takes it first. The
    // page's own keys are `NewestUndoKeys`; on the Mac the key is the menu's.
    const onKey = (e: KeyboardEvent) => {
      if (isEmbedded() || !(e.metaKey || e.ctrlKey) || e.altKey || editor.view.hasFocus() || isEditing()) return;
      // Not behind the block menu: its list would no longer say what is there.
      if (document.activeElement?.closest(".bn-nb-block-menu")) return;
      const key = e.key.toLowerCase();
      const kind = key === "z" ? (e.shiftKey ? "redo" : "undo") : key === "y" && e.ctrlKey && !e.metaKey ? "redo" : null;
      if (!kind || !newest(editor, kind)) return;
      // Claimed before it runs: the report's stack must not also take this press.
      e.preventDefault();
      e.stopPropagation();
      runNewest(editor, kind);
    };
    const unsubscribe = subscribeUndo(post);
    post();
    // Again once this commit's effects have run: the one that sets the page
    // read-only comes later in this component.
    let live = true;
    queueMicrotask(() => live && post());
    editor.on("transaction", post);
    // The labels are words: say them again in a new language, and when its
    // strings arrive after the switch (i18n review, 6 Dec: Edit ▸ Undo kept
    // the old language until the next edit).
    i18n.on("languageChanged", post);
    i18n.store.on("added", post);
    document.addEventListener("focusin", post);
    window.addEventListener("bn:menu-action", onMenu);
    window.addEventListener("keydown", onKey, true);
    return () => {
      live = false;
      unwatch();
      unsubscribe();
      editor.off("transaction", post);
      i18n.off("languageChanged", post);
      i18n.store.off("added", post);
      document.removeEventListener("focusin", post);
      window.removeEventListener("bn:menu-action", onMenu);
      window.removeEventListener("keydown", onKey, true);
      postNotebookUndoState(false, false);
    };
    // Read-only arrives with no editor event (setEditable is silent), and
    // changes what Undo would do: the items are posted again (review).
  }, [editor, readOnly]);

  // The Mac's Format menu (§13). Only for the page's own text: while a card's
  // title or note has the keyboard, the menu's key is that field's, not ours.
  useEffect(() => {
    if (!editor) return;
    const onMenu = (e: Event) => {
      const action = (e as CustomEvent<{ action?: string }>).detail?.action;
      if (!action || !editor.isEditable) return;
      const here = document.activeElement;
      if (here && here !== document.body && !editor.view.dom.contains(here)) return;
      if (here instanceof HTMLInputElement || here instanceof HTMLTextAreaElement) return;
      // No scroll on focus: the caret is where the researcher left it (and
      // TipTap's deferred scroll throws in jsdom; found by review).
      const run = editor.chain().focus(null, { scrollIntoView: false });
      if (action === "formatBold") run.toggleBold().run();
      else if (action === "formatItalic") run.toggleItalic().run();
      else if (action === "formatHighlight") run.toggleHighlight().run();
      else if (action === "formatHeading") {
        // Not in a list, where a heading splits it (the bar and the insert menu
        // leave it out there too).
        const { $from, $to } = editor.state.selection;
        if ($from.depth <= 1 && $to.depth <= 1) run.toggleHeading({ level: 2 }).run();
      }
      else if (action === "moveBlockUp" || action === "moveBlockDown") {
        const tr = moveBlockBy(editor.state, action === "moveBlockUp");
        if (tr) editor.view.dispatch(tr);
      }
    };
    window.addEventListener("bn:menu-action", onMenu);
    return () => window.removeEventListener("bn:menu-action", onMenu);
  }, [editor]);

  // Edit ▸ Copy as Markdown, greyed with nothing selected (the Mac app).
  useEffect(() => {
    if (!editor || !isEmbedded()) return;
    let last: boolean | null = null;
    const post = () => {
      const can = !editor.state.selection.empty;
      if (can === last) return;
      last = can;
      postNotebookCopyState(can);
    };
    post();
    editor.on("transaction", post);
    return () => {
      editor.off("transaction", post);
      postNotebookCopyState(false);
    };
  }, [editor]);

  // Format ▸ Move Block Up and Down, greyed where the handler above would do
  // nothing: at the page's ends, with a card's field holding the keyboard, or
  // on a page only being read (accessibility review, 6 Dec).
  useEffect(() => {
    if (!editor) return;
    let last = "";
    const post = () => {
      const here = document.activeElement;
      const ours =
        !readOnly &&
        editor.isEditable &&
        !(here && here !== document.body && !editor.view.dom.contains(here)) &&
        !(here instanceof HTMLInputElement || here instanceof HTMLTextAreaElement);
      const up = ours && moveBlockBy(editor.state, true) !== null;
      const down = ours && moveBlockBy(editor.state, false) !== null;
      const key = `${up}${down}`;
      if (key === last) return;
      last = key;
      postNotebookMoveState(up, down);
    };
    post();
    editor.on("transaction", post);
    document.addEventListener("focusin", post);
    return () => {
      editor.off("transaction", post);
      document.removeEventListener("focusin", post);
      postNotebookMoveState(false, false);
    };
  }, [editor, readOnly]);

  // Quotes ▸ Show in Notebook arrives as #quote=<id> (§13): that quote's block,
  // selected and in view, once its row has loaded. The hash then goes, so a
  // reload or Back doesn't select it again.
  useEffect(() => {
    const m = /^#quote=(.+)$/.exec(window.location.hash);
    if (!editor || !m) return;
    const want = decodeURIComponent(m[1]);
    let at = -1;
    editor.state.doc.forEach((n, pos) => {
      if (at < 0 && n.type.name === "evidence" && blocks.get(String(n.attrs.blockId))?.quote?.id === want) at = pos;
    });
    if (at < 0) {
      // Not in this notebook (taken out meanwhile): let the address go once it has loaded.
      if (blocks.size) window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
      return;
    }
    editor.chain().setNodeSelection(at).scrollIntoView().focus(null, { scrollIntoView: false }).run();
    window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
  }, [editor, blocks]);

  // Text a closed editor could not send: merge the server's evidence changes into
  // it, then save it. Once per editor.
  const carriedDone = useRef(false);
  // Until that merge is done the carried text is unsent, whatever the saver
  // says: it is not saveable (exports wait), and no server text may replace it.
  const carryMerged = useRef(!carried);

  useEffect(() => {
    // Not an edit: TipTap would otherwise announce it as one, and the saver
    // would count the page unsaved and let a change from elsewhere go by.
    editor?.setEditable(!readOnly, false);
  }, [editor, readOnly]);

  /** Fetch the server's notebook and apply its evidence changes to the live
   *  document. Removals win; additions append; the researcher's prose stands. */
  const syncFromServer = useCallback(async () => {
    if (syncing.current || !editor) return;
    if (editor.view.composing) {
      // Never change the document under an input method's composition (§4.5).
      editor.view.dom.addEventListener("compositionend", () => void syncFromServerRef.current(), {
        once: true,
      });
      return;
    }
    syncing.current = true;
    try {
      const server = await getNotebook(client);
      if (server.lineage !== null && initial.lineage !== null && server.lineage !== initial.lineage) {
        setSaveState({ kind: "replaced" });
        return;
      }
      const serverIds = new Set(evidenceIds(server.doc));
      // Text carried from a closed editor is unsent until its merge is done: the
      // saver is told of it only after this, so asking the saver alone let the
      // server's text replace it, and the line said "Saved" (silent-failure
      // review, 6 Dec).
      const unsent = saver.hasUnsaved || !carryMerged.current;
      if (readOnlyRef.current) {
        // Unsaved text of ours is never replaced: taking the notebook back (a
        // click in the page, by Edit Here's path) keeps it.
        if (unsent) return;
        // A snapshot from the window that edits arrived while this read was out:
        // it is newer than anything saved (§4.5.1).
        if (Date.now() - lastLiveAt.current < liveQuietMs) return;
        // Not the editor: show the server's notebook as it is, and send nothing back,
        // so a window that is only reading can never push stale text over newer.
        takeServerDoc(editor, server.doc);
        setBlocks(blocksMap(server.blocks));
        setNotice(server.removedNotice);
        agreedIds.current = serverIds;
        agreedProse.current = proseOf(server.doc);
        saver.rebase(server.revision, server.lineage);
        saver.baseline();
        return;
      }
      // The server holds exactly what this window last sent with no reply (the
      // connection dropped after the server kept it): this window's own save,
      // not another's. Agree with it; what was typed since is sent on top below.
      const lost = saver.unansweredDoc;
      if (lost && proseOf(server.doc) === proseOf(lost) && proseOf(server.doc) !== agreedProse.current) {
        agreedProse.current = proseOf(server.doc);
        agreedIds.current = new Set(evidenceIds(lost));
        saver.settleUnanswered();
      }
      if (proseOf(server.doc) !== agreedProse.current) {
        if (unsent) {
          // Another window wrote since this one last agreed: hold this window's
          // text for the researcher to copy; send nothing over theirs. Carried
          // text is counted as unsent first, so the line, exports and the
          // window's close know it is not saved.
          if (!saver.hasUnsaved) saver.markUnsaved();
          saver.hold();
          setDiverged(true);
          return;
        }
        // Nothing of ours unsent: take the server's notebook as it is.
        takeServerDoc(editor, server.doc);
        setBlocks(blocksMap(server.blocks));
        setNotice(server.removedNotice);
        agreedIds.current = serverIds;
        agreedProse.current = proseOf(server.doc);
        saver.rebase(server.revision, server.lineage);
        saver.baseline();
        saver.resume();
        return;
      }
      const mine = new Set(evidenceIds(editor.getJSON() as NotebookDocNode));
      const tr = editor.state.tr.setMeta(FROM_SERVER, true).setMeta("addToHistory", false);
      // A withdrawal leaves a marker where its evidence was (§11.2); a dismissed
      // notice takes the markers away. The markers carry no id, so new ones take
      // the place of the first removals, in order.
      const serverMarkers = countMarkers(server.doc);
      let localMarkers = 0;
      editor.state.doc.forEach((child) => {
        if (child.type.name === "removedEvidence") localMarkers += 1;
      });
      let toMark = Math.max(0, serverMarkers - localMarkers);
      const ops: { pos: number; mark: boolean }[] = [];
      editor.state.doc.forEach((child, offset) => {
        if (child.type.name === "removedEvidence") {
          if (serverMarkers === 0) ops.push({ pos: offset, mark: false });
          return;
        }
        if (child.type.name !== "evidence") return;
        const id = String(child.attrs.blockId);
        // Gone from the server's document, and it was there when we last agreed:
        // the server removed it (the Quotes card, a withdrawal).
        if (!serverIds.has(id) && agreedIds.current.has(id)) {
          ops.push({ pos: offset, mark: toMark > 0 });
          if (toMark > 0) toMark -= 1;
        }
      });
      const markerType = editor.schema.nodes.removedEvidence;
      for (const op of ops.reverse()) {
        const n = tr.doc.nodeAt(op.pos);
        if (!n) continue;
        if (op.mark) tr.replaceWith(op.pos, op.pos + n.nodeSize, markerType.create());
        else tr.delete(op.pos, op.pos + n.nodeSize);
      }
      const evidenceType = editor.schema.nodes.evidence;
      for (const id of serverIds) {
        // New on the server, and not something we removed ourselves.
        if (!mine.has(id) && !agreedIds.current.has(id)) {
          tr.insert(tr.doc.content.size, evidenceType.create({ blockId: id }));
        }
      }
      if (tr.docChanged) editor.view.dispatch(tr);
      // The server's status and quote, but the researcher's own unsaved title,
      // note and clip state for every block this editor holds.
      setBlocks((prev) => {
        const next = blocksMap(server.blocks);
        // Still in this page but not in that answer: made while the read was in
        // flight (a signal from the insert menu). Kept, or it draws "Loading…"
        // and a title typed meanwhile is lost (review).
        const held = new Set(evidenceIds(editor.getJSON() as NotebookDocNode));
        for (const [id, local] of prev) {
          const fresh = next.get(id);
          if (fresh) {
            next.set(id, { ...fresh, title: local.title, note: local.note, clipOpen: local.clipOpen, card: local.card });
          }
          else if (held.has(id)) next.set(id, local);
        }
        return next;
      });
      setNotice(server.removedNotice);
      agreedIds.current = serverIds;
      saver.rebase(server.revision, server.lineage);
      saver.resume();
      if (tr.docChanged) saver.changed();
    } catch {
      // The poll waits for a clean saver, so a dirty one would never be retried: try again.
      if (saver.hasUnsaved) setTimeout(() => void syncFromServerRef.current(), 3000);
    } finally {
      syncing.current = false;
    }
  }, [client, editor, initial.lineage, saver]);

  const syncFromServerRef = useRef(syncFromServer);
  useLayoutEffect(() => {
    syncFromServerRef.current = syncFromServer;
  }, [syncFromServer]);

  useEffect(() => {
    if (!carried || !editor || carriedDone.current) return;
    carriedDone.current = true;
    const merge = leaseLost ? Promise.resolve() : syncFromServer();
    // Saving it: refused if another window holds the lease, which leaves it
    // unsaved here until a click in the page takes the notebook back.
    void merge.then(() => {
      saver.changed();
      carryMerged.current = true;
      setNotebookBlock("carried", false);
    });
  }, [carried, editor, leaseLost, saver, syncFromServer]);

  // Every window is live (§4.5.1): the window that edits posts its snapshot
  // (the document and every block's fields, what it saves) on the project's
  // notebook channel; a window that is following applies what changed.
  /** Whether this window is the one that edits: it holds the lease and is in
   *  no held state. A window paused by a run still edits once it ends. */
  const holds = !leaseLost && !diverged && saveState.kind !== "leaseHeld" && saveState.kind !== "replaced";
  /** Holding, and free to speak: a window refused during a run, or whose
   *  document the server refused, stays silent (§4.5.1). */
  const speaks = holds && saveState.kind !== "paused" && saveState.kind !== "invalid";
  const holdsRef = useRef(holds);
  const speaksRef = useRef(speaks);
  useLayoutEffect(() => {
    holdsRef.current = holds;
    speaksRef.current = speaks;
  }, [holds, speaks]);
  const liveChannel = useRef<LiveChannel | null>(null);
  /** The pen's epoch as this page last knew it: it only rises with each
   *  handover. A snapshot of an older epoch is from a window that has since
   *  stood down; a holder that hears a newer one stands down (§4.5.1). Kept
   *  for the page, not this editor, which remounts on a lens switch or reload. */
  const epoch = penOf(client);
  /** The lease is being taken after the pen came: the renew timer's answer in
   *  the meantime may still name the window that gave it. */
  const takingLease = useRef(false);
  /** The pen was handed over and "taken" has not come back yet. */
  const awaitingTaken = useRef<ReturnType<typeof setTimeout> | null>(null);
  /** This window asked for the pen and is waiting: the timer is the silence
   *  that means no window holds it on the channel. */
  const asking = useRef<ReturnType<typeof setTimeout> | null>(null);
  /** The editing window left ("free") and none has taken the pen since: a
   *  click or key here takes it from the server at once, with nobody to ask. */
  const penFree = useRef(false);
  /** This window is saving to hand the pen over. */
  const handing = useRef(false);
  /** Edit Here's path, which takes the lease from the server and keeps any
   *  unsaved text: the pen's fallback when no window answers on the channel. */
  const takeFromServer = useRef<() => Promise<void>>(async () => {});
  /** The block fields of the last snapshot: rows fetched later keep them. */
  const liveFields = useRef<LiveFields | null>(null);
  const postTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const postNow = useCallback(() => {
    if (!speaksRef.current || !liveChannel.current) return;
    const snap = saver.snapshotForLive();
    liveChannel.current.post({ kind: "snapshot", from: client, lineage: saver.currentLineage, epoch: epoch.current, ...snap });
  }, [client, saver, epoch]);
  const postSoon = useCallback(() => {
    if (postTimer.current !== null || !speaksRef.current) return;
    postTimer.current = setTimeout(() => {
      postTimer.current = null;
      postNow();
    }, LIVE_POST_MS);
  }, [postNow]);
  // Any change to the document, typed or not (a server change, a dropped
  // block), and any change to a block's fields.
  useEffect(() => {
    if (!editor) return;
    const onTransaction = ({ transaction }: { transaction: Transaction }) => {
      if (transaction.docChanged) postSoon();
    };
    editor.on("transaction", onTransaction);
    return () => {
      editor.off("transaction", onTransaction);
    };
  }, [editor, postSoon]);
  useEffect(() => {
    postSoon();
  }, [blocks, postSoon]);

  /** Rows for blocks a snapshot names that this window has never loaded (a
   *  signal card added in the editing window). The document is not touched. */
  const fetchingRows = useRef(false);
  /** Block ids already asked for: one the server never returns is not asked
   *  for again on every snapshot. */
  const askedRows = useRef(new Set<string>());
  const fetchRows = useCallback(async () => {
    if (fetchingRows.current) return;
    fetchingRows.current = true;
    try {
      const server = await getNotebook(client);
      setBlocks((prev) => {
        const next = blocksMap(server.blocks);
        for (const [id, b] of prev) if (!next.has(id)) next.set(id, b);
        for (const [id, f] of Object.entries(liveFields.current ?? {})) {
          const b = next.get(id);
          if (b) {
            next.set(id, {
              ...b,
              title: f.title ?? b.title,
              note: f.note ?? b.note,
              clipOpen: f.clipOpen ?? b.clipOpen,
              card: f.card !== undefined ? f.card : b.card,
            });
          }
        }
        return next;
      });
    } catch {
      // The next snapshot that names it asks again.
    } finally {
      fetchingRows.current = false;
    }
  }, [client]);

  /** Once the channel has been quiet this long, a following window checks the
   *  server whether or not the revision moved: the editing window may have
   *  gone without saving its last words, which no window can save yet. */
  const quietTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const armQuiet = useCallback(() => {
    if (quietTimer.current !== null) clearTimeout(quietTimer.current);
    quietTimer.current = setTimeout(() => {
      quietTimer.current = null;
      if (!holdsRef.current && !saver.hasUnsaved) void syncFromServerRef.current();
    }, liveQuietMs);
  }, [saver]);
  /** The holder's last clip states: a reader's own open clip is left alone
   *  unless the editing window opened or closed that clip itself. */
  const onLive = useRef<(m: LiveMessage) => void>(() => {});
  // The handler reads this render's editor and saver: kept current after each render.
  useLayoutEffect(() => {
    if (!editor) return;
    const post = (msg: LiveMessage) => liveChannel.current?.post(msg);
    /** Stop editing without a word: the window reads on, live. */
    const standDown = () => {
      holdsRef.current = false;
      speaksRef.current = false;
      readOnlyRef.current = true;
      setLeaseLost(true);
    };
    /** Show what the editing window shows; false when it was not taken. */
    const applySnapshot = (m: LiveSnapshot): boolean => {
      if (saveState.kind === "replaced") return false;
      // Another notebook (a Re-analyse): the server says which, and replaced
      // is shown. A notebook with no lineage yet (never saved) is the same one.
      if (m.lineage && saver.currentLineage && m.lineage !== saver.currentLineage) {
        void syncFromServerRef.current();
        return false;
      }
      // Text of this window's own, unsent, is never replaced (§4.5).
      if (saver.hasUnsaved || !carryMerged.current || editor.view.composing) return false;
      lastLiveAt.current = Date.now();
      armQuiet();
      const before = liveFields.current;
      liveFields.current = m.blocks;
      takeServerDoc(editor, m.doc);
      const shown = evidenceIds(m.doc);
      const unknown = shown.some((id) => !blocksRef.current.has(id) && !askedRows.current.has(id));
      setBlocks((prev) => {
        let next: Map<string, NotebookBlock> | null = null;
        for (const [id, f] of Object.entries(m.blocks)) {
          const b = prev.get(id);
          if (!b) continue;
          // A clip the reader opened stays open unless the editing window itself
          // opened or closed that clip since its last snapshot.
          const clipMoved = f.clipOpen !== undefined && f.clipOpen !== before?.[id]?.clipOpen;
          const now = {
            title: f.title ?? b.title,
            note: f.note ?? b.note,
            clipOpen: clipMoved ? (f.clipOpen ?? b.clipOpen) : b.clipOpen,
            card: f.card !== undefined ? f.card : (b.card ?? null),
          };
          if (
            b.title === now.title &&
            b.note === now.note &&
            b.clipOpen === now.clipOpen &&
            sameVersion(b.card, now.card)
          ) {
            continue;
          }
          next ??= new Map(prev);
          next.set(id, { ...b, ...now });
        }
        return next ?? prev;
      });
      if (unknown) {
        for (const id of shown) if (!blocksRef.current.has(id)) askedRows.current.add(id);
        void fetchRows();
      }
      return true;
    };
    /** The editing window was asked for the pen: save, then hand it over. */
    const handOver = async (to: string) => {
      // Carried text not yet merged is unsent, whatever the saver says.
      if (!speaksRef.current || handing.current || !carryMerged.current) {
        post({ kind: handing.current ? "wait" : "no", from: client, to });
        return;
      }
      handing.current = true;
      post({ kind: "wait", from: client, to });
      try {
        // Never under an input method's composition (§4.5).
        if (editor.view.composing) {
          await new Promise<void>((done) =>
            editor.view.dom.addEventListener("compositionend", () => done(), { once: true }),
          );
        }
        const saved = await saver.flush();
        if (!saved || !holdsRef.current || editor.isDestroyed) {
          post({ kind: "no", from: client, to });
          return;
        }
        epoch.current = nextEpoch(epoch.current);
        const given = epoch.current;
        post({
          kind: "pen",
          from: client,
          to,
          revision: saver.currentRevision,
          lineage: saver.currentLineage,
          epoch: epoch.current,
          ...saver.snapshotForLive(),
        });
        standDown();
        // The taker says "taken". If it went away instead (closed between the
        // two), nobody would hold the pen: take it back.
        awaitingTaken.current = setTimeout(() => {
          awaitingTaken.current = null;
          if (epoch.current === given) resume();
        }, PEN_TAKEN_MS);
      } finally {
        handing.current = false;
      }
    };
    /** Edit again after handing the pen to a window that did not take it. */
    const resume = () => {
      if (editor.isDestroyed) return;
      holdsRef.current = true;
      speaksRef.current = true;
      readOnlyRef.current = false;
      setLeaseLost(false);
    };
    /** The pen arrived: this window edits, from what the other window saved. */
    const takePen = (m: Extract<LiveMessage, { kind: "pen" }>) => {
      // Not shown (this window's own unsent text, a composition, another
      // notebook): editing from its own copy would save that copy over what
      // the giver just saved. Edit Here's path checks it against the server.
      if (!applySnapshot(m)) {
        epoch.current = m.epoch;
        void takeFromServer.current();
        return;
      }
      epoch.current = m.epoch;
      saver.rebase(m.revision, m.lineage);
      const now = editor.getJSON() as NotebookDocNode;
      agreedIds.current = new Set(evidenceIds(now));
      agreedProse.current = proseOf(now);
      saver.baseline();
      saver.resume();
      holdsRef.current = true;
      speaksRef.current = true;
      readOnlyRef.current = false;
      takingLease.current = true;
      setLeaseLost(false);
      setSaveState({ kind: "saved" });
      post({ kind: "taken", from: client, epoch: m.epoch });
      // The click or key that asked for the pen was in this page: once it is
      // editable (the next frame), the keyboard is here, unless something else
      // took it meanwhile (a menu the same click opened).
      requestAnimationFrame(() => {
        const active = document.activeElement;
        const free = !active || active === document.body || editor.view.dom.contains(active);
        if (!editor.isDestroyed && document.hasFocus() && free) editor.view.focus();
      });
      // The server's lease follows the pen. A take refused (a run starting) or
      // lost is tried again; still refused, this window stands down rather than
      // edit what it cannot save.
      const take = (tries: number) => {
        takeLease(client)
          .then(() => {
            takingLease.current = false;
          })
          .catch(() => {
            if (tries > 1 && !editor.isDestroyed && holdsRef.current) {
              setTimeout(() => take(tries - 1), 1000);
              return;
            }
            takingLease.current = false;
            if (holdsRef.current) standDown();
          });
      };
      take(5);
    };
    onLive.current = (m: LiveMessage) => {
      if (m.from === client || editor.isDestroyed) return;
      if ("to" in m && m.to !== client) {
        // The pen went to another window while this one was waiting: ask again,
        // and the new holder answers.
        if (m.kind === "pen" && asking.current !== null) {
          clearTimeout(asking.current);
          asking.current = null;
          claimPen.current();
        }
        return;
      }
      if (m.kind === "snapshot" || m.kind === "taken" || m.kind === "pen") penFree.current = false;
      switch (m.kind) {
        case "hello":
          if (holdsRef.current) postNow();
          return;
        case "pen?":
          if (holdsRef.current) void handOver(m.from);
          return;
        case "wait":
          // The holder is saving: a slow save is not silence.
          if (asking.current !== null) {
            clearTimeout(asking.current);
            asking.current = setTimeout(() => {
              asking.current = null;
              void takeFromServer.current();
            }, PEN_SAVE_MS);
          }
          return;
        case "no":
          if (asking.current !== null) clearTimeout(asking.current);
          asking.current = null;
          return;
        case "pen":
          if (asking.current === null) {
            // Not asking any more (the researcher went back, or the wait ran
            // out): the giver takes it back.
            post({ kind: "back", from: client, to: m.from, epoch: m.epoch });
            return;
          }
          clearTimeout(asking.current);
          asking.current = null;
          takePen(m);
          return;
        case "free":
          // Nobody edits now. Coming forward takes nothing (owner, 8 Dec 2026):
          // the next click or key in a window takes the pen, from the server,
          // with nobody left on the channel to ask.
          if (!holdsRef.current && m.epoch >= epoch.current) penFree.current = true;
          return;
        case "back":
          if (m.epoch === epoch.current && !holdsRef.current) {
            if (awaitingTaken.current !== null) clearTimeout(awaitingTaken.current);
            awaitingTaken.current = null;
            resume();
          }
          return;
        case "taken":
          if (m.epoch === epoch.current && awaitingTaken.current !== null) {
            clearTimeout(awaitingTaken.current);
            awaitingTaken.current = null;
          }
          if (m.epoch > epoch.current) {
            epoch.current = m.epoch;
            if (holdsRef.current) standDown();
          }
          return;
        case "snapshot":
          if (m.epoch < epoch.current) return; // from a window that has since stood down
          if (holdsRef.current) {
            // Another window edits under a newer pen: this one stands down.
            if (m.epoch > epoch.current) {
              epoch.current = m.epoch;
              standDown();
            }
            return;
          }
          epoch.current = m.epoch;
          applySnapshot(m);
          return;
      }
    };
  });
  /** Ask for the pen: on a click or a key in the page. Bringing the window
   *  forward only gets it ready (owner, 8 Dec 2026): the editing window saves
   *  as its own window loses focus, so the handover the click asks for is quick. */
  const claimPen = useRef<() => void>(() => {});
  useLayoutEffect(() => {
    claimPen.current = () => {
      if (holdsRef.current || asking.current !== null || !editor || editor.isDestroyed) return;
      // A window holding writing the server moved past keeps it, to copy; one
      // replaced by Re-analyse, or refused during a run, has nothing to take.
      if (diverged || saveState.kind === "replaced" || saveState.kind === "paused") return;
      // Asked on the channel even with unsent text of its own, so the editing
      // window saves first; the pen's snapshot is then not shown here (the text
      // is kept) and Edit Here's path checks the text against the server (§4.5).
      if (!liveChannel.current || penFree.current) {
        penFree.current = false;
        void takeFromServer.current();
        return;
      }
      liveChannel.current.post({ kind: "pen?", from: client });
      asking.current = setTimeout(() => {
        asking.current = null;
        void takeFromServer.current();
      }, PEN_SILENCE_MS);
    };
  });
  useEffect(() => {
    if (!editor) return;
    const claim = () => claimPen.current();
    const dom = editor.view.dom;
    // A right-click is for a menu, not for writing.
    const press = (e: MouseEvent) => {
      if (e.button === 0) claim();
    };
    // A page that only reads may have no keyboard focus in the editor: a key
    // anywhere in the notebook, or on the page itself, asks.
    const key = (e: KeyboardEvent) => {
      const t = e.target as Node | null;
      if (t === document.body || (t && dom.closest(".bn-notebook")?.contains(t))) claim();
    };
    // Leaving the window: the editing one saves (§4.5.1), and a window still
    // asking stops, so a pen that comes late goes back.
    const blur = () => {
      if (holdsRef.current) void saver.flush();
      if (asking.current !== null) {
        clearTimeout(asking.current);
        asking.current = null;
      }
    };
    window.addEventListener("blur", blur);
    dom.addEventListener("mousedown", press);
    document.addEventListener("keydown", key, true);
    return () => {
      window.removeEventListener("blur", blur);
      dom.removeEventListener("mousedown", press);
      document.removeEventListener("keydown", key, true);
    };
  }, [editor, saver]);
  // A window that stops being the editor (it lost the open-together claim, or
  // another window took the notebook) ignored every snapshot while it held:
  // it asks for what the editing window shows.
  const heldBefore = useRef(holds);
  useEffect(() => {
    if (heldBefore.current && !holds) liveChannel.current?.post({ kind: "hello", from: client });
    heldBefore.current = holds;
  }, [holds, client]);
  useEffect(() => {
    const channel = openLiveChannel((m) => onLive.current(m));
    liveChannel.current = channel;
    // A window that opens following asks the editing window for what it shows.
    if (!holdsRef.current) channel?.post({ kind: "hello", from: client });
    return () => {
      if (postTimer.current !== null) clearTimeout(postTimer.current);
      postTimer.current = null;
      if (asking.current !== null) clearTimeout(asking.current);
      asking.current = null;
      if (awaitingTaken.current !== null) clearTimeout(awaitingTaken.current);
      awaitingTaken.current = null;
      if (quietTimer.current !== null) clearTimeout(quietTimer.current);
      // Leaving the notebook while editing: once the last save has landed (the
      // saver outlives this editor), say the pen is free, on a channel of its
      // own since this one closes now. Not before: a window that took the
      // notebook first would have that save refused.
      if (holdsRef.current) {
        const at = epoch.current;
        void saver.flush().then((saved) => {
          if (!saved) return;
          const free = openLiveChannel(() => {});
          free?.post({ kind: "free", from: client, epoch: at });
          free?.close();
        });
      }
      quietTimer.current = null;
      liveChannel.current = null;
      channel?.close();
    };
  }, [client, saver, epoch]);

  const serverRevision = useNotebookRevision();
  useEffect(() => {
    if (serverRevision === null || serverRevision <= saver.currentRevision || saver.hasUnsaved) return;
    // The condition poll reports the notebook's revision; a move this window did
    // not make is a change from elsewhere. Except while following a window that
    // is live on the channel: its snapshots, newer than anything saved, are what
    // this window shows, and the server's copy would take it back in time. The
    // quiet timer (armQuiet) checks the server once the channel goes quiet.
    if (!holdsRef.current && Date.now() - lastLiveAt.current < liveQuietMs) return;
    void syncFromServer();
  }, [serverRevision, saver, syncFromServer]);

  useEffect(() => {
    if (saveState.kind === "conflict") void syncFromServer();
  }, [saveState, syncFromServer]);

  // Keep the lease while open; lose it quietly if another window took it.
  // Claimed at once, not first on the timer: loading the notebook writes nothing
  // on the server, so two windows opened within one renewal both took
  // themselves for the editor (found by the two-window e2e, 8 Dec 2026). The
  // claim does write: opening an editor creates the notebook's row and takes
  // the lease. The server serialises
  // the claims; the window that loses opens read-only.
  useEffect(() => {
    if (readOnly) return;
    const renew = () => {
      renewLease(client)
        .then((a) => {
          // While the lease is being taken after a handover, a "no" may still
          // name the window that gave it.
          if (a.held === false && !takingLease.current) setLeaseLost(true);
        })
        .catch(() => {});
    };
    renew();
    const timer = setInterval(renew, LEASE_RENEW_MS);
    return () => clearInterval(timer);
  }, [client, readOnly]);

  // An export reads the saved notebook: it saves what is on screen first. Carried
  // text is not saveable until it has been merged with the server's (above).
  useEffect(() => {
    setNotebookFlusher(() => (carryMerged.current ? saver.flush() : Promise.resolve(false)));
    return () => setNotebookFlusher(null);
  }, [saver]);

  // Save on leaving: the lens, the window, the page.
  useEffect(() => {
    const onHide = () => {
      if (document.visibilityState === "hidden") void saver.flush();
    };
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      if (saver.hasUnsaved) {
        void saver.flush();
        e.preventDefault();
      }
    };
    const onPageHide = () => releaseLease(client);
    window.addEventListener("pagehide", onPageHide);
    document.addEventListener("visibilitychange", onHide);
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => {
      document.removeEventListener("visibilitychange", onHide);
      window.removeEventListener("beforeunload", onBeforeUnload);
      window.removeEventListener("pagehide", onPageHide);
      // Leaving the lens: freeze what was on screen; if it cannot be saved now,
      // the saver keeps trying after the editor has gone (never discarded).
      const final = saver.snapshot();
      const agreed = [...agreedIds.current];
      if (carried && !carryMerged.current) {
        // Closed before the carried text was merged: the saver never counted
        // it, so it would have been dropped here. Kept aside as it now stands
        // (with anything typed since), against what it was last agreed with.
        saver.dispose();
        keepUnmerged({ ...final, agreed: carried.agreed, agreedProse: carried.agreedProse });
        return;
      }
      saver.detach(final);
      if (!saver.hasUnsaved) {
        saver.dispose();
        return;
      }
      // Kept before the flush resolves, so a lens opened meanwhile drains it.
      keepDetached(saver, { ...final, agreed, agreedProse: agreedProse.current });
      void saver.flush().then((ok) => {
        if (ok && detached?.saver === saver) {
          setDetached(null);
          saver.dispose();
        }
      });
    };
    // `carried` is fixed for this editor's life (the lens remounts it per load).
  }, [saver, client, carried]);

  const editHere = useCallback(async () => {
    try {
      await takeLease(client);
    } catch {
      setStatus(t("editHereFailed"));
      return;
    }
    // Said on the channel: a window that still thinks it edits stands down,
    // rather than two editing under one epoch (review, 8 Dec).
    const pen = penOf(client);
    pen.current = nextEpoch(pen.current);
    liveChannel.current?.post({ kind: "taken", from: client, epoch: pen.current });
    if (!saver.hasUnsaved) {
      onReload(); // nothing of ours to keep: start from what the server holds
      return;
    }
    // This window's unsaved text stays; it becomes the editor and saves it.
    readOnlyRef.current = false; // the sync must merge, not replace (render comes later)
    setLeaseLost(false);
    setSaveState({ kind: "pending" });
    saver.resume();
    void syncFromServer();
  }, [client, onReload, saver, syncFromServer, t, setStatus]);

  useLayoutEffect(() => {
    takeFromServer.current = editHere;
  }, [editHere]);

  const discardMine = useCallback(() => {
    saver.discard();
    onReload();
  }, [saver, onReload]);

  const dismiss = useCallback(async () => {
    try {
      await dismissNotice();
    } catch {
      return; // the notice stays: the server still has it
    }
    setNotice(0);
    void syncFromServer();
  }, [syncFromServer]);

  const ctx = useMemo<NotebookCtx>(
    () => ({ blocks, byId: host.byId, renderCard, setField, setCard, setClipOpen, readOnly }),
    [blocks, host.byId, renderCard, setField, setCard, setClipOpen, readOnly],
  );

  const saveLine = saver.stranded
    ? t("unsavedChanges")
    : SAVE_KEYS[saveState.kind]
      ? t(SAVE_KEYS[saveState.kind] as string)
      : "";
  // Only a save that went wrong is said aloud; the routine ones are shown.
  const saveAlarm = saver.stranded || saveState.kind === "failed" || saveState.kind === "conflict" ? saveLine : "";

  return (
    <section className="bn-notebook" data-readonly={readOnly || undefined}>
      <NotebookTypeMeasure />
      {diverged ? (
        <div className="bn-nb-banner" role="note">
          <span>{t("banner.diverged")}</span>
          <button type="button" className="bn-nb-banner-btn" onClick={discardMine}>
            {t("discardMine")}
          </button>
        </div>
      ) : null}
      {saveState.kind === "replaced" ? (
        <div className="bn-nb-banner" role="note">{t("banner.replaced")}</div>
      ) : null}
      {saveState.kind === "paused" ? (
        <div className="bn-nb-banner" role="note">{t("sync.runInProgressTitle", { ns: "common" })}</div>
      ) : null}
      {saveState.kind === "invalid" ? (
        <div className="bn-nb-banner" role="note">{t("banner.invalid")}</div>
      ) : null}
      {notice > 0 ? (
        <div className="bn-nb-banner" role="note">
          <span>{t("removedNotice", { count: notice })}</span>
          <button type="button" className="bn-nb-banner-btn" onClick={dismiss}>
            {t("dismiss")}
          </button>
        </div>
      ) : null}
      <NotebookContext.Provider value={ctx}>
        {/* Hosts the selection's block frames, behind the page (theme/molecules/block-frame.css). */}
        <EditorContent editor={editor} className="bn-block-frame-host" />
      </NotebookContext.Provider>
      {editor ? <FormatBar editor={editor} editable={!readOnly} /> : null}
      {editor ? (
        <InsertMenu
          editor={editor}
          people={people}
          tags={tags}
          signals={signals}
          onSignal={addSignal}
          editable={!readOnly}
        />
      ) : null}
      {editor ? <GutterPlus editor={editor} editable={!readOnly} /> : null}
      {blockMenuAt && editor ? (
        <BlockMenuPanel
          menu={blockMenuAt.menu}
          x={blockMenuAt.x}
          y={blockMenuAt.y}
          page={editor.view.dom}
          onRefocus={() => editor.view.focus()}
          onClose={closeBlockMenu}
          onChoose={(item) => {
            closeBlockMenu();
            runBlockCommand(item.command);
          }}
        />
      ) : null}
      <p className="bn-nb-save">{status.text || saveLine}</p>
      {/* What is announced: messages about acts, each a new node, and a save
          that went wrong. Not "Saving…" and "Saved" after every pause in
          typing, which would talk over everything else (accessibility
          review, 6 Dec). */}
      <p className="bn-sr-only" role="status" aria-live="polite">
        {status.text ? <span key={status.n}>{status.text}</span> : null}
        {saveAlarm ? <span>{saveAlarm}</span> : null}
      </p>
    </section>
  );
}
