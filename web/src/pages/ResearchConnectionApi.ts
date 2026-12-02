import type { QueryClient } from '@tanstack/react-query'

import { ApiError, apiFetch, type ApiFetchOptions } from '../api/client'
import type { ResearchConnection } from '../types/researchConnectors'

const pending = new WeakMap<QueryClient, Map<string, Promise<ResearchConnection>>>()

/** Coalesce double submission only; remote/configuration actions are never retried. */
export function researchConnectionWrite(
  client: QueryClient,
  path: string,
  options: ApiFetchOptions,
) {
  let requests = pending.get(client)
  if (!requests) {
    requests = new Map()
    pending.set(client, requests)
  }
  const identity = JSON.stringify([path, options.method, options.body])
  const existing = requests.get(identity)
  if (existing) return existing
  const registry = requests
  const request = apiFetch<unknown>(path, options)
    .then((value): ResearchConnection => {
      if (
        !value ||
        typeof value !== 'object' ||
        typeof (value as ResearchConnection).id !== 'string' ||
        !Number.isSafeInteger((value as ResearchConnection).revision) ||
        !Array.isArray((value as ResearchConnection).tools)
      ) {
        throw new ApiError(
          'The API returned an incomplete connection confirmation. Refresh saved connections before retrying.',
          202,
          path,
          null,
          { code: 'invalid_response', retryable: true },
        )
      }
      return value as ResearchConnection
    })
    .finally(() => {
      if (registry.get(identity) === request) registry.delete(identity)
    })
  registry.set(identity, request)
  return request
}
