// Where one item sits in a paged list, and the items just before and after it, also when they are on the page before or
// the page after (the case view and the complaint page step through lists of 50 at a time).
export interface Neighbour { id: number; offset: number }

/** Which other pages must be read to know both neighbours of `id`. A case that has just been decided can move the ones
 *  after it up by one, so an item not on this page is looked for on the page before. */
export function pagesNeeded(id: number, ids: number[], offset: number, size: number): { before: boolean; after: boolean } {
  const at = ids.indexOf(id)
  return { before: offset > 0 && at <= 0, after: ids.length === size && at === ids.length - 1 }
}

export function neighbours(id: number, offset: number, size: number, before: number[], here: number[], after: number[]):
  { position: number; prev: Neighbour | null; next: Neighbour | null } | null {
  const ids = [...before, ...here, ...after]
  const first = offset - before.length
  const at = ids.indexOf(id)
  if (at < 0) return null
  const one = (i: number): Neighbour | null =>
    (i < 0 || i >= ids.length ? null : { id: ids[i], offset: Math.floor((first + i) / size) * size })
  return { position: first + at + 1, prev: one(at - 1), next: one(at + 1) }
}
