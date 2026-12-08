/**
 * Export Notebook…'s page (docs/design-notebook.md §12.1): a plain read-only
 * walker over the renderer's intermediate form (`notebook_render.to_ir`). No
 * editor, no ProseMirror: the page is the researcher's writing and evidence as
 * they wrote it, in a file that opens from disk. A clip plays from `clips/`
 * beside it.
 *
 * Draws only what the server sent: it adds no words of its own, so it carries
 * no strings to translate.
 */

import { useEffect, useRef, type ReactNode } from "react";
import "./notebookPage.css";

export interface IrInline {
  kind: "text" | "break" | "mention" | "tag";
  text?: string;
  bold?: boolean;
  italic?: boolean;
  highlight?: boolean;
  href?: string;
}

export interface IrBlock {
  kind: "title" | "heading" | "paragraph" | "list" | "rule" | "evidence" | "signal";
  inlines?: IrInline[];
  ordered?: boolean;
  start?: number;
  items?: IrBlock[][];
  title?: string;
  note?: string;
  quote?: string;
  who?: string;
  timecode?: string;
  clip?: string;
  /** Sound only: drawn as an audio player. */
  audio?: boolean;
  /** The clip's captions, when they are not drawn into its pixels: carried in
   *  the page's data, since a page opened from disk may not fetch a file. */
  cues?: { start: number; end: number; text: string }[];
  /** A signal card: its label and place, as the Signals lens heads it, and its finding. */
  label?: string;
  place?: string;
  finding?: string;
  narrative?: string;
}

export interface NotebookIr {
  blocks: IrBlock[];
}

/** Links the editor allows, and only those (the server checks on save too). */
const SAFE_HREF = /^(https?:|mailto:)/i;

function inlines(items: IrInline[] = []): ReactNode[] {
  return items.map((i, n) => {
    if (i.kind === "break") return <br key={n} />;
    if (i.kind === "tag") return <code key={n} className="bn-nbp-tag">{i.text}</code>;
    let node: ReactNode = i.text ?? "";
    if (i.highlight) node = <mark>{node}</mark>;
    if (i.italic) node = <em>{node}</em>;
    if (i.bold) node = <strong>{node}</strong>;
    if (i.href && SAFE_HREF.test(i.href)) {
      node = (
        <a href={i.href} rel="noopener noreferrer">
          {node}
        </a>
      );
    }
    return <span key={n}>{node}</span>;
  });
}

/** ``clips/<name>`` with the name percent-encoded: a ``#`` or a ``%xx`` in a
 *  file name would otherwise cut or change the path the page asks for. */
export function clipUrl(path: string): string {
  const slash = path.lastIndexOf("/");
  return path.slice(0, slash + 1) + encodeURIComponent(path.slice(slash + 1));
}

function Clip({ src, audio, cues }: { src: string; audio?: boolean; cues?: IrBlock["cues"] }) {
  const ref = useRef<HTMLMediaElement>(null);
  useEffect(() => {
    const media = ref.current;
    if (!media || !cues?.length || typeof media.addTextTrack !== "function") return;
    const track = media.addTextTrack("captions", "Captions");
    for (const c of cues) track.addCue(new VTTCue(c.start, c.end, c.text));
    track.mode = "showing";
    return () => {
      track.mode = "disabled";
    };
  }, [cues]);
  // `#t=0.001`: WebKit draws a blank box for a video until it plays; a start a
  // millisecond in gives it a first frame to show.
  const url = clipUrl(src);
  if (audio) {
    // Captions are added from the page's data (above), not a <track> file.
    // eslint-disable-next-line jsx-a11y/media-has-caption
    return <audio ref={ref} className="bn-nbp-audio" controls preload="metadata" src={url} />;
  }
  return (
    // eslint-disable-next-line jsx-a11y/media-has-caption -- captions come from the page's data
    <video
      ref={ref as React.RefObject<HTMLVideoElement>}
      className="bn-nbp-clip"
      controls
      preload="metadata"
      src={`${url}#t=0.001`}
    />
  );
}

function blocks(list: IrBlock[] = []): ReactNode[] {
  return list.map((b, n) => {
    switch (b.kind) {
      case "title":
        return <h1 key={n}>{inlines(b.inlines)}</h1>;
      case "heading":
        return <h2 key={n}>{inlines(b.inlines)}</h2>;
      case "paragraph":
        // An empty line the researcher left stays a line.
        return <p key={n}>{b.inlines?.length ? inlines(b.inlines) : <br />}</p>;
      case "rule":
        return <hr key={n} />;
      case "list": {
        const items = (b.items ?? []).map((item, k) => <li key={k}>{blocks(item)}</li>);
        return b.ordered ? (
          <ol key={n} start={b.start && b.start !== 1 ? b.start : undefined}>
            {items}
          </ol>
        ) : (
          <ul key={n}>{items}</ul>
        );
      }
      case "evidence":
        return (
          <figure key={n} className="bn-nbp-evidence">
            {b.title ? <p className="bn-nbp-evidence-title">{b.title}</p> : null}
            <blockquote>
              <p>{`“${b.quote ?? ""}”`}</p>
            </blockquote>
            <figcaption>{`— ${b.who ?? ""}, ${b.timecode ?? ""}`}</figcaption>
            {b.clip ? <Clip src={b.clip} audio={b.audio} cues={b.cues} /> : null}
            {b.note ? <p className="bn-nbp-note">{b.note}</p> : null}
          </figure>
        );
      case "signal":
        return (
          <figure key={n} className="bn-nbp-evidence bn-nbp-signal">
            {b.title ? <p className="bn-nbp-evidence-title">{b.title}</p> : null}
            {/* A piece the block removed is left out, the head line too, and a
                card with nothing left to carry draws no empty quote
                (docs/design-notebook-editing-generated.md §0). */}
            {b.label || b.place || b.finding || b.narrative ? (
            <blockquote>
              {b.label || b.place ? (
                <p>
                  {b.label ? <strong>{b.label}</strong> : null}
                  {b.label && b.place ? " · " : null}
                  {b.place || null}
                </p>
              ) : null}
              {b.finding ? <p>{b.finding}</p> : null}
              {b.narrative ? <p>{b.narrative}</p> : null}
            </blockquote>
            ) : null}
            {b.note ? <p className="bn-nbp-note">{b.note}</p> : null}
          </figure>
        );
      default:
        return null;
    }
  });
}

export function NotebookPage({ ir }: { ir: NotebookIr }) {
  return <article className="bn-nbp">{blocks(ir.blocks)}</article>;
}
