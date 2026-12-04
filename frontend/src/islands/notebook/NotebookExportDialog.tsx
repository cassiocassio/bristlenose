/**
 * Export Notebook… and Save Notebook As (docs/design-notebook.md §12.2, §12.3):
 * the Export Report dialog's shape and words where they are the same thing
 * (Remove participant names from labels, Cancel, Export).
 *
 * - **What is on screen is saved first**, then the saved notebook is exported.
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
import { apiGet } from "../../utils/api";
import { resolveBrowserLang } from "../../i18n/LocaleStore";
import i18n from "../../i18n";
import { flushOpenNotebook } from "./notebookFlush";

export type NotebookFormat = "html" | "md" | "docx";

/** Re-render when the notebook's strings arrive. */
const STRINGS_OPTS = { bindI18nStore: "added" } as UseTranslationOptions<undefined>;

const PATH: Record<NotebookFormat, string> = {
  html: "export.html",
  md: "export.md",
  docx: "export.docx",
};

const HEADING: Record<NotebookFormat, string> = {
  html: "dialog.exportHeading",
  md: "dialog.markdownHeading",
  docx: "dialog.wordHeading",
};

export function download(projectId: string, format: NotebookFormat, anonymise: boolean): void {
  const params = new URLSearchParams();
  if (anonymise) params.set("anonymise", "true");
  if (format === "html") params.set("locale", resolveBrowserLang(i18n.language) ?? "en");
  const a = document.createElement("a");
  a.href = `/api/projects/${projectId}/notebook/${PATH[format]}?${params.toString()}`;
  a.download = "";
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
}

export function NotebookExportDialog({
  format,
  onClose,
}: {
  format: NotebookFormat | null;
  onClose: () => void;
}) {
  const { t } = useTranslation(["notebook", "common"], STRINGS_OPTS);
  /** Closed while a step was pending: nothing after it may download (Cancel cancels). */
  const closed = useRef(false);
  useEffect(() => {
    closed.current = !format;
    return () => {
      closed.current = true;
    };
  }, [format]);
  const projectId = useProjectId();
  const [anonymise, setAnonymise] = useState(false);
  const [busy, setBusy] = useState(false);
  const [hits, setHits] = useState(0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (format) {
      setAnonymise(false);
      setHits(0);
      setError(null);
      setBusy(false);
    }
  }, [format]);

  if (!format) return null;
  const saving = format !== "html";

  const close = () => {
    closed.current = true;
    onClose();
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
      if (anonymise && !skipCheck) {
        const out = await apiGet<{ names?: { status: string; hits: unknown[] } }>(
          "/notebook/render?format=markdown&anonymise=true",
        );
        if (closed.current) return;
        const found = out.names?.status === "found" ? out.names.hits.length : 0;
        if (found > 0) {
          setHits(found);
          return;
        }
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
      <h2 id="bn-notebook-export-title">{t(HEADING[format])}</h2>
      {format === "html" ? <p className="bn-modal-subtitle">{t("dialog.exportSubtitle")}</p> : null}
      <div className="bn-board-form">
        <label className="bn-export-checkbox">
          <input
            type="checkbox"
            checked={anonymise}
            onChange={(e) => {
              setAnonymise(e.target.checked);
              setHits(0);
            }}
          />
          <span>
            {t("export.anonymise", { ns: "common" })}
            <small className="bn-export-hint">{t("export.anonymiseHint", { ns: "common" })}</small>
          </span>
        </label>
      </div>
      {/* These files have no folder beside them for clips (§12.2: say so). */}
      <p className="bn-modal-subtitle">{t("dialog.clipsLeftOut")}</p>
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
        {hits > 0 ? (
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
