/**
 * Export Notebook… and Save Notebook As (docs/design-notebook.md §12.2, §12.3):
 * the Export Report dialog's shape and words where they are the same thing
 * (Remove participant names from labels, Cancel, Export).
 *
 * - **What is on screen is saved first**, then the saved notebook is exported.
 * - **Open clips travel with it** (owner, 3 Dec 2026: a clip the researcher
 *   opened travels with what they publish). With any open, the file and its
 *   clips are made together (the share export) and download as one zip, the
 *   file with `clips/` beside it. With none, it is the one file.
 * - **The name check runs before the download when names are removed** (§12.2):
 *   removing names covers labels; it cannot change what the researcher wrote.
 *   A hit stops the export and says so, with Export Anyway beside Cancel. It
 *   never says "clean": a study with no names to look for is simply exported.
 * - Downloads are plain links (the auth cookie rides along), as the report's.
 */

import { useEffect, useRef, useState } from "react";
import { useTranslation, type UseTranslationOptions } from "react-i18next";
import { Dialog } from "../../components/Dialog";
import { useProjectId } from "../../hooks/useProjectId";
import { apiBase, apiGet, authHeaders } from "../../utils/api";
import { resolveBrowserLang } from "../../i18n/LocaleStore";
import i18n from "../../i18n";
import { flushOpenNotebook } from "./notebookFlush";

import { formatInfo, notebookFormat, type NotebookFormat } from "./notebookFormats";

// The menu takes the list from here, so the two share one chunk and first
// paint's preload map gains no entry for a module of its own.
export { NOTEBOOK_FORMATS } from "./notebookFormats";
export type { NotebookFormat };

/** Re-render when the notebook's strings arrive. */
const STRINGS_OPTS = { bindI18nStore: "added" } as UseTranslationOptions<undefined>;

function locale(): string {
  return resolveBrowserLang(i18n.language) ?? "en";
}

function clickDownload(href: string): void {
  const a = document.createElement("a");
  a.href = href;
  a.download = "";
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
}

export function download(projectId: string, format: NotebookFormat, anonymise: boolean): void {
  const params = new URLSearchParams();
  if (anonymise) params.set("anonymise", "true");
  if (format === "html") params.set("locale", locale());
  clickDownload(`/api/projects/${projectId}/notebook/${formatInfo(format).route}?${params.toString()}`);
}

interface ShareStatus {
  status: string;
  progress?: number;
  total?: number;
  missing?: number[];
  pageMissing?: boolean;
}

async function post(path: string, body?: unknown): Promise<ShareStatus> {
  const resp = await fetch(`${apiBase()}${path}`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!resp.ok) throw new Error(`POST ${path}: ${resp.status}`);
  return (await resp.json()) as ShareStatus;
}

export function NotebookExportDialog({
  format: asked,
  anonymise,
  onClose,
}: {
  /** A format's id (notebookFormats.ts); the Mac's message sends it as a string. */
  format: string | null;
  /** Chosen in the Export menu, first and only there (owner, 3 Dec 2026). */
  anonymise: boolean;
  onClose: () => void;
}) {
  const { t } = useTranslation(["notebook", "common"], STRINGS_OPTS);
  const format = asked === null ? null : notebookFormat(asked);
  /** Closed while a step was pending: nothing after it may download (Cancel cancels). */
  const closed = useRef(false);
  useEffect(() => {
    closed.current = !format;
    return () => {
      closed.current = true;
    };
  }, [format]);
  const projectId = useProjectId();
  const [busy, setBusy] = useState(false);
  const [hits, setHits] = useState(0);
  const [error, setError] = useState<string | null>(null);
  /** The clips being made: how many in all, and how many done. */
  const [making, setMaking] = useState<{ total: number; done: number } | null>(null);
  /** Made, but some clips could not be: the count, and the download waiting. */
  const [missing, setMissing] = useState(0);

  useEffect(() => {
    if (format) {
      setHits(0);
      setError(null);
      setBusy(false);
      setMaking(null);
      setMissing(0);
    }
  }, [format]);

  if (!format) return null;
  const saving = format !== "html";

  const close = () => {
    if (making) void post("/notebook/share/cancel").catch(() => {});
    closed.current = true;
    onClose();
  };

  const downloadZip = () => {
    clickDownload(`/api/projects/${projectId}/notebook/share/download?format=${format}`);
    close();
  };

  /** Make the file and its open clips together, then download them as one zip. */
  const withClips = async (total: number) => {
    setMaking({ total, done: 0 });
    let st: ShareStatus;
    try {
      st = await post("/notebook/share", { anonymise, locale: locale() });
    } catch (e) {
      // Not ours to cancel: another window's export may be the one running
      // (security review, 6 Dec: closing then cancelled theirs).
      setMaking(null);
      throw e;
    }
    while (st.status === "running") {
      await new Promise((r) => setTimeout(r, 800));
      if (closed.current) return;
      st = await apiGet<ShareStatus>("/notebook/share");
      setMaking({ total, done: st.progress ?? 0 });
    }
    if (closed.current) return;
    setMaking(null);
    // Downloaded only when this export finished: a cancel (from another window,
    // say) left an earlier export in the folder (security review, 6 Dec).
    if ((st.status !== "completed" && st.status !== "incomplete") || (st.pageMissing && format === "html")) {
      setError(t(saving ? "dialog.saveFailed" : "dialog.exportFailed"));
      return;
    }
    const gone = st.missing?.length ?? 0;
    if (gone > 0) {
      setMissing(gone); // said first; the researcher downloads what was made
      return;
    }
    downloadZip();
  };

  const go = async (skipCheck: boolean) => {
    setBusy(true);
    setError(null);
    try {
      const saved = await flushOpenNotebook();
      if (closed.current) return;
      if (!saved) {
        setError(t("unsavedChanges"));
        return;
      }
      // One read gives both the name check and the open clips.
      const out = await apiGet<{ names?: { status: string; hits: unknown[] }; manifest?: unknown[] }>(
        `/notebook/render?format=markdown&clips=true${anonymise ? "&anonymise=true" : ""}`,
      );
      if (closed.current) return;
      if (anonymise && !skipCheck) {
        const found = out.names?.status === "found" ? out.names.hits.length : 0;
        if (found > 0) {
          setHits(found);
          return;
        }
      }
      const clips = out.manifest?.length ?? 0;
      if (clips > 0) {
        await withClips(clips);
        return;
      }
      download(projectId, format, anonymise);
      close();
    } catch {
      if (!closed.current) setError(t(saving ? "dialog.saveFailed" : "dialog.exportFailed"));
    } finally {
      if (!closed.current) setBusy(false);
    }
  };

  return (
    <Dialog
      open
      onClose={close}
      className="bn-export-modal"
      testId="bn-notebook-export-overlay"
      modalTestId="bn-notebook-export-modal"
      labelledBy="bn-notebook-export-title"
    >
      <h2 id="bn-notebook-export-title">{t(formatInfo(format).heading)}</h2>
      {format === "html" ? <p className="bn-modal-subtitle">{t("dialog.exportSubtitle")}</p> : null}
      {anonymise ? (
        // Set in the Export menu; said here so the researcher sees what it does.
        <p className="bn-export-hint" data-testid="bn-notebook-export-names">
          {t("export.anonymiseHint", { ns: "common" })}
        </p>
      ) : null}
      {making ? (
        <p className="bn-modal-subtitle" role="status">
          {t("dialog.makingClips", { count: making.total, done: making.done })}
        </p>
      ) : null}
      {missing > 0 ? (
        <p className="bn-export-error" role="alert">
          {t("dialog.clipsMissing", { count: missing })}
        </p>
      ) : null}
      {hits > 0 ? (
        <p className="bn-export-error" role="alert">
          {t("dialog.namesFound", { count: hits })}
        </p>
      ) : null}
      {error ? (
        <p className="bn-export-error" role="alert">
          {error}
        </p>
      ) : null}
      <div className="bn-modal-actions">
        {missing > 0 ? (
          <>
            <button type="button" className="bn-btn bn-btn-secondary" onClick={close}>
              {t("buttons.cancel", { ns: "common" })}
            </button>
            <button
              type="button"
              className="bn-btn bn-btn-primary"
              onClick={downloadZip}
              data-testid="bn-notebook-export-download"
            >
              {t("dialog.download")}
            </button>
          </>
        ) : hits > 0 ? (
          // The override is never the default (§12.5): a second click or Return
          // after the warning appears lands on Cancel, not on the export.
          <>
            <button
              type="button"
              className="bn-btn bn-btn-secondary"
              disabled={busy}
              onClick={() => void go(true)}
              data-testid="bn-notebook-export-anyway"
            >
              {t(saving ? "dialog.saveAnyway" : "dialog.exportAnyway")}
            </button>
            <button type="button" className="bn-btn bn-btn-primary" onClick={close}>
              {t("buttons.cancel", { ns: "common" })}
            </button>
          </>
        ) : (
          <>
            <button type="button" className="bn-btn bn-btn-secondary" onClick={close}>
              {t("buttons.cancel", { ns: "common" })}
            </button>
            <button
              type="button"
              className="bn-btn bn-btn-primary"
              disabled={busy}
              onClick={() => void go(false)}
              data-testid="bn-notebook-export-go"
            >
              {t(saving ? "buttons.save" : "buttons.export", { ns: "common" })}
            </button>
          </>
        )}
      </div>
    </Dialog>
  );
}
