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
  createContext,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useTranslation } from "react-i18next";
import { EditorContent, NodeViewWrapper, useEditor, type Editor, type ReactNodeViewProps } from "@tiptap/react";
import { Placeholder, UndoRedo } from "@tiptap/extensions";
import { useQuoteCards, useReportQuotes } from "../quoteCardHost";
import { useNotebookRevision } from "../../contexts/ConditionStore";
import { toggleStar } from "../../contexts/QuotesContext";
import type { QuoteResponse } from "../../utils/types";
import { baseExtensions, evidenceIds, toServerDoc } from "./schema";
import { EvidenceGuard, FROM_SERVER, evidenceNode } from "./evidence";
import { NotebookSaver, type SaveState } from "./saver";
import {
  dismissNotice,
  getNotebook,
  newClientId,
  NotebookRequestError,
  releaseLease,
  renewLease,
  takeLease,
  type NotebookBlock,
  type NotebookDocNode,
  type NotebookResponse,
} from "./notebookApi";
import "./notebook.css";
import { ensureNotebookStrings } from "./notebookStrings";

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
  readOnly: boolean;
}

const NotebookContext = createContext<NotebookCtx | null>(null);

/** One evidence block: the researcher's title, the shipped card, their note. */
function EvidenceView({ node, selected }: ReactNodeViewProps) {
  const ctx = useContext(NotebookContext);
  const { t } = useTranslation("notebook");
  const blockId = String(node.attrs.blockId);
  const block = ctx?.blocks.get(blockId);
  const q = block?.quote ? ctx?.byId.get(block.quote.id) : undefined;
  let body: ReactNode;
  if (!block || (block.status === "ok" && !q)) {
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
  const label = block?.quote
    ? t("blockLabel", { code: block.quote.participant, title: block.title })
    : t("blockLabelUnknown");
  return (
    <NodeViewWrapper
      className={`bn-nb-evidence${selected ? " bn-selected" : ""}`}
      data-status={block?.status ?? "loading"}
      role="group"
      aria-label={label}
    >
      <span className="bn-nb-grip" data-drag-handle="" contentEditable={false} aria-hidden="true" />
      <input
        className="bn-nb-embed-title"
        value={block?.title ?? ""}
        placeholder={t("blockTitlePlaceholder")}
        aria-label={t("blockTitleLabel")}
        disabled={ctx?.readOnly}
        onChange={(e) => ctx?.setField(blockId, "title", e.target.value)}
      />
      {body}
      <textarea
        className="bn-nb-note"
        rows={1}
        value={block?.note ?? ""}
        placeholder={t("notePlaceholder")}
        aria-label={t("noteLabel")}
        disabled={ctx?.readOnly}
        onChange={(e) => ctx?.setField(blockId, "note", e.target.value)}
      />
    </NodeViewWrapper>
  );
}

/** The lens: loads the notebook, then mounts the editor with it. */
export function NotebookLens() {
  const { t } = useTranslation("notebook");
  const [client] = useState(newClientId);
  const [loaded, setLoaded] = useState<NotebookResponse | null>(null);
  const [failed, setFailed] = useState(false);
  const [generation, setGeneration] = useState(0);
  const [stringsReady, setStringsReady] = useState(false);

  useEffect(() => {
    void ensureNotebookStrings().then(() => setStringsReady(true));
  }, []);

  const reload = useCallback(() => {
    getNotebook(client)
      .then((nb) => {
        setLoaded(nb);
        setFailed(false);
        setGeneration((g) => g + 1);
      })
      .catch(() => setFailed(true));
  }, [client]);

  useEffect(() => {
    reload();
  }, [reload]);

  if (!stringsReady) return null;
  if (failed) return <p className="bn-empty-state">{t("loadFailed")}</p>;
  if (!loaded) return <p className="bn-empty-state" aria-busy="true">{t("status.loading")}</p>;
  return <NotebookEditor key={generation} initial={loaded} client={client} onReload={reload} />;
}

function blocksMap(list: NotebookBlock[]): Map<string, NotebookBlock> {
  return new Map(list.map((b) => [b.blockId, b]));
}

function NotebookEditor({
  initial,
  client,
  onReload,
}: {
  initial: NotebookResponse;
  client: string;
  onReload: () => void;
}) {
  const { t } = useTranslation("notebook");
  const host = useReportQuotes("Notebook");
  const [blocks, setBlocks] = useState(() => blocksMap(initial.blocks));
  const blocksRef = useRef(blocks);
  useLayoutEffect(() => {
    blocksRef.current = blocks;
  }, [blocks]);
  const [saveState, setSaveState] = useState<SaveState>({ kind: "saved" });
  const [notice, setNotice] = useState(initial.removedNotice);
  const [status, setStatus] = useState("");
  const [leaseLost, setLeaseLost] = useState(initial.lease.heldByOther);
  const editorRef = useRef<Editor | null>(null);
  /** Block ids the server held when this editor last agreed with it. */
  const agreedIds = useRef(new Set(evidenceIds(initial.doc)));
  const syncing = useRef(false);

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
            const doc = toServerDoc((ed?.getJSON() ?? initial.doc) as NotebookDocNode);
            const fields: Record<string, { title: string; note: string; clipOpen: boolean }> = {};
            for (const b of blocksRef.current.values()) {
              fields[b.blockId] = { title: b.title, note: b.note, clipOpen: b.clipOpen };
            }
            return { doc, blocks: fields };
          },
        },
        onState: setSaveState,
        onSaved: (sent) => {
          agreedIds.current = new Set(evidenceIds(sent.doc));
        },
        onDropped: (ids) => {
          const ed = editorRef.current;
          if (!ed) return;
          const drop = new Set(ids);
          const tr = ed.state.tr.setMeta(FROM_SERVER, true).setMeta("addToHistory", false);
          const positions: number[] = [];
          ed.state.doc.forEach((child, offset) => {
            if (child.type.name === "evidence" && drop.has(String(child.attrs.blockId))) positions.push(offset);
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

  const readOnly =
    leaseLost || saveState.kind === "leaseHeld" || saveState.kind === "replaced" ||
    saveState.kind === "paused" || saveState.kind === "invalid";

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

  const editor = useEditor({
    extensions: [
      ...baseExtensions(),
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
      UndoRedo,
      Placeholder.configure({
        placeholder: ({ node }) => (node.type.name === "title" ? t("titlePlaceholder") : ""),
        showOnlyCurrent: false,
      }),
    ],
    content: initial.doc as unknown as Record<string, unknown>,
    shouldRerenderOnTransaction: false,
    editorProps: { attributes: { class: "bn-nb-doc", "aria-label": t("editorLabel") } },
    onUpdate: () => saver.changed(),
  });
  useLayoutEffect(() => {
    editorRef.current = editor;
    // The loaded document is the server's: TipTap's normalising of it is not an edit.
    if (editor) saver.baseline();
  }, [editor, saver]);

  useEffect(() => {
    editor?.setEditable(!readOnly);
  }, [editor, readOnly]);

  /** Fetch the server's notebook and apply its evidence changes to the live
   *  document. Removals win; additions append; the researcher's prose stands. */
  const syncFromServer = useCallback(async () => {
    if (syncing.current || !editor) return;
    syncing.current = true;
    try {
      const server = await getNotebook(client);
      if (server.lineage !== null && initial.lineage !== null && server.lineage !== initial.lineage) {
        setSaveState({ kind: "replaced" });
        return;
      }
      const serverIds = new Set(evidenceIds(server.doc));
      const mine = new Set(evidenceIds(editor.getJSON() as NotebookDocNode));
      const tr = editor.state.tr.setMeta(FROM_SERVER, true).setMeta("addToHistory", false);
      const removals: number[] = [];
      editor.state.doc.forEach((child, offset) => {
        if (child.type.name !== "evidence") return;
        const id = String(child.attrs.blockId);
        // Gone from the server's document, and it was there when we last agreed:
        // the server removed it (the Quotes card, a withdrawal).
        if (!serverIds.has(id) && agreedIds.current.has(id)) removals.push(offset);
      });
      for (const pos of removals.reverse()) {
        const n = tr.doc.nodeAt(pos);
        if (n) tr.delete(pos, pos + n.nodeSize);
      }
      const evidenceType = editor.schema.nodes.evidence;
      for (const id of serverIds) {
        // New on the server, and not something we removed ourselves.
        if (!mine.has(id) && !agreedIds.current.has(id)) {
          tr.insert(tr.doc.content.size, evidenceType.create({ blockId: id }));
        }
      }
      if (tr.docChanged) editor.view.dispatch(tr);
      setBlocks(blocksMap(server.blocks));
      setNotice(server.removedNotice);
      agreedIds.current = serverIds;
      saver.rebase(server.revision, server.lineage);
      saver.resume();
      if (tr.docChanged) saver.changed();
    } catch {
      /* the next revision move retries */
    } finally {
      syncing.current = false;
    }
  }, [client, editor, initial.lineage, saver]);

  // The condition poll reports the notebook's revision; a move we did not make
  // is a change from elsewhere.
  const serverRevision = useNotebookRevision();
  useEffect(() => {
    if (serverRevision !== null && serverRevision > saver.currentRevision && !saver.hasUnsaved) {
      void syncFromServer();
    }
  }, [serverRevision, saver, syncFromServer]);

  useEffect(() => {
    if (saveState.kind === "conflict") void syncFromServer();
  }, [saveState, syncFromServer]);

  // Keep the lease while open; lose it quietly if another window took it.
  useEffect(() => {
    if (readOnly) return;
    const timer = setInterval(() => {
      renewLease(client)
        .then((a) => {
          if (a.held === false) setLeaseLost(true);
        })
        .catch(() => {});
    }, LEASE_RENEW_MS);
    return () => clearInterval(timer);
  }, [client, readOnly]);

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
      void saver.flush().finally(() => saver.dispose());
    };
  }, [saver, client]);

  const editHere = useCallback(async () => {
    try {
      await takeLease(client);
      onReload();
    } catch (e) {
      if (e instanceof NotebookRequestError) setStatus(t("editHereFailed"));
    }
  }, [client, onReload, t]);

  const dismiss = useCallback(async () => {
    await dismissNotice().catch(() => {});
    setNotice(0);
    void syncFromServer();
  }, [syncFromServer]);

  const ctx = useMemo<NotebookCtx>(
    () => ({ blocks, byId: host.byId, renderCard, setField, readOnly }),
    [blocks, host.byId, renderCard, setField, readOnly],
  );

  return (
    <section className="bn-notebook" data-readonly={readOnly || undefined}>
      {leaseLost || saveState.kind === "leaseHeld" ? (
        <div className="bn-nb-banner" role="note">
          <span>{t("banner.otherWindow")}</span>
          <button type="button" className="bn-nb-banner-btn" onClick={editHere}>
            {t("editHere")}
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
        <EditorContent editor={editor} />
      </NotebookContext.Provider>
      <p className="bn-nb-save" role="status" aria-live="polite">
        {status || (SAVE_KEYS[saveState.kind] ? t(SAVE_KEYS[saveState.kind] as string) : "")}
      </p>
    </section>
  );
}
