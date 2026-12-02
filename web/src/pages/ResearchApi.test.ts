import { QueryClient } from '@tanstack/react-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({ apiFetch: vi.fn() }))
vi.mock('../api/client', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../api/client')>()),
  apiFetch: mocks.apiFetch,
}))

import { ApiError } from '../api/client'
import { requireResearchRun, requireResearchSession, researchWrite } from './ResearchApi'
beforeEach(() => {
  mocks.apiFetch.mockReset()
})

describe('research write confirmation and idempotency', () => {
  it('coalesces an in-flight explicit intent and retains its key after an uncertain response', async () => {
    const client = new QueryClient()
    let reject!: (error: unknown) => void
    mocks.apiFetch.mockImplementationOnce(
      () =>
        new Promise((_resolve, rejectRequest) => {
          reject = rejectRequest
        }),
    )
    const first = researchWrite(
      client,
      '/research/sessions',
      { title: 'Review' },
      requireResearchSession,
    )
    const simultaneous = researchWrite(
      client,
      '/research/sessions',
      { title: 'Review' },
      requireResearchSession,
    )
    expect(simultaneous).toBe(first)
    reject(new ApiError('Worker unavailable', 503, '/research/sessions'))
    await expect(first).rejects.toThrow('Worker unavailable')
    const initialKey = mocks.apiFetch.mock.calls.at(-1)?.[1].headers['Idempotency-Key']
    mocks.apiFetch.mockResolvedValueOnce({ id: 'session', revision: 1, runs: [] })
    await researchWrite(client, '/research/sessions', { title: 'Review' }, requireResearchSession)
    expect(mocks.apiFetch.mock.calls.at(-1)?.[1].headers['Idempotency-Key']).toBe(initialKey)
    client.clear()
  })

  it('treats a malformed accepted response as uncertain and rejects the wrong session', async () => {
    const client = new QueryClient()
    mocks.apiFetch.mockResolvedValueOnce(undefined)
    await expect(
      researchWrite(client, '/research/sessions', {}, requireResearchSession),
    ).rejects.toMatchObject({ code: 'invalid_response' })
    expect(() =>
      requireResearchRun(
        { id: 'run', revision: 1, session_id: 'wrong-session', status: 'queued' },
        'expected-session',
      ),
    ).toThrow('incomplete research confirmation')
    client.clear()
  })

  it('isolates pending intents between authenticated query clients', async () => {
    const first = new QueryClient()
    const second = new QueryClient()
    mocks.apiFetch.mockRejectedValue(new ApiError('Temporary failure', 503, '/research/sessions'))
    await expect(
      researchWrite(first, '/research/sessions', {}, requireResearchSession),
    ).rejects.toThrow()
    const firstKey = mocks.apiFetch.mock.calls.at(-1)?.[1].headers['Idempotency-Key']
    await expect(
      researchWrite(second, '/research/sessions', {}, requireResearchSession),
    ).rejects.toThrow()
    expect(mocks.apiFetch.mock.calls.at(-1)?.[1].headers['Idempotency-Key']).not.toBe(firstKey)
    first.clear()
    second.clear()
  })

  it('replays the original revision after an uncertain request and a canonical refresh', async () => {
    const client = new QueryClient()
    mocks.apiFetch.mockRejectedValueOnce(
      new ApiError('Response lost', 503, '/research/sessions/session/runs'),
    )
    const original = { question: 'Same explicit question', expected_revision: 2 }
    await expect(
      researchWrite(client, '/research/sessions/session/runs', original, (value) => value),
    ).rejects.toThrow()
    const key = mocks.apiFetch.mock.calls.at(-1)?.[1].headers['Idempotency-Key']
    mocks.apiFetch.mockResolvedValueOnce({ accepted: true })
    await researchWrite(
      client,
      '/research/sessions/session/runs',
      { ...original, expected_revision: 3 },
      (value) => value,
    )
    const retry = mocks.apiFetch.mock.calls.at(-1)!
    expect(retry[1].headers['Idempotency-Key']).toBe(key)
    expect(JSON.parse(retry[1].body)).toEqual(original)
    client.clear()
  })
})
