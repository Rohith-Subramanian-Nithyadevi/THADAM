import { describe, expect, it } from 'vitest'
import { neighbours, pagesNeeded } from '../app/neighbours'

describe('Neighbours in a paged list', () => {
  it('reads another page only at the edge of this one', () => {
    expect(pagesNeeded(2, [1, 2, 3], 3, 3)).toEqual({ before: false, after: false })
    expect(pagesNeeded(1, [1, 2, 3], 3, 3)).toEqual({ before: true, after: false })
    expect(pagesNeeded(3, [1, 2, 3], 3, 3)).toEqual({ before: false, after: true })
    expect(pagesNeeded(1, [1, 2, 3], 0, 3)).toEqual({ before: false, after: false }) // no page before the first
    expect(pagesNeeded(2, [1, 2], 0, 3)).toEqual({ before: false, after: false }) // a short page is the last one
  })

  it('names the neighbours, the page each is on, and the position in the whole list', () => {
    expect(neighbours(4, 3, 3, [1, 2, 3], [4, 5, 6], [])).toEqual({ position: 4, prev: { id: 3, offset: 0 }, next: { id: 5, offset: 3 } })
    expect(neighbours(6, 3, 3, [], [4, 5, 6], [7])).toEqual({ position: 6, prev: { id: 5, offset: 3 }, next: { id: 7, offset: 6 } })
    expect(neighbours(1, 0, 3, [], [1], [])).toEqual({ position: 1, prev: null, next: null })
  })

  it('finds an item that moved up to the page before after a decision, and says nothing about one not in the list', () => {
    expect(neighbours(4, 3, 3, [2, 3, 4], [5, 6], [])).toEqual({ position: 3, prev: { id: 3, offset: 0 }, next: { id: 5, offset: 3 } })
    expect(neighbours(9, 3, 3, [1, 2, 3], [4, 5, 6], [])).toBeNull()
  })
})
