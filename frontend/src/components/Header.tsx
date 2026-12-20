/**
 * Header — report header with logo, project name, and metadata.
 *
 * Replicates bristlenose/theme/templates/report_header.html.
 * Fetches project info from `/api/projects/{id}/info` for its counts; the
 * name comes from ProjectNameStore, so a rename shows here at once.
 * Reuses existing CSS classes from atoms/logo.css.
 *
 * The mark is the website's fish, inlined into the bundle as data URLs so the
 * live report, the HTML export and the Mac app all draw it with no route. No
 * logotype beside it (owner, 20 Dec 2026): the study's name is the title, and
 * "Made with Bristlenose" stays in the footer. The name is a <bdi>, so a name
 * in any script is laid out on its own. Mockup: docs/mockups/report-header-fish.html.
 */

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet } from "../utils/api";
import { isExportMode } from "../utils/exportData";
// Plain imports, not ?inline: the live report fetches each fish as a file (two
// inlined fish cost the first paint 15.7 kB gzipped, over the bundle budget),
// and the single-file export build inlines every asset (assetsInlineLimit).
import fishLight from "../assets/brand-fish-light.svg";
import fishDark from "../assets/brand-fish-dark.svg";
import { useProjectId } from "../hooks/useProjectId";
import { useNavBarMode } from "../contexts/TocShowing";
import { useProjectName } from "../contexts/ProjectNameStore";
import { NavTools, type NavToolsProps } from "./NavTools";

interface ProjectInfo {
  project_name: string;
  session_count: number;
  participant_count: number;
  /**
   * Did the pipeline run that produced this report redact PII before
   * analysing? Stated in the header when true, silent when false — a
   * "not redacted" line on every report is noise, and faintly alarming to a
   * client who never asked the question.
   *
   * Distinct from the export "Anonymise" checkbox, which the researcher
   * chooses at export time and which strips participant display names.
   * Redaction is deliberately absent from the export surfaces so the two are
   * never read as one setting (13 Sep 2026 decision).
   *
   * Optional so an export embed or a server predating the field decodes
   * cleanly and the header simply says nothing.
   */
  pii_redacted?: boolean;
}

/** The tab bar's icon tabs land here when the fit moves them up (NavTools). */
export function Header(tools: NavToolsProps = {}) {
  const { t } = useTranslation();
  const iconsUp = useNavBarMode() === "iconsUp";
  const projectId = useProjectId();
  const [info, setInfo] = useState<ProjectInfo | null>(null);
  // The name from the one store a rename reaches (ProjectNameStore); `info` is for the counts.
  const projectName = useProjectName();

  useEffect(() => {
    apiGet<ProjectInfo>(`/info`)
      .then(setInfo)
      .catch(() => {});
  }, [projectId]);

  return (
    <>
      <div className="report-header">
        <div className="header-left">
          <a href={isExportMode() ? "#/report/" : "/report/"} className="report-logo-link">
            <img
              className="report-fish report-fish-light"
              src={fishLight}
              alt={t("header.logoAlt")}
            />
            <img className="report-fish report-fish-dark" src={fishDark} alt="" />
          </a>
          <span className="header-title">
            <bdi className="header-project">{projectName ?? ""}</bdi>
          </span>
        </div>
        <div className="header-right">
          <span className="header-doc-title">{t("header.researchReport")}</span>
          {info && (
            <span className="header-meta">
              {t("header.session", { count: info.session_count })},{" "}
              {t("header.participant", { count: info.participant_count })}
              {info.pii_redacted && (
                <>
                  {", "}
                  {t("header.piiRedacted")}{" "}
                  <a
                    href="https://bristlenose.app/docs/redact-pii.html"
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    {t("header.piiRedactedAction")}
                  </a>
                </>
              )}
            </span>
          )}
          {iconsUp && <NavTools {...tools} />}
        </div>
      </div>
      <hr />
    </>
  );
}
