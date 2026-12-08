/**
 * Capitals at the start of a sentence, as you type (owner, 8 Dec 2026: "Auto
 * capitalise headings / AutoCap sentences"; the MVP agreed the same day).
 *
 * The prior art is Word's "Capitalize first letter of sentences" and Google
 * Docs' "Automatically capitalize words": the first letter of every title,
 * heading, paragraph and list item, and the first letter after `.`, `!` or `?`
 * and a space, becomes a capital. Headings get sentence case this way, never
 * title case, which most of the app's 21 languages do not have.
 *
 * **When.** As the word is finished: on the space or punctuation typed after
 * it, or Enter, never on the first keystroke. So it can leave alone a word with
 * a capital later in it ("iPhone", "eBay"), a web or email address, and the
 * word after an abbreviation ("e.g.", "z.B.", "p. ex."), a single letter or a
 * number with a full stop ("Plan A.", "step 3."), or an ellipsis.
 *
 * **Only typing.** It acts on text input alone: never on a paste, never on
 * text arriving from another window, never inside a link, never on a chip.
 *
 * **The escape.** The capital is its own step in the history, so ⌘Z straight
 * after it puts the small letter back and keeps what was typed after it, by
 * whatever route ⌘Z arrives (the keys, Edit ▸ Undo in the Mac app). Backspace
 * straight after it does the same, as in Word.
 *
 * **On or off.** The Mac app follows the system's own "Capitalize words
 * automatically" (System Settings ▸ Keyboard ▸ Text Input), which it tells the
 * page when the report loads (`window.__BRISTLENOSE_AUTOCAPITALISE__`;
 * `WebView.reportUserScripts`). The Mac's web view does not capitalise on its
 * own (probed 8 Dec 2026), so the two never both act. A browser has no such
 * setting to read: it is on there, and the undo is the escape.
 *
 * **Languages.** A letter with no capital form (Japanese, Chinese, Korean) is
 * left as it is; the capital is the language's own (Turkish i → İ, Dutch
 * ij → IJ); the abbreviations are the language's, from the app's language.
 */

import { Extension } from "@tiptap/core";
import type { Node as PMNode } from "@tiptap/pm/model";
import { Plugin, PluginKey, TextSelection, type EditorState, type Transaction } from "@tiptap/pm/state";
import type { EditorView } from "@tiptap/pm/view";
import { closeHistory } from "@tiptap/pm/history";
import { isEmbedded } from "../../utils/embedded";

/** Whether capitals are on: the Mac's own setting in the app, on in a browser. */
export function autoCapitalOn(): boolean {
  if (!isEmbedded()) return true;
  return (window as unknown as Record<string, unknown>).__BRISTLENOSE_AUTOCAPITALISE__ === true;
}

/** Typed straight after a word, these finish it. A full stop does not: the
 *  word may be an abbreviation or an address, so the space after it decides. */
const FINISHERS = /^[\s,;:!?)\]}…”’»"']$/u;
/** Opening quotes and brackets, and Spanish ¿ and ¡, in front of a word. */
const OPENERS = /^[\p{Ps}\p{Pi}"'¿¡]+/u;
/** Closing quotes and brackets after a sentence's last word. */
const CLOSERS = /[\p{Pe}\p{Pf}"'»”’]+$/u;

/** Abbreviations after which a full stop does not end the sentence, lower
 *  case, by language. Letters with dots between them ("e.g.", "z.B.", "т.е.")
 *  and a single letter or number with a full stop are caught without a list. */
const ABBREVIATIONS: Record<string, readonly string[]> = {
  "": ["etc.", "vs.", "cf.", "approx.", "ca.", "no.", "nr.", "pp.", "fig.", "dr.", "prof."],
  en: ["mr.", "mrs.", "ms.", "st.", "jr.", "sr.", "inc.", "ltd.", "co.", "dept.", "est.", "min.", "max.", "vol.", "ed.", "eds.", "esp."],
  de: ["bzw.", "usw.", "evtl.", "ggf.", "inkl.", "vgl.", "bspw.", "sog.", "zzgl.", "abs."],
  fr: ["ex.", "env.", "mme.", "mlle.", "av.", "apr.", "chap."],
  es: ["ej.", "sr.", "sra.", "srta.", "aprox.", "pág.", "núm.", "ud.", "uds."],
  ca: ["ex.", "sr.", "sra.", "pàg.", "núm."],
  it: ["ecc.", "es.", "sig.", "sig.ra.", "dott.", "pag."],
  pt: ["ex.", "sr.", "sra.", "pág.", "aprox.", "núm."],
  nl: ["bijv.", "enz.", "evt.", "resp.", "mevr.", "dhr."],
  sv: ["bl.a.", "dvs.", "osv.", "m.fl.", "s.k.", "t.ex."],
  da: ["f.eks.", "bl.a.", "osv.", "dvs.", "mv.", "evt."],
  nb: ["f.eks.", "bl.a.", "osv.", "dvs.", "mv.", "evt."],
  fi: ["esim.", "ns.", "mm.", "jne.", "ks.", "eli."],
  pl: ["np.", "tzn.", "itd.", "itp.", "ok.", "m.in.", "tj.", "ul.", "godz.", "wg."],
  cs: ["např.", "tzv.", "atd.", "apod.", "tj.", "cca.", "resp."],
  ru: ["напр.", "см.", "стр.", "др.", "тыс.", "руб."],
  uk: ["напр.", "див.", "тис.", "стор.", "грн."],
  tr: ["örn.", "vb.", "bkz.", "yy.", "vd."],
};

function abbreviations(locale: string): Set<string> {
  const lang = locale.split("-")[0].toLowerCase();
  return new Set([...ABBREVIATIONS[""], ...(ABBREVIATIONS[lang] ?? [])]);
}

/** Whether a full stop after this word (with its stop) ends the sentence. */
function endsSentence(word: string, locale: string): boolean {
  const w = word.replace(OPENERS, "").toLocaleLowerCase(locale);
  if (/^(\p{L}\.)+$/u.test(w)) return false; // "A.", "e.g.", "z.B.", "т.е."
  if (/^[\p{N}.,]+$/u.test(w)) return false; // "3.", "1.2."
  return !abbreviations(locale).has(w);
}

/** Whether a word starting after `before` (the textblock's text up to it)
 *  starts a sentence. */
export function startsSentence(before: string, locale: string): boolean {
  if (before === "" || before.endsWith("\n")) return true;
  if (!/\s$/u.test(before)) return false; // glued to a chip or a word
  const prev = before.trimEnd();
  if (prev === "" || prev.endsWith("\n")) return true;
  const ended = prev.replace(CLOSERS, "");
  if (/(…|\.\.)$/u.test(ended)) return false; // an ellipsis trails off, it ends nothing
  if (/[!?‽]$/u.test(ended)) return true;
  if (!ended.endsWith(".")) return false;
  const last = ended.split(/\s/u).pop() ?? "";
  return endsSentence(last, locale);
}

/** The capital for a finished `word` at a sentence's start, as [offset in the
 *  word, small, capital], or null to leave it as typed. */
export function capitalFor(word: string, locale: string): [number, string, string] | null {
  const lead = word.match(OPENERS)?.[0].length ?? 0;
  const body = word.slice(lead).replace(/[\p{P}]+$/u, "");
  if (!body) return null;
  // An address, not a word.
  if (/@|:\/\/|^www\./iu.test(body) || /[\p{L}\p{N}]\.\p{L}{2,}/u.test(body)) return null;
  const [first, ...rest] = [...body];
  const upper = first.toLocaleUpperCase(locale);
  // No capital form (kana, hanzi, a digit), already one, or not one letter (ß → SS).
  if (upper === first || first !== first.toLocaleLowerCase(locale) || upper.length !== first.length) return null;
  // A capital later in it is the writer's: "iPhone", "eBay".
  if (rest.some((c) => c !== c.toLocaleLowerCase(locale))) return null;
  // Dutch capitalises the pair: "IJsland".
  if (locale.toLowerCase().startsWith("nl") && body.startsWith("ij")) return [lead, "ij", "IJ"];
  return [lead, first, upper];
}

/** The last capital made, while nothing has happened since: Backspace then
 *  puts the small letter back. */
interface Made {
  pos: number;
  small: string;
  capital: string;
  cursor: number;
}

export const autoCapitalKey = new PluginKey<Made | null>("bnAutoCapital");

/** One character per inline leaf, as it is one position: a line break reads as
 *  a new line, a chip as an object. */
const leaf = (node: PMNode) => (node.type.name === "hardBreak" ? "\n" : "￼");

/** The capital the word ending at `at` should get, as a transaction, or null. */
export function capitalAt(state: EditorState, at: number, locale: string): Transaction | null {
  const $at = state.doc.resolve(at);
  const block = $at.parent;
  if (!block.isTextblock || block.type.spec.code) return null;
  const start = $at.start();
  const text = state.doc.textBetween(start, at, undefined, leaf);
  const word = text.match(/\S+$/u)?.[0];
  if (!word) return null;
  const before = text.slice(0, text.length - word.length);
  if (!startsSentence(before, locale)) return null;
  const found = capitalFor(word, locale);
  if (!found) return null;
  const [offset, small, capital] = found;
  const pos = start + before.length + offset;
  const node = state.doc.nodeAt(pos);
  if (!node?.isText || node.marks.some((m) => m.type.name === "link" || m.type.spec.code)) return null;
  const tr = closeHistory(state.tr.replaceWith(pos, pos + small.length, state.schema.text(capital, node.marks)));
  return tr.setMeta(autoCapitalKey, { pos, small, capital, cursor: tr.mapping.map(state.selection.head) } satisfies Made);
}

export interface AutoCapitalOptions {
  /** Whether it acts now (the Mac's setting, or on in a browser). */
  enabled: () => boolean;
  /** The language whose capitals and abbreviations apply. */
  locale: () => string;
}

/** A language tag the case functions accept: they throw on a malformed one. */
function caseLocale(tag: string): string {
  try {
    "i".toLocaleUpperCase(tag);
    return tag;
  } catch {
    return "en";
  }
}

export const AutoCapitalExt = Extension.create<AutoCapitalOptions>({
  name: "autoCapital",
  // Ahead of the keymaps: its Backspace before the core's, its Enter before
  // the split. It takes nothing it does not act on.
  priority: 1100,
  addOptions: () => ({ enabled: autoCapitalOn, locale: () => "en" }),
  addProseMirrorPlugins() {
    const opts = this.options;
    const locale = () => caseLocale(opts.locale());
    const ready = (view: EditorView) =>
      view.editable && !view.composing && opts.enabled() && view.state.selection instanceof TextSelection;
    return [
      new Plugin<Made | null>({
        key: autoCapitalKey,
        state: {
          init: () => null,
          apply: (tr, was) => {
            const made = tr.getMeta(autoCapitalKey) as Made | undefined;
            if (made !== undefined) return made;
            return tr.docChanged || tr.selectionSet ? null : was;
          },
        },
        props: {
          handleTextInput: (view, from, to, text, deflt) => {
            if (from !== to || !FINISHERS.test(text) || !ready(view)) return false;
            const capital = capitalAt(view.state, from, locale());
            if (!capital) return false;
            // What was typed first, as typing; then the capital, its own step.
            view.dispatch(deflt ? deflt() : view.state.tr.insertText(text, from, to));
            const after = capitalAt(view.state, from, locale());
            if (after) view.dispatch(after);
            return true;
          },
          handleKeyDown: (view, event) => {
            if (event.shiftKey || event.metaKey || event.ctrlKey || event.altKey || event.isComposing) return false;
            if (event.key === "Backspace") {
              const made = autoCapitalKey.getState(view.state);
              const { selection, doc } = view.state;
              if (!made || !selection.empty || selection.head !== made.cursor) return false;
              if (doc.textBetween(made.pos, made.pos + made.capital.length) !== made.capital) return false;
              const marks = doc.nodeAt(made.pos)?.marks ?? [];
              view.dispatch(view.state.tr.replaceWith(made.pos, made.pos + made.capital.length, view.state.schema.text(made.small, marks)));
              return true;
            }
            if (event.key === "Enter" && ready(view) && view.state.selection.empty) {
              // The word before the new line is finished too ("Findings⏎").
              const capital = capitalAt(view.state, view.state.selection.head, locale());
              if (capital) view.dispatch(capital.setMeta(autoCapitalKey, null));
            }
            return false;
          },
        },
      }),
    ];
  },
});
