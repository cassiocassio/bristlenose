/**
 * What a tag name is matched by: lower-cased and composed (NFC).
 *
 * macOS file names and text pasted from other apps often spell an accent as a letter plus a
 * combining mark ("e" + U+0301) where a keyboard types one character (U+00E9). They look the same
 * and compare unequal, so a pasted "Café" made a second tag beside the typed one (22 Dec 2026).
 * The server's `tag_name_key` (`bristlenose/utils/text.py`) is the same rule.
 */
export function tagNameKey(name: string): string {
  return name.toLowerCase().normalize("NFC");
}
