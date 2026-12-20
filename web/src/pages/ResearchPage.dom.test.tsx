// @vitest-environment jsdom

import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
const mocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  user: {
    id: 'analyst',
    role: 'analyst',
    access: {
      permissions: [
        'read:research',
        'write:research',
        'read:items',
        'read:reports',
        'write:reports',
      ],
    },
  },
}))
vi.mock('../api/client', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../api/client')>()),
  apiFetch: mocks.apiFetch,
}))
vi.mock('../hooks/useCurrentUser', () => ({
  useCurrentUser: () => ({ data: mocks.user, isError: false }),
}))

import { ApiError } from '../api/client'
import type { ReportPreview } from '../types/reports'
import type { ResearchCapabilities, ResearchRun, ResearchSessionDetail } from '../types/research'
import { ResearchPage } from './ResearchPage'

const sessionId = '10000000-0000-4000-8000-000000000001'
const runId = '20000000-0000-4000-8000-000000000001'
const toolId = '30000000-0000-4000-8000-000000000001'
const articleId = '40000000-0000-4000-8000-000000000001'
const reportId = '50000000-0000-4000-8000-000000000001'
const limits = { max_steps: 12, max_sources: 30, max_tokens: 32000, max_elapsed_seconds: 600 }
const capabilities: ResearchCapabilities = {
  enabled: true,
  ai_configured: true,
  can_write: true,
  limits,
  feeds: [{ id: articleId, name: 'Vendor research feed' }],
  feeds_truncated: false,
  tools: [
    {
      id: 'articles.search',
      name: 'Search articles',
      description: 'Read collected articles',
      external: false,
    },
    {
      id: toolId,
      name: 'Approved evidence lookup',
      description: 'Queries the approved external destination',
      external: true,
      result_handling_label_name: 'Unrestricted',
    },
  ],
}
const baseRun: ResearchRun = {
  id: runId,
  session_id: sessionId,
  revision: 1,
  status: 'ready',
  question: 'Investigate the campaign',
  scope: { q: 'campaign', feed_ids: [articleId] },
  budget: limits,
  external_tool_ids: [toolId],
  baseline_report_id: null,
  answer_markdown: 'Sensitive synthesis supported by [S1].',
  evidence: [
    {
      key: 'S1',
      title: 'Sensitive evidence title',
      url: 'https://example.test/research',
      quote: 'Retained evidence passage',
      source_revision: 'source-revision-1',
      published_at: '2026-12-01T00:00:00Z',
      source_kind: 'article',
      item_id: articleId,
    },
  ],
  steps: [
    {
      id: 'step-1',
      position: 1,
      tool: 'articles.search',
      status: 'ready',
      input_summary: 'Campaign query',
      output_summary: 'One source retained',
      elapsed_ms: 20,
    },
  ],
  usage: { tool_calls: 1, tokens_reserved: 1200, elapsed_ms: 100 },
  cancel_requested: false,
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:01:00Z',
}
const preview: ReportPreview = {
  total_matches: 1,
  articles_with_text: 1,
  items_with_iocs: 0,
  items: [
    {
      id: articleId,
      title: 'Source included in report',
      url: 'https://example.test',
      feed_name: 'Feed',
      published_at: null,
      first_seen_at: baseRun.created_at,
      classification: null,
      ai_relevance_score: null,
      ai_relevance_label: null,
      tags: [],
      is_read: false,
      is_starred: false,
      has_article_text: true,
      ioc_count: 0,
      estimated_tokens: 200,
      selected: true,
      exclusion_reason: null,
    },
  ],
  estimate: {
    context_window_tokens: 32000,
    reserved_output_tokens: 4000,
    safety_margin_tokens: 1000,
    usable_input_tokens: 27000,
    estimated_source_tokens: 200,
    estimated_fixed_prompt_tokens: 500,
    estimated_batches: 1,
    estimated_model_calls: 1,
    selected_source_count: 1,
    omitted_source_count: 0,
    coverage_percent: 100,
    warnings: [],
  },
}
let root: Root | null = null
let container: HTMLDivElement | null = null
let client: QueryClient | null = null
let storedRun: ResearchRun | null
let sessionRevision: number

function savedSession(): ResearchSessionDetail {
  return {
    id: sessionId,
    title: 'Campaign research',
    revision: sessionRevision,
    created_at: baseRun.created_at,
    updated_at: baseRun.updated_at,
    latest_run_status: storedRun?.status ?? null,
    runs: storedRun ? [storedRun] : [],
  }
}

beforeEach(() => {
  mocks.apiFetch.mockReset()
  mocks.user.access.permissions = [
    'read:research',
    'write:research',
    'read:items',
    'read:reports',
    'write:reports',
  ]
  storedRun = structuredClone(baseRun)
  sessionRevision = 2
  mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) => {
    if (options?.method) return Promise.reject(new Error(`Unexpected mutation: ${path}`))
    if (path === '/research/capabilities') return Promise.resolve(capabilities)
    if (path === '/research/sessions')
      return Promise.resolve({ items: [savedSession()], next_cursor: null })
    if (path === `/research/sessions/${sessionId}`) return Promise.resolve(savedSession())
    if (path === `/research/runs/${runId}`) return Promise.resolve(storedRun)
    if (path.startsWith('/reports/library?'))
      return Promise.resolve({
        items: [
          {
            id: articleId,
            title: 'Published campaign baseline',
            status: 'ready',
            publication_status: 'published',
          },
        ],
        current_cursor: '',
        next_cursor: null,
        as_of: baseRun.updated_at,
      })
    return Promise.reject(new Error(`Unexpected read: ${path}`))
  })
})
afterEach(() => {
  act(() => root?.unmount())
  root = null
  container?.remove()
  container = null
  client?.clear()
  client = null
  document.body.innerHTML = ''
})

describe('native research workflow', () => {
  it('settles the initial saved run before revealing the composer and keeps it during later reads', async () => {
    let resolveSession!: (session: ResearchSessionDetail) => void
    let resolveRun!: (run: ResearchRun) => void
    const pendingSession = new Promise<ResearchSessionDetail>((resolve) => {
      resolveSession = resolve
    })
    let pendingRun = new Promise<ResearchRun>((resolve) => {
      resolveRun = resolve
    })
    const original = mocks.apiFetch.getMockImplementation()!
    mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) => {
      if (path === `/research/sessions/${sessionId}`) return pendingSession
      if (path === `/research/runs/${runId}`) return pendingRun
      return original(path, options)
    })
    await renderAt(`/research/${sessionId}`)
    expect(document.querySelector('a[href="/research"]')?.textContent).toBe('All research sessions')
    expect(document.querySelector('textarea')).toBeNull()
    await act(async () => resolveSession(savedSession()))
    await flush(3)
    expect(text()).toContain('Loading saved research…')
    expect(document.querySelector('select')).not.toBeNull()
    expect(document.querySelector('textarea')).toBeNull()
    await act(async () => resolveRun(baseRun))
    await flush(3)
    const question = field<HTMLTextAreaElement>('Research question')
    const findings = document.getElementById('research-run-heading')!
    expect(findings.compareDocumentPosition(question) & Node.DOCUMENT_POSITION_FOLLOWING).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    )
    act(() => setValue(question, 'Keep this unsent question'))
    pendingRun = new Promise<ResearchRun>((resolve) => {
      resolveRun = resolve
    })
    act(() => button('Refresh saved status')!.click())
    await flush(3)
    expect(field<HTMLTextAreaElement>('Research question')).toBe(question)
    expect(question.value).toBe('Keep this unsent question')
    await act(async () => resolveRun({ ...baseRun, revision: 2 }))
    await flush(3)
    expect(field<HTMLTextAreaElement>('Research question')).toBe(question)
    expect(question.value).toBe('Keep this unsent question')
    expect(mutations()).toHaveLength(0)
  })

  it.each(['empty', 'error'] as const)(
    'reveals the composer for an initially %s session without waiting indefinitely',
    async (state) => {
      if (state === 'empty') storedRun = null
      else {
        const original = mocks.apiFetch.getMockImplementation()!
        mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) =>
          path === `/research/runs/${runId}`
            ? Promise.reject(new ApiError('Saved run temporarily unavailable', 503, path))
            : original(path, options),
        )
      }
      await renderAt(`/research/${sessionId}`)
      expect(field<HTMLTextAreaElement>('Research question')).toBeDefined()
      expect(text()).toContain(
        state === 'empty' ? 'This session has no research runs yet.' : 'Saved run temporarily unavailable',
      )
      expect(mutations()).toHaveLength(0)
    },
  )

  it('keeps revealed composer eligibility behind session authority and resets initial reveal for another session', async () => {
    const router = await renderAt(`/research/${sessionId}`)
    expect(field<HTMLTextAreaElement>('Research question')).toBeDefined()
    const original = mocks.apiFetch.getMockImplementation()!
    let denied = true
    mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) =>
      path === `/research/sessions/${sessionId}` && denied
        ? Promise.reject(new ApiError('Session access withdrawn', 403, path))
        : original(path, options),
    )
    await act(async () => {
      await client!.invalidateQueries({ queryKey: ['research', 'session', sessionId] })
    })
    await flush(3)
    expect(document.querySelector('textarea')).toBeNull()
    expect(text()).not.toContain('Sensitive synthesis')
    denied = false
    act(() => button('Retry session')!.click())
    await flush(5)
    expect(field<HTMLTextAreaElement>('Research question')).toBeDefined()

    const otherSessionId = 'another-session'
    const otherRunId = 'another-run'
    let resolveOtherRun!: (run: ResearchRun) => void
    const pendingOtherRun = new Promise<ResearchRun>((resolve) => {
      resolveOtherRun = resolve
    })
    const otherRun = { ...baseRun, id: otherRunId, session_id: otherSessionId }
    mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) => {
      if (path === `/research/sessions/${otherSessionId}`)
        return Promise.resolve({ ...savedSession(), id: otherSessionId, runs: [otherRun] })
      if (path === `/research/runs/${otherRunId}`) return pendingOtherRun
      return original(path, options)
    })
    await act(async () => {
      await router.navigate(`/research/${otherSessionId}`)
    })
    await flush(3)
    expect(text()).toContain('Loading saved research…')
    expect(document.querySelector('textarea')).toBeNull()
    await act(async () => resolveOtherRun(otherRun))
    await flush(3)
    expect(field<HTMLTextAreaElement>('Research question').value).toBe('')
    expect(mutations()).toHaveLength(0)
  })

  it('loads saved research without any implicit model or tool mutation', async () => {
    await renderAt(`/research/${sessionId}`)
    expect(text()).toContain('Sensitive synthesis')
    expect(text()).toContain('Retained evidence passage')
    expect(text()).toContain('Tool history')
    expect(text()).toContain('Tokens reserved')
    expect(mutations()).toHaveLength(0)
    expect(field<HTMLInputElement>('Approved evidence lookup').checked).toBe(false)
    expect(text()).toContain('Returned evidence: Unrestricted')
    const citation = document.querySelector<HTMLAnchorElement>('a[aria-label="Source S1"]')!
    act(() => citation.click())
    expect(document.activeElement?.id).toBe(`research-source-${runId}-0`)
  })

  it('creates a session without model work and clears its accepted title before navigating', async () => {
    storedRun = null
    const original = mocks.apiFetch.getMockImplementation()!
    mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) =>
      path === '/research/sessions' && options?.method === 'POST'
        ? Promise.resolve(savedSession())
        : original(path, options),
    )
    const router = await renderAt('/research')
    act(() => setValue(field<HTMLInputElement>('Session title (optional)'), 'Campaign research'))
    act(() => button('Create session')!.click())
    await flush(6)
    expect(router.state.location.pathname).toBe(`/research/${sessionId}`)
    expect(document.querySelector('[role="alertdialog"]')).toBeNull()
    const disclosure = document.getElementById('research-history-help')!
    expect(disclosure.textContent?.replace(/\s+/g, ' ').trim()).toBe(
      'Authorized AI administrators can inspect retained model requests and responses. ' +
        'Deleting a research session does not remove that operational history. Handling labels apply.',
    )
    const question = field<HTMLTextAreaElement>('Research question')
    expect(question.getAttribute('aria-describedby')?.split(/\s+/)).toContain(disclosure.id)
    expect(disclosure.compareDocumentPosition(question) & Node.DOCUMENT_POSITION_FOLLOWING).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    )
    expect(mutations()).toHaveLength(1)
    expect(mutations()[0][0]).toBe('/research/sessions')
  })

  it('starts only on explicit submit with a bounded scope, current revision, and chosen external consent', async () => {
    const original = mocks.apiFetch.getMockImplementation()!
    mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) => {
      if (path.endsWith('/runs') && options?.method === 'POST') {
        storedRun = { ...baseRun, status: 'queued' }
        sessionRevision = 3
        return Promise.resolve(storedRun)
      }
      return original(path, options)
    })
    await renderAt(`/research/${sessionId}`)
    act(() => {
      setValue(
        field<HTMLTextAreaElement>('Research question'),
        'What changed since the previous report?',
      )
      setValue(field<HTMLInputElement>('Source search'), 'specific campaign')
      field<HTMLInputElement>('Approved evidence lookup').click()
    })
    expect(mutations()).toHaveLength(0)
    act(() => button('Start research run')!.click())
    await flush(5)
    const request = mutations().find(([path]) => path.endsWith('/runs'))!
    expect(JSON.parse(request[1].body as string)).toMatchObject({
      question: 'What changed since the previous report?',
      expected_revision: 2,
      scope: { q: 'specific campaign' },
      external_tool_ids: [toolId],
      budget: { max_steps: 6 },
    })
    expect((request[1].headers as Record<string, string>)['Idempotency-Key']).toBeTruthy()
  })

  it('preserves a failed question and reuses the idempotency key on an explicit retry', async () => {
    const original = mocks.apiFetch.getMockImplementation()!
    let writes = 0
    mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) => {
      if (path.endsWith('/runs') && options?.method === 'POST') {
        writes += 1
        return writes === 1
          ? Promise.reject(new ApiError('Research worker unavailable', 503, path))
          : Promise.resolve({ ...baseRun, status: 'queued' })
      }
      return original(path, options)
    })
    await renderAt(`/research/${sessionId}`)
    act(() =>
      setValue(field<HTMLTextAreaElement>('Research question'), 'Preserved research question'),
    )
    act(() => button('Start research run')!.click())
    await flush(5)
    expect(field<HTMLTextAreaElement>('Research question').value).toBe(
      'Preserved research question',
    )
    expect(text()).toContain('result is unconfirmed')
    act(() => button('Start research run')!.click())
    await flush(5)
    const calls = mutations().filter(([path]) => path.endsWith('/runs'))
    expect(calls).toHaveLength(2)
    expect((calls[1][1].headers as Record<string, string>)['Idempotency-Key']).toBe(
      (calls[0][1].headers as Record<string, string>)['Idempotency-Key'],
    )
  })

  it('refreshes revoked tool capabilities after a rejected run while preserving its question and consent draft', async () => {
    const original = mocks.apiFetch.getMockImplementation()!
    let capabilityReads = 0
    mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) => {
      if (path === '/research/capabilities') {
        capabilityReads += 1
        return Promise.resolve(
          capabilityReads === 1
            ? capabilities
            : { ...capabilities, tools: capabilities.tools.filter((tool) => !tool.external) },
        )
      }
      if (path.endsWith('/runs') && options?.method === 'POST')
        return Promise.reject(new ApiError('Selected tool approval was revoked', 403, path))
      return original(path, options)
    })
    await renderAt(`/research/${sessionId}`)
    act(() => {
      setValue(field<HTMLTextAreaElement>('Research question'), 'Preserve this question')
      field<HTMLInputElement>('Approved evidence lookup').click()
    })
    act(() => button('Start research run')!.click())
    await flush(5)
    expect(capabilityReads).toBe(2)
    expect(field<HTMLTextAreaElement>('Research question').value).toBe('Preserve this question')
    expect(button('Remove unavailable tool')).toBeDefined()
    expect(button('Start research run')?.disabled).toBe(true)
    expect(mutations()).toHaveLength(1)
  })

  it.each([401, 403, 404])(
    'withdraws cached findings and evidence after run access returns HTTP %s',
    async (status) => {
      await renderAt(`/research/${sessionId}`)
      const original = mocks.apiFetch.getMockImplementation()!
      mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) =>
        path === `/research/runs/${runId}`
          ? Promise.reject(new ApiError('Run access withdrawn', status, path))
          : original(path, options),
      )
      await act(async () => {
        await client!.invalidateQueries({ queryKey: ['research', 'run', runId] })
      })
      await flush(3)
      expect(text()).not.toContain('Sensitive synthesis')
      expect(text()).not.toContain('Sensitive evidence title')
      expect(text()).not.toContain('Retained evidence passage')
      expect(text()).toContain('Run access withdrawn')
      expect(button('Resume as a new run')).toBeUndefined()
    },
  )

  it('keeps a transiently stale snapshot visible with actions disabled until refreshed', async () => {
    await renderAt(`/research/${sessionId}`)
    const original = mocks.apiFetch.getMockImplementation()!
    mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) =>
      path === `/research/runs/${runId}`
        ? Promise.reject(new ApiError('Run temporarily unavailable', 503, path))
        : original(path, options),
    )
    await act(async () => {
      await client!.invalidateQueries({ queryKey: ['research', 'run', runId] })
    })
    await flush(3)
    expect(text()).toContain('Retained evidence passage')
    expect(text()).toContain('last loaded snapshot remains visible')
    expect(button('Resume as a new run')?.disabled).toBe(true)
    expect(button('Preview article report sources')?.disabled).toBe(true)
  })

  it('requests cancellation explicitly and distinguishes acceptance from completion', async () => {
    storedRun = { ...baseRun, status: 'running' }
    const original = mocks.apiFetch.getMockImplementation()!
    mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) => {
      if (path.endsWith('/cancel') && options?.method === 'POST') {
        storedRun = { ...storedRun!, cancel_requested: true }
        return Promise.resolve({
          id: runId,
          session_id: sessionId,
          revision: storedRun.revision,
          status: storedRun.status,
          cancel_requested: true,
        })
      }
      return original(path, options)
    })
    await renderAt(`/research/${sessionId}`)
    expect(mutations()).toHaveLength(0)
    act(() => button('Cancel research run')!.click())
    await flush(5)
    expect(JSON.parse(mutations()[0][1].body as string)).toEqual({ expected_revision: 1 })
    expect(text()).toContain('Cancellation requested')
    expect(text()).toContain('in-flight tool or model call may finish')
    expect(text()).toContain('Running')
  })

  it('lets an owner stop a canonically verified run after source access is withdrawn without exposing evidence', async () => {
    mocks.user.access.permissions = ['read:research', 'write:research']
    const original = mocks.apiFetch.getMockImplementation()!
    let cancelRequested = false
    mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) => {
      const minimal = {
        id: runId,
        session_id: sessionId,
        revision: 2,
        status: 'running',
        cancel_requested: cancelRequested,
      }
      if (path.endsWith('/status')) return Promise.resolve(minimal)
      if (path.endsWith('/cancel') && options?.method === 'POST') {
        cancelRequested = true
        return Promise.resolve({ ...minimal, cancel_requested: true })
      }
      if (path === `/research/sessions/${sessionId}`)
        return Promise.reject(new ApiError('Source access withdrawn', 403, path))
      return original(path, options)
    })
    await renderAt(`/research/${sessionId}?run=${runId}`)
    expect(text()).not.toContain('Sensitive synthesis')
    expect(text()).not.toContain('Sensitive evidence title')
    expect(document.querySelector('textarea')).toBeNull()
    act(() => button('Stop saved research run')!.click())
    await flush(4)
    expect(mutations().some(([path]) => path.endsWith('/cancel'))).toBe(true)
    expect(text()).toContain('Cancellation requested')
    expect(text()).not.toContain('Retained evidence passage')
  })

  it('resumes into an editable question with external tool consent cleared and no automatic submission', async () => {
    await renderAt(`/research/${sessionId}`)
    act(() => button('Resume as a new run')!.click())
    await flush()
    expect(field<HTMLTextAreaElement>('Research question').value).toBe(baseRun.question)
    expect(field<HTMLInputElement>('Source search').value).toBe('campaign')
    expect(field<HTMLInputElement>('Feed IDs').value).toBe(articleId)
    expect(field<HTMLInputElement>('Approved evidence lookup').checked).toBe(false)
    expect(mutations()).toHaveLength(0)
  })

  it('uses labeled feed choices and a searched report picker without launching research', async () => {
    await renderAt(`/research/${sessionId}`)
    expect(mocks.apiFetch.mock.calls.some(([path]) => path.startsWith('/reports/library?'))).toBe(
      false,
    )
    act(() => field<HTMLInputElement>('Vendor research feed').click())
    expect(field<HTMLInputElement>('Feed IDs').value).toBe(articleId)
    const picker = [...document.querySelectorAll<HTMLDetailsElement>('details')].find((item) =>
      item.querySelector('summary')?.textContent?.startsWith('Baseline report (optional)'),
    )!
    act(() => {
      picker.open = true
      picker.dispatchEvent(new Event('toggle', { bubbles: true }))
    })
    await flush(4)
    expect(text()).toContain('Published campaign baseline')
    const baselineLabel = [...document.querySelectorAll('label')].find((label) =>
      label.textContent?.trim().startsWith('Baseline report'),
    )!
    const select = baselineLabel.querySelector<HTMLSelectElement>('select')!
    act(() => {
      select.value = articleId
      select.dispatchEvent(new Event('change', { bubbles: true }))
    })
    expect(select.value).toBe(articleId)
    expect(mutations()).toHaveLength(0)
  })

  it('withdraws a copied question draft when its source run loses access', async () => {
    await renderAt(`/research/${sessionId}`)
    act(() => button('Resume as a new run')!.click())
    await flush()
    const original = mocks.apiFetch.getMockImplementation()!
    mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) =>
      path === `/research/runs/${runId}`
        ? Promise.reject(new ApiError('Source access withdrawn', 403, path))
        : original(path, options),
    )
    await act(async () => {
      await client!.invalidateQueries({ queryKey: ['research', 'run', runId] })
    })
    await flush(3)
    expect(document.querySelector('textarea')).toBeNull()
    expect(text()).toContain('copied from a run whose access needs verification')
    expect(button('Verify source run')).toBeDefined()
    expect(mutations()).toHaveLength(0)
  })

  it('revalidates a run before a pending discard confirmation can copy its question', async () => {
    await renderAt(`/research/${sessionId}`)
    act(() => setValue(field<HTMLTextAreaElement>('Research question'), 'My new question'))
    act(() => button('Resume as a new run')!.click())
    expect(document.querySelector('[role="alertdialog"]')).not.toBeNull()
    const original = mocks.apiFetch.getMockImplementation()!
    mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) =>
      path === `/research/runs/${runId}`
        ? Promise.reject(new ApiError('Source access withdrawn', 403, path))
        : original(path, options),
    )
    await act(async () => {
      await client!.invalidateQueries({ queryKey: ['research', 'run', runId] })
    })
    await flush(3)
    act(() => button('Discard changes')!.click())
    await flush(3)
    expect(field<HTMLTextAreaElement>('Research question').value).toBe('My new question')
    expect(text()).toContain('source run changed or its access requires verification')
    expect(mutations()).toHaveLength(0)
  })

  it('requires an explicit current report preview before report draft generation', async () => {
    const original = mocks.apiFetch.getMockImplementation()!
    mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) => {
      if (path.endsWith('/report-preview')) return Promise.resolve(preview)
      if (path.endsWith('/report-draft'))
        return Promise.resolve({
          report_id: reportId,
          task_run_id: '60000000-0000-4000-8000-000000000001',
          celery_task_id: null,
          status: 'queued',
        })
      return original(path, options)
    })
    await renderAt(`/research/${sessionId}`)
    expect(button('Generate article report draft')).toBeUndefined()
    act(() => button('Preview article report sources')!.click())
    await flush(4)
    expect(text()).toContain('Source included in report')
    expect(mutations().some(([path]) => path.endsWith('/report-draft'))).toBe(false)
    act(() => button('Generate article report draft')!.click())
    await flush(5)
    const write = mutations().find(([path]) => path.endsWith('/report-draft'))!
    expect(JSON.parse(write[1].body as string)).toEqual({ expected_revision: 1 })
    expect(document.querySelector(`a[href="/reporting/${reportId}"]`)).not.toBeNull()
  })

  it('explains why an external-only run has no article report action', async () => {
    storedRun = {
      ...baseRun,
      accepted_article_count: 0,
      evidence: [{ ...baseRun.evidence[0], item_id: null, source_kind: 'external_mcp' }],
    }
    await renderAt(`/research/${sessionId}`)
    expect(text()).toContain(
      'No accepted local articles; this run cannot create an article report.',
    )
    expect(button('Preview article report sources')).toBeUndefined()
    expect(button('Generate article report draft')).toBeUndefined()
    expect(mutations()).toHaveLength(0)
  })

  it('retires a report estimate when the saved run revision changes', async () => {
    const original = mocks.apiFetch.getMockImplementation()!
    mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) =>
      path.endsWith('/report-preview') ? Promise.resolve(preview) : original(path, options),
    )
    await renderAt(`/research/${sessionId}`)
    act(() => button('Preview article report sources')!.click())
    await flush(3)
    expect(button('Generate article report draft')).toBeDefined()
    storedRun = { ...storedRun!, revision: 2 }
    await act(async () => {
      await client!.invalidateQueries({ queryKey: ['research', 'run', runId] })
    })
    await flush(3)
    expect(button('Generate article report draft')).toBeUndefined()
  })

  it('renders imported content safely and makes a read-only session non-mutating', async () => {
    mocks.user.access.permissions = ['read:research', 'read:items']
    storedRun = {
      ...baseRun,
      answer_markdown:
        '<script>unsafe()</script> ![image](https://external.test/image) [unsafe](javascript:alert(1))',
      evidence: [
        {
          ...baseRun.evidence[0],
          title: '<img src=x onerror=unsafe()>',
          url: 'javascript:alert(1)',
          quote: '<b>literal evidence</b>',
        },
      ],
    }
    await renderAt(`/research/${sessionId}`)
    expect(document.querySelector('script,img,a[href^="javascript:"]')).toBeNull()
    expect(text()).toContain('<b>literal evidence</b>')
    expect(text()).toContain('read-only')
    expect(document.querySelector('textarea')).toBeNull()
    expect(mutations()).toHaveLength(0)
  })

  it('hides a deep-linked run whose verified parent is another session', async () => {
    const original = mocks.apiFetch.getMockImplementation()!
    mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) =>
      path === '/research/runs/foreign-run'
        ? Promise.resolve({ ...baseRun, id: 'foreign-run', session_id: 'another-session' })
        : original(path, options),
    )
    await renderAt(`/research/${sessionId}?run=foreign-run`)
    expect(text()).toContain('selected run is not in this session')
    expect(text()).not.toContain('Sensitive synthesis')
  })

  it('loads older bounded run pages without losing the latest run selection', async () => {
    const original = mocks.apiFetch.getMockImplementation()!
    const older = {
      ...baseRun,
      id: 'older-run',
      question: 'Older bounded research question',
      created_at: '2026-11-01T00:00:00Z',
    }
    mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) => {
      if (path === `/research/sessions/${sessionId}`)
        return Promise.resolve({ ...savedSession(), next_run_cursor: runId })
      if (path.includes('run_cursor='))
        return Promise.resolve({ ...savedSession(), runs: [older], next_run_cursor: null })
      return original(path, options)
    })
    await renderAt(`/research/${sessionId}`)
    act(() => button('Load older runs')!.click())
    await flush(4)
    expect(text()).toContain('Older bounded research question')
    expect(text()).toContain('Sensitive synthesis')
    expect(button('Load older runs')).toBeUndefined()
    expect(
      mocks.apiFetch.mock.calls.some(
        ([path]) => path.includes('run_cursor=') && path.includes('run_limit=10'),
      ),
    ).toBe(true)
  })

  it('deletes an entire terminal session only after explicit scope confirmation', async () => {
    const original = mocks.apiFetch.getMockImplementation()!
    mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) =>
      options?.method === 'DELETE' ? Promise.resolve(undefined) : original(path, options),
    )
    const router = await renderAt(`/research/${sessionId}`)
    act(() => button('Delete research history')!.click())
    expect(text()).toContain('including runs beyond the 1 currently loaded')
    expect(mocks.apiFetch.mock.calls.some(([, options]) => options?.method === 'DELETE')).toBe(
      false,
    )
    act(() => button('Delete entire research session')!.click())
    await flush(5)
    const request = mocks.apiFetch.mock.calls.find(([, options]) => options?.method === 'DELETE')!
    expect(JSON.parse(request[1].body as string)).toEqual({ expected_revision: 2 })
    expect(router.state.location.pathname).toBe('/research')
  })
})

async function renderAt(path: string) {
  client = new QueryClient({
    defaultOptions: {
      queries: { retry: false, refetchOnWindowFocus: false },
      mutations: { retry: false },
    },
  })
  container = document.createElement('div')
  document.body.appendChild(container)
  root = createRoot(container)
  const router = createMemoryRouter(
    [
      { path: '/research', element: <ResearchPage /> },
      { path: '/research/:sessionId', element: <ResearchPage /> },
      { path: '/reporting/:reportId', element: <p>Report</p> },
    ],
    { initialEntries: [path] },
  )
  await act(async () => {
    root!.render(
      <QueryClientProvider client={client!}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    )
  })
  await flush(5)
  return router
}
async function flush(rounds = 1) {
  for (let index = 0; index < rounds; index++)
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0))
    })
}
function text() {
  return document.body.textContent ?? ''
}
function button(label: string) {
  return [...document.querySelectorAll<HTMLButtonElement>('button')].find(
    (item) => item.textContent?.trim() === label,
  )
}
function field<T extends HTMLInputElement | HTMLTextAreaElement>(label: string): T {
  const element = [...document.querySelectorAll('label')]
    .find((item) => item.textContent?.trim().startsWith(label))
    ?.querySelector<T>('input,textarea')
  if (!element) throw new Error(`Missing field: ${label}`)
  return element
}
function setValue(input: HTMLInputElement | HTMLTextAreaElement, value: string) {
  const prototype =
    input instanceof HTMLTextAreaElement
      ? HTMLTextAreaElement.prototype
      : HTMLInputElement.prototype
  Object.getOwnPropertyDescriptor(prototype, 'value')?.set?.call(input, value)
  input.dispatchEvent(new Event('input', { bubbles: true }))
}
function mutations() {
  return mocks.apiFetch.mock.calls.filter(([, options]) => options?.method === 'POST') as Array<
    [string, RequestInit]
  >
}
