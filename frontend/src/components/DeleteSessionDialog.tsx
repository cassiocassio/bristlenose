/**
 * Delete Session's confirmation in the browser (docs/design-delete-session.md,
 * docs/mockups/missing-recordings-keep-sessions.html §3). The Mac app draws its own
 * native sheet; the row's trash there asks the shell for it instead.
 *
 * The house shape of a measured destructive confirmation (`ReAnalyseConfirmSheet.swift`,
 * `CodebookV2UninstallSheet.tsx`): the counted losses, then the files that go. One rule
 * differs on purpose (owner, 17 Dec 2026): **no default button**. Focus starts on Cancel,
 * Delete is not `.bn-btn-primary` (the shared Dialog gives Return to that class), and
 * neither is red. A researcher must read the list, then choose Delete.
 *
 * The digest the preview carried goes back with the delete, so a folder that changed while
 * this was open refuses rather than deleting files it didn't list.
 */
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Dialog } from "./Dialog";
import { toast } from "../utils/toast";
import { bumpRefreshKey } from "../contexts/LastRunStore";
import {
  DeletionFailed,
  LOSS_KEYS,
  deleteSession,
  deletionFailureWords,
  getDeletionPreview,
  type DeletionPreview,
} from "../utils/sessionDeletion";

interface Props {
  sessionId: string;
  sessionNumber: number;
  onClose: () => void;
}

export function DeleteSessionDialog({ sessionId, sessionNumber, onClose }: Props) {
  const { t } = useTranslation();
  const [preview, setPreview] = useState<DeletionPreview | null>(null);
  const [working, setWorking] = useState(false);
  const cancelRef = useRef<HTMLButtonElement>(null);

  const failed = (code: string | null = null) => {
    const { title, message } = deletionFailureWords(t, sessionNumber, code);
    toast(message, undefined, "error", title ? { title } : undefined);
  };

  useEffect(() => {
    let live = true;
    getDeletionPreview(sessionId).then(
      (p) => {
        if (!live) return;
        if (p.refusal) {
          // A run or an AutoCode pass began after the row drew its trash, or another window
          // deleted the session first.
          failed(p.refusal);
          onClose();
          return;
        }
        setPreview(p);
      },
      () => {
        if (!live) return;
        failed();
        onClose();
      },
    );
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- read once, on open
  }, [sessionId]);

  useEffect(() => {
    if (preview) cancelRef.current?.focus();
  }, [preview]);

  if (!preview) return null;

  const onDelete = () => {
    setWorking(true);
    deleteSession(sessionId, preview.digest).then(
      (outcome) => {
        onClose();
        bumpRefreshKey();
        if (outcome.binned.length > 0) {
          toast(t("sessions.deleteSessionBinNotice", { count: outcome.binned.length }), undefined, "info");
        }
      },
      (err: unknown) => {
        onClose();
        failed(err instanceof DeletionFailed ? err.code : null);
      },
    );
  };

  const losses = preview.loss
    ? LOSS_KEYS.filter(([field]) => preview.loss![field] > 0).map(([field, key]) =>
        t(`sessions.deleteSessionLoss.${key}`, { count: preview.loss![field] }),
      )
    : [];

  return (
    <Dialog
      open
      // The delete can't be called back once posted: Escape waits for it, like Cancel.
      onClose={working ? () => {} : onClose}
      role="alertdialog"
      className="bn-delete-session-sheet"
      testId="bn-delete-session-dialog"
      labelledBy="bn-delete-session-title"
    >
      <h2 className="bn-delete-session-title" id="bn-delete-session-title">
        {t("sessions.deleteSessionTitle", {
          number: preview.session_number,
          project: preview.project_name,
        })}
      </h2>
      <p className="bn-delete-session-lead">
        {t(preview.files.length > 0 ? "sessions.deleteSessionBody" : "sessions.deleteSessionBodyNoFiles", {
          count: preview.quotes,
        })}
      </p>
      {preview.loss === null ? (
        <p className="bn-delete-session-lead">{t("sessions.deleteSessionLossUnknown")}</p>
      ) : (
        losses.length > 0 && (
          <>
            <p className="bn-delete-session-header">{t("sessions.deleteSessionLossHeader")}</p>
            <ul className="bn-delete-session-list" data-testid="bn-delete-session-losses">
              {losses.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </>
        )
      )}
      {preview.files.length > 0 && (
        <>
          <p className="bn-delete-session-header">{t("sessions.deleteSessionFilesHeader")}</p>
          <ul className="bn-delete-session-list bn-delete-session-files" data-testid="bn-delete-session-files">
            {preview.files.map((f) => (
              <li key={f.path}>
                {f.path}
                {f.added_later && (
                  <span className="bn-delete-session-note"> · {t("sessions.deleteSessionAddedLater")}</span>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
      <div className="bn-modal-actions">
        <button
          ref={cancelRef}
          className="bn-btn bn-btn-cancel"
          onClick={onClose}
          disabled={working}
          data-testid="bn-delete-session-cancel"
        >
          {t("buttons.cancel")}
        </button>
        <button
          className="bn-btn"
          onClick={onDelete}
          disabled={working}
          data-testid="bn-delete-session-confirm"
        >
          {t("buttons.delete")}
        </button>
      </div>
    </Dialog>
  );
}
