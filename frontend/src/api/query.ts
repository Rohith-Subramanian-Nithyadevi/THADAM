// Server data for the new screens (DECISIONS C55 f): TanStack Query keeps answers, shares them between parts of a
// screen (no double loads), polls only where something is waiting, and refreshes after a change.
// The strict answer checks stay in the API modules (api.ts, cases.ts …): an answer that fails them is never data.
import { QueryCache, QueryClient, MutationCache } from '@tanstack/react-query'
import type { Call } from '../api'

export type ApiErrorKind = 'signed_out' | 'unreachable' | 'refused' | 'not_found'

/** One error type for every failed call. `code` is the server's refusal code (shown through the refused.* sentences). */
export class ApiError extends Error {
  constructor(readonly kind: ApiErrorKind, readonly status = 0, readonly code?: string) {
    super(code ?? kind)
    this.name = 'ApiError'
  }
}

/** Turns a checked call into a value or an ApiError, for use inside a query or mutation function. */
export async function unwrap<T>(call: Promise<Call<T>>): Promise<T> {
  const r = await call
  if (r.kind === 'ok') return r.value
  if (r.kind === 'signed_out') throw new ApiError('signed_out', 401)
  if (r.kind === 'unreachable') throw new ApiError('unreachable')
  if (r.status === 404) throw new ApiError('not_found', 404, r.detail)
  return Promise.reject(new ApiError('refused', r.status, r.detail ?? `http_${r.status}`))
}

/** A fresh client per signed-in app (tests get their own). A signed-out answer anywhere ends the session once. */
export function makeQueryClient(onSignedOut: () => void): QueryClient {
  const signedOut = (e: unknown) => {
    if (e instanceof ApiError && e.kind === 'signed_out') onSignedOut()
  }
  return new QueryClient({
    queryCache: new QueryCache({ onError: signedOut }),
    mutationCache: new MutationCache({ onError: signedOut }),
    defaultOptions: {
      queries: {
        // A failure is shown with a "Try again" button; nothing retries behind the officer's back.
        retry: false,
        // Screens do not change under the officer's eyes when they come back to the window (C33: no hidden polling).
        refetchOnWindowFocus: false,
        refetchOnReconnect: false,
        staleTime: 15_000,
      },
      mutations: { retry: false },
    },
  })
}
