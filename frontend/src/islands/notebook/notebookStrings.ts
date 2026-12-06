/**
 * The notebook's strings, loaded with the lens (docs/design-notebook.md §14).
 *
 * Its own namespace, `notebook`, and its own locale glob, both inside the lens's
 * lazy chunk: the shared loader's glob is first-paint cost (localeLoader.ts), and
 * the first-paint budget had 22 bytes of headroom when the lens was added
 * (3 Dec 2026). English is imported here, so it arrives with the chunk.
 */

import i18n from "../../i18n";
import type { UseTranslationOptions } from "react-i18next";
import enNotebook from "@locales/en/notebook.json";

const LOADERS = import.meta.glob<{ default: Record<string, unknown> }>(
  "../../../../bristlenose/locales/*/notebook.json",
);

const loaded = new Set<string>();

async function load(lang: string): Promise<void> {
  if (loaded.has(lang)) return;
  loaded.add(lang);
  if (lang === "en") {
    i18n.addResourceBundle("en", "notebook", enNotebook, true, true);
    return;
  }
  const loader = LOADERS[`../../../../bristlenose/locales/${lang}/notebook.json`];
  if (!loader) return; // falls back to English through i18next's chain
  try {
    i18n.addResourceBundle(lang, "notebook", (await loader()).default, true, true);
  } catch {
    loaded.delete(lang);
  }
}

/** For every `useTranslation("notebook")`: redraw when the namespace's strings
 *  arrive, since they load after the first paint (i18n review, 6 Dec: the
 *  Quotes lens's Add to Notebook button kept its English label). */
export const NOTEBOOK_STRINGS = { bindI18nStore: "added" } as UseTranslationOptions<undefined>;

/** Register English and the current language's notebook strings. */
export async function ensureNotebookStrings(): Promise<void> {
  await load("en");
  const langs = i18n.languages ?? [i18n.language];
  for (const lang of langs) if (lang && lang !== "en") await load(lang);
}

i18n.on("languageChanged", () => {
  void ensureNotebookStrings();
});
