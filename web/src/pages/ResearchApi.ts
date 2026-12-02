import type { QueryClient } from '@tanstack/react-query'

import { ApiError, apiFetch } from '../api/client'
import { isAmbiguousMutationError } from '../api/mutationResilience'
import { createSecureRequestId } from '../utils/secureRandomId'
import type { ResearchRun, ResearchSessionDetail } from '../types/research'

type Intent = { key: string; body: string; pending?: Promise<unknown> }
const intents = new WeakMap<QueryClient, Map<string, Intent>>()

/** Keep an uncertain submission's opaque key for an explicit retry in this session. */
export function researchWrite<T>(
  client: QueryClient,
  path: string,
  payload: unknown,
  parse: (value: unknown) => T,
): Promise<T> {
  let requests = intents.get(client)
  if (!requests) {
    requests = new Map()
    intents.set(client, requests)
  }
  const body = JSON.stringify(payload)
  // A refresh can advance the canonical revision after the server accepted a
  // request whose response was lost. Replay that exact original request/key.
  const semanticPayload =
    payload && typeof payload === 'object' && 'expected_revision' in payload
      ? { ...payload, expected_revision: undefined }
      : payload
  const identity = JSON.stringify([path, semanticPayload])
  let intent = requests.get(identity)
  if (intent?.pending) return intent.pending as Promise<T>
  if (!intent) {
    intent = { key: createSecureRequestId(), body }
    requests.set(identity, intent)
  }
  const current = intent
  const registry = requests
  const pending = apiFetch<unknown>(path, {
    method: 'POST',
    body: current.body,
    headers: { 'Idempotency-Key': current.key },
    timeoutMs: 120000,
  })
    .then(parse)
    .then((result) => {
      registry.delete(identity)
      return result
    })
    .catch((error: unknown) => {
      if (!isAmbiguousMutationError(error)) registry.delete(identity)
      throw error
    })
    .finally(() => {
      if (registry.get(identity) === current) current.pending = undefined
    })
  current.pending = pending
  return pending
}

function invalidConfirmation(value: unknown) {
  return new ApiError(
    'The API returned an incomplete research confirmation. Refresh saved research before retrying.',
    202,
    '/research',
    value,
    { code: 'invalid_response', retryable: true },
  )
}

export function requireResearchSession(value: unknown): ResearchSessionDetail {
  if (!value || typeof value !== 'object') throw invalidConfirmation(value)
  const saved = value as Partial<ResearchSessionDetail>
  if (
    typeof saved.id !== 'string' ||
    !saved.id ||
    !Number.isSafeInteger(saved.revision) ||
    !Array.isArray(saved.runs)
  )
    throw invalidConfirmation(value)
  return saved as ResearchSessionDetail
}

export function requireResearchRun(value: unknown, sessionId: string): ResearchRun {
  if (!value || typeof value !== 'object') throw invalidConfirmation(value)
  const saved = value as Partial<ResearchRun>
  if (
    typeof saved.id !== 'string' ||
    !saved.id ||
    saved.session_id !== sessionId ||
    !Number.isSafeInteger(saved.revision) ||
    !['queued', 'running', 'ready', 'error', 'blocked', 'canceled'].includes(saved.status ?? '')
  )
    throw invalidConfirmation(value)
  return saved as ResearchRun
}
