// @vitest-environment jsdom
import { act } from 'react'
import { useState } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, apiFetch } from '../api/client'
import { useQueryAccessScope } from '../hooks/useQueryAccessScope'
import { createWindowLayout, type DashboardWindow } from './dashboardSavedViews'
import { useDashboardItemsQueries } from './useDashboardItemsQueries'

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
vi.mock('../api/client', async (original) => ({ ...(await original<object>()), apiFetch: vi.fn() }))
let root: Root
let client: QueryClient
let current: ReturnType<typeof useDashboardItemsQueries>
let access: ReturnType<typeof useQueryAccessScope>
let replaceWindows: React.Dispatch<React.SetStateAction<DashboardWindow[]>>
let windowPage: number
const timestamp = '2026-12-20T00:00:00Z'
function page(id: string, cursor: string, next: string | null) {
  return { items: [{ id }], current_cursor: cursor, next_cursor: next, as_of: timestamp, page_size: 25 }
}
function Harness({ initialPage = 1 }: { initialPage?: number }) {
  const [windows, setWindows] = useState<DashboardWindow[]>(() => {
    const window = createWindowLayout('rss', 1, 1440, 1000)
    return [{ ...window, id: 'rss-test', rss_filters: { ...window.rss_filters!, page: initialPage } } as DashboardWindow]
  })
  replaceWindows = setWindows
  windowPage = windows[0].rss_filters!.page
  access = useQueryAccessScope(['dashboard', 'items'])
  current = useDashboardItemsQueries({
    rssWindows: windows.filter((window) => window.type === 'rss'), rssPhoneLayout: false,
    isWideLayout: true, resolvedMobileWindowId: 'rss-test', rssDeferredSearchTermsByWindowId: {},
    aiRelevanceEnabled: false,
    dashboardTimeFilter: { time_range: 'all', custom_since_date: '', custom_until_date: '', rolling_days: '7' },
    relativeTimeAnchorMs: Date.parse(timestamp), itemsAccess: access, setWindows,
  })
  return null
}
async function settle() { await act(async () => { await new Promise((done) => setTimeout(done, 20)) }) }
async function mount(initialPage = 1) {
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  root = createRoot(document.createElement('div'))
  act(() => root.render(<QueryClientProvider client={client}><Harness initialPage={initialPage} /></QueryClientProvider>))
  await settle()
}
afterEach(() => { act(() => root?.unmount()); client?.clear(); vi.clearAllMocks() })

describe('dashboard cursor browsing', () => {
  it('uses count-free next/previous cursors and refreshes the cutoff explicitly', async () => {
    vi.mocked(apiFetch).mockImplementation((path) => {
      const cursor = new URLSearchParams(path.split('?')[1]).get('cursor')
      return Promise.resolve(cursor === 'second' ? page('second-row', 'second', null) : page('first-row', 'first', 'second')) as never
    })
    await mount()
    expect(vi.mocked(apiFetch).mock.lastCall![0]).toContain('/items/library?')
    expect(current.queries[0].data?.total).toBeUndefined()
    expect(current.queries[0].data?.items[0].id).toBe('first-row')
    act(() => current.navigateRssPage('rss-test', 2)); await settle()
    expect(windowPage).toBe(2)
    expect(current.queries[0].data?.items[0].id).toBe('second-row')
    expect(vi.mocked(apiFetch).mock.lastCall![0]).toContain('cursor=second')
    act(() => current.navigateRssPage('rss-test', 1)); await settle()
    expect(vi.mocked(apiFetch).mock.lastCall![0]).toContain('cursor=first')
    act(() => current.restartRssPagination('rss-test'))
    await act(async () => { await client.invalidateQueries({ queryKey: ['dashboard', 'items'] }) }); await settle()
    expect(new URLSearchParams(vi.mocked(apiFetch).mock.lastCall![0].split('?')[1]).has('cursor')).toBe(false)
  })

  it('keeps restored numbered legacy pages compatible', async () => {
    vi.mocked(apiFetch).mockImplementation((path) => Promise.resolve({ items: [], total: 250,
      page: Number(new URLSearchParams(path.split('?')[1]).get('page')), page_size: 25 }) as never)
    await mount(3)
    expect(vi.mocked(apiFetch).mock.lastCall![0]).toContain('/items?')
    expect(current.queries[0].data?.page).toBe(3)
    expect(current.queries[0].data?.total).toBe(250)
    act(() => current.navigateRssPage('rss-test', 2)); await settle()
    expect(current.queries[0].data?.page).toBe(2)
  })

  it('loads a restored numbered position on an already mounted window with unchanged filters', async () => {
    vi.mocked(apiFetch).mockImplementation((path) => path.startsWith('/items?')
      ? Promise.resolve({ items: [], total: 250, page: 3, page_size: 25 }) as never
      : Promise.resolve(page('first-row', 'first', 'second')) as never)
    await mount()
    act(() => replaceWindows((windows) => windows.map((window) => window.type !== 'rss' ? window : ({
      ...window, rss_filters: { ...window.rss_filters, page: 3 },
    }))))
    await settle()
    const path = vi.mocked(apiFetch).mock.lastCall![0]
    expect(path).toContain('/items?')
    expect(new URLSearchParams(path.split('?')[1]).get('page')).toBe('3')
    expect(current.queries[0].data?.page).toBe(3)
    expect(current.queries[0].data?.total).toBe(250)
  })

  it('clears tracked cursor positions only after an accepted view-state application', async () => {
    vi.mocked(apiFetch).mockImplementation((path) => path.startsWith('/items?')
      ? Promise.resolve({ items: [], total: 250, page: 2, page_size: 25 }) as never
      : Promise.resolve(page('cursor-row', 'first', 'second')) as never)
    await mount()
    act(() => current.navigateRssPage('rss-test', 2)); await settle()
    expect(vi.mocked(apiFetch).mock.lastCall![0]).toContain('/items/library?')
    const admission = access.captureResult()(true)
    act(() => {
      current.resetRssCursorHistory()
      replaceWindows((windows) => windows.map((window) => window.type !== 'rss' ? window : ({
        ...window, rss_filters: { ...window.rss_filters, page: 2 },
      })))
    })
    await settle()
    expect(vi.mocked(apiFetch).mock.lastCall![0]).toContain('/items?')
    expect(current.queries[0].data?.page).toBe(2)
    expect(current.queries[0].data?.total).toBe(250)
    expect(access.currentData(admission)).toBe(true)
  })

  it('resets cursor state for changed filters without narrowing the saved page-size control', async () => {
    vi.mocked(apiFetch).mockResolvedValue(page('row', 'first', 'second'))
    await mount()
    act(() => current.navigateRssPage('rss-test', 2)); await settle()
    act(() => replaceWindows((windows) => windows.map((window) => window.type !== 'rss' ? window : ({ ...window,
      rss_filters: { ...window.rss_filters, q: 'changed scope', page: 1 } }))))
    await settle()
    const params = new URLSearchParams(vi.mocked(apiFetch).mock.lastCall![0].split('?')[1])
    expect(params.get('q')).toBe('changed scope')
    expect(params.has('cursor')).toBe(false)
    expect(params.get('page_size')).toBe('25')
  })

  it('retires all old list authority for an invalid cursor until a fresh cursor-free read succeeds', async () => {
    let invalid = false
    vi.mocked(apiFetch).mockImplementation((path) => invalid
      ? Promise.reject(new ApiError('Browsing position expired', 422, path, null, { code: 'invalid_item_cursor' }))
      : Promise.resolve(page('private-row', 'first', 'second')) as never)
    await mount()
    const admission = access.captureResult()(true)
    invalid = true
    act(() => current.navigateRssPage('rss-test', 2)); await settle()
    expect(current.queries[0].error).toMatchObject({ status: 422, code: 'invalid_item_cursor' })
    expect(access.denied).toBe(true)
    expect(access.currentData(admission)).toBeUndefined()
    expect(current.queries[0].data).toBeUndefined()
    invalid = false
    act(() => current.restartRssPagination('rss-test'))
    await act(async () => { await client.invalidateQueries({ queryKey: ['dashboard', 'items'] }) }); await settle()
    expect(access.denied).toBe(false)
    expect(current.queries[0].data?.items[0].id).toBe('private-row')
    expect(access.currentData(admission)).toBeUndefined()
  })

  it.each([422, 503])('does not withdraw read authority for an ordinary %s failure', async (status) => {
    vi.mocked(apiFetch).mockResolvedValue(page('row', 'first', 'second'))
    await mount()
    vi.mocked(apiFetch).mockRejectedValue(new ApiError('Read unavailable', status, '/items/library'))
    await act(async () => { await current.queries[0].refetch() }); await settle()
    expect(access.denied).toBe(false)
  })

  it.each(['error', 'success'])('does not let an old cursor %s change a newer authorized generation', async (outcome) => {
    let resolve!: (value: ReturnType<typeof page>) => void
    let reject!: (error: Error) => void
    const pending = new Promise<ReturnType<typeof page>>((done, fail) => { resolve = done; reject = fail })
    let fresh = false
    vi.mocked(apiFetch).mockImplementation((path) => new URLSearchParams(path.split('?')[1]).get('cursor') === 'second'
      ? pending as never : Promise.resolve(page(fresh ? 'fresh-row' : 'old-row', 'first', 'second')) as never)
    await mount()
    act(() => current.navigateRssPage('rss-test', 2)); await settle()
    await act(async () => {
      await access.read(() => Promise.reject(new ApiError('Access withdrawn', 403, '/items/library'))).catch(() => undefined)
    })
    expect(access.denied).toBe(true)
    fresh = true
    act(() => current.restartRssPagination('rss-test'))
    await act(async () => { await client.invalidateQueries({ queryKey: ['dashboard', 'items'] }) }); await settle()
    expect(access.denied).toBe(false)
    expect(current.queries[0].data?.items[0].id).toBe('fresh-row')
    await act(async () => {
      if (outcome === 'error') reject(new ApiError('Expired old position', 422, '/items/library', null, { code: 'invalid_item_cursor' }))
      else resolve(page('late-private-row', 'second', null))
      await Promise.resolve()
    })
    await settle()
    expect(access.denied).toBe(false)
    expect(current.queries[0].data?.items[0].id).toBe('fresh-row')
  })
})
