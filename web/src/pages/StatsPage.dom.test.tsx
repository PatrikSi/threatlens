// @vitest-environment jsdom
import { MemoryRouter } from 'react-router-dom'

import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { apiFetch } from '../api/client'
import type { StatsOverviewResponse } from '../types/api'

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const statsPageDomMocks = vi.hoisted(() => ({
  client: {},
  feeds: [
    { id: 'feed-1', name: 'Feed One' },
    { id: 'feed-2', name: 'Feed Two' },
  ],
  overview: undefined as StatsOverviewResponse | undefined,
  queries: [] as Array<{ queryKey: unknown[]; queryFn?: (context: { signal: AbortSignal }) => Promise<unknown> }>,
}))

vi.mock('../api/client', async (original) => ({ ...(await original<object>()), apiFetch: vi.fn() }))

vi.mock('@tanstack/react-query', () => ({
  useQueryClient: () => statsPageDomMocks.client,
  useQuery: (options: { queryKey: unknown[]; queryFn?: (context: { signal: AbortSignal }) => Promise<unknown> }) => {
    const { queryKey } = options
    statsPageDomMocks.queries.push(options)
    return {
    data: queryKey[0] === 'feeds' || queryKey[0] === 'stats' && queryKey[1] === 'feeds'
      ? statsPageDomMocks.feeds : queryKey[0] === 'stats' && queryKey[1] === 'overview' ? statsPageDomMocks.overview : undefined,
    isLoading: false,
    isError: false,
    error: null,
  } },
}))
vi.mock('../hooks/useCurrentUser', () => ({
  useCurrentUser: () => ({ data: { role: 'viewer', access: { permissions: ['read:stats'] } }, isLoading: false }),
}))

import { StatsPage } from './StatsPage'

let root: Root | null = null
let container: HTMLDivElement | null = null

function renderPage() {
  container = document.createElement('div')
  document.body.appendChild(container)
  root = createRoot(container)
  act(() => {
    root?.render(<MemoryRouter><StatsPage /></MemoryRouter>)
  })
  return container
}

afterEach(() => {
  act(() => {
    root?.unmount()
  })
  root = null
  container?.remove()
  container = null
  document.body.innerHTML = ''
  statsPageDomMocks.feeds = [
    { id: 'feed-1', name: 'Feed One' },
    { id: 'feed-2', name: 'Feed Two' },
  ]
  statsPageDomMocks.overview = undefined
  statsPageDomMocks.queries = []
  vi.clearAllMocks()
})

describe('StatsPage filters', () => {
  it('requests a bounded overview breakdown without narrowing the summary scope', async () => {
    renderPage()
    const options = statsPageDomMocks.queries.find(({ queryKey }) => queryKey[1] === 'overview')!
    expect(options.queryKey).toContain(100)
    await act(async () => { await options.queryFn!({ signal: new AbortController().signal }) })
    const path = vi.mocked(apiFetch).mock.lastCall![0]
    const params = new URLSearchParams(path.split('?')[1])
    expect(params.get('feed_limit')).toBe('100')
    expect(params.has('feed_ids')).toBe(false)
  })

  it('discloses omitted feed rows while retaining whole-scope summary totals', () => {
    statsPageDomMocks.overview = {
      generated_at: '2026-12-20T00:00:00Z', window_days: 30,
      window_start_at: '2026-11-20T00:00:00Z', window_end_at: '2026-12-20T00:00:00Z',
      totals: { feeds_total: 401, feeds_enabled: 401, feeds_disabled: 0, items_total: 1000,
        items_new: 0, items_content_fetched: 1000, items_error: 0, articles_total: 1000 },
      activity: { items_last_24h: 25, items_last_7d: 100, items_last_30d: 1000 },
      derived: { extraction_success_rate_pct: 100, error_rate_pct: 0, avg_items_per_day_window: 33.3 },
      status_breakdown: [], daily_volume: [], top_domains: [],
      feed_breakdown: [{ feed_id: 'feed-1', feed_name: 'Feed One', total_items: 25, items_in_window: 25,
        error_items: 0, content_fetched_items: 25, last_published_at: null, last_seen_at: null }],
      feed_breakdown_total: 401, feed_breakdown_limit: 100, feed_breakdown_truncated: true,
    }
    const view = renderPage()
    expect(view.textContent).toContain('Feed breakdown shows the top 1 of 401 accessible feeds.')
    expect(view.textContent).toContain('Summary totals include every selected feed.')
    expect(view.textContent).toContain('Total Items1000')
  })

  it('makes the all-feeds scope explicit and restores it from a selected subset', () => {
    const view = renderPage()
    const all = [...view.querySelectorAll('button')].find((button) => button.textContent?.trim() === 'Use all accessible feeds')!
    expect(all.disabled).toBe(true)
    const one = [...view.querySelectorAll('label')].find((label) => label.textContent?.includes('Feed One'))!.querySelector('input')!
    act(() => one.click())
    expect(all.disabled).toBe(false)
    expect(view.textContent).toContain('1 selected')
    act(() => all.click())
    expect(all.disabled).toBe(true)
    expect(view.textContent).toContain('All feeds selected')
  })

  it('keeps the mobile feed filter collapsed until requested', () => {
    const view = renderPage()
    const toggle = Array.from(view.querySelectorAll('button')).find((button) => button.textContent?.includes('Feed filter'))
    const filters = view.querySelector<HTMLElement>('#stats-feed-filters')

    expect(toggle?.getAttribute('aria-expanded')).toBe('false')
    expect(filters?.className).toContain('hidden')

    act(() => {
      toggle?.dispatchEvent(new MouseEvent('click', { bubbles: true }))
    })

    expect(toggle?.getAttribute('aria-expanded')).toBe('true')
    expect(filters?.className).toContain('block')
  })

  it('labels the time window and preserves deleted feeds without broadening the selection', () => {
    const view = renderPage()
    const feedTwoCheckbox = Array.from(view.querySelectorAll('label'))
      .find((label) => label.textContent?.includes('Feed Two'))
      ?.querySelector<HTMLInputElement>('input')

    expect(view.querySelector('label[for="stats-time-window"]')?.textContent).toContain('Statistics time window')
    expect(view.querySelector('#stats-time-window')?.parentElement?.className).toContain('grid-cols-2')

    act(() => {
      feedTwoCheckbox?.dispatchEvent(new MouseEvent('click', { bubbles: true }))
    })
    expect(view.textContent).toContain('1 selected')

    statsPageDomMocks.feeds = [{ id: 'feed-1', name: 'Feed One' }]
    act(() => {
      root?.render(<MemoryRouter><StatsPage /></MemoryRouter>)
    })

    expect(view.textContent).toContain('1 selected')
    expect(view.textContent).toContain('1 selected feeds are unavailable')
  })
})
