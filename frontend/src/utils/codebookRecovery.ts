/** Exact addresses in this fixed report document; recovery never replays them. */
export function tagNameDraftField(id: number): string {
  return `codebook:tag:${id}:name`;
}

export function groupDraftField(id: number, field: "name" | "subtitle"): string {
  return `codebook:group:${id}:${field}`;
}
