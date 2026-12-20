import { useEffect, useRef, type Dispatch, type SetStateAction } from 'react'
import { useQueries } from '@tanstack/react-query'
import { ApiError, apiFetch } from '../api/client'
import type { ItemListEntry, ItemListResponse } from '../types/api'
import type { useQueryAccessScope } from '../hooks/useQueryAccessScope'
import { buildDashboardItemsQueryKey, deriveTimeWindow, resolveWindowTimeFilter } from './dashboardPageUtils'
import { MOBILE_DASHBOARD_PAGE_SIZE } from './dashboardPanelPresentation'
import { createDefaultRssWindowFilters, HIDDEN_TAGS, type DashboardWindow, type WindowTimeFilter } from './dashboardSavedViews'

type RssWindow = Extract<DashboardWindow, { type: 'rss' }>
type Bounds = { sinceIso: string | null; untilIso: string | null }
type CursorHistory = { configuration: string; legacy: boolean; firstPagePinned: boolean; bounds: Bounds; cursors: Map<number, string> }
type ItemLibraryPage = { items: ItemListEntry[]; current_cursor: string; next_cursor: string | null; as_of: string; page_size: number }
export type DashboardItemsPage = { items: ItemListEntry[]; page: number; page_size: number; total?: number;
  current_cursor?: string; next_cursor?: string | null; as_of?: string }
const MAX_RETAINED_CURSORS = 512

function requireLibraryPage(value: ItemLibraryPage): ItemLibraryPage {
  if (!value || !Array.isArray(value.items) || typeof value.current_cursor !== 'string'
    || !value.current_cursor || value.current_cursor.length > 2048
    || value.next_cursor !== null && (typeof value.next_cursor !== 'string' || !value.next_cursor || value.next_cursor.length > 2048)
    || !Number.isInteger(value.page_size) || value.page_size < 1 || value.page_size > 100
    || typeof value.as_of !== 'string' || !Number.isFinite(Date.parse(value.as_of))) {
    throw new Error('Article browsing returned an invalid page. Refresh the dashboard to try again.')
  }
  return value
}

export function invalidItemCursor(error: unknown) {
  return error instanceof ApiError && error.status === 422 && error.code === 'invalid_item_cursor'
}

export function useDashboardItemsQueries({
  rssWindows, rssPhoneLayout, isWideLayout, resolvedMobileWindowId, rssDeferredSearchTermsByWindowId,
  aiRelevanceEnabled, dashboardTimeFilter, relativeTimeAnchorMs, itemsAccess, setWindows,
}: {
  rssWindows: RssWindow[]; rssPhoneLayout: boolean; isWideLayout: boolean; resolvedMobileWindowId: string | null
  rssDeferredSearchTermsByWindowId: Record<string, string>; aiRelevanceEnabled: boolean
  dashboardTimeFilter: WindowTimeFilter; relativeTimeAnchorMs: number
  itemsAccess: ReturnType<typeof useQueryAccessScope>; setWindows: Dispatch<SetStateAction<DashboardWindow[]>>
}) {
  const histories = useRef(new Map<string, CursorHistory>())
  useEffect(() => {
    const live = new Set(rssWindows.map((window) => window.id))
    for (const id of histories.current.keys()) if (!live.has(id)) histories.current.delete(id)
  }, [rssWindows])
  const inputs = rssWindows.map((window) => {
    const filters = window.rss_filters ?? createDefaultRssWindowFilters()
    const timeFilter = resolveWindowTimeFilter(window, dashboardTimeFilter)
    const movingBounds = deriveTimeWindow(timeFilter.time_range, timeFilter.custom_since_date,
      timeFilter.custom_until_date, timeFilter.rolling_days, relativeTimeAnchorMs)
    const normalized = {
      selected_feed_ids: filters.selected_feed_ids.slice().sort().join(','),
      selected_tags: filters.selected_tags.filter((name) => !HIDDEN_TAGS.has(name)).slice().sort().join(','),
      q: rssDeferredSearchTermsByWindowId[window.id] ?? filters.q,
      read_status: filters.read_status, star_status: filters.star_status,
      ai_relevance: aiRelevanceEnabled ? filters.ai_relevance : 'all',
      sort: filters.sort, page_size: rssPhoneLayout ? MOBILE_DASHBOARD_PAGE_SIZE : filters.page_size,
    }
    const configuration = JSON.stringify({ ...normalized, timeFilter })
    let history = histories.current.get(window.id)
    if (!history || history.configuration !== configuration) {
      // Older saved/numbered pages remain valid legacy reads. Fresh browsing
      // starts a cursor chain; opaque cursors never enter saved views or URLs.
      history = { configuration, legacy: filters.page !== 1, firstPagePinned: false, bounds: movingBounds, cursors: new Map() }
      histories.current.set(window.id, history)
    }
    if (filters.page > 1 && !history.legacy && !history.cursors.has(filters.page)) {
      // Loading a saved arrangement can restore a numbered page on an already
      // mounted window. Only our navigation callback can supply its cursor.
      history.legacy = true
      history.firstPagePinned = false
      history.bounds = movingBounds
      history.cursors.clear()
    }
    const bounds = filters.page === 1 && !history.firstPagePinned ? movingBounds : history.bounds
    const key = { ...normalized, since: bounds.sinceIso, until: bounds.untilIso, page: filters.page }
    const params = new URLSearchParams({ page_size: String(key.page_size), sort: key.sort })
    if (key.selected_feed_ids) params.set('feed_ids', key.selected_feed_ids)
    if (key.selected_tags) params.set('tags', key.selected_tags)
    if (key.q) params.set('q', key.q)
    if (key.since) params.set('since', key.since)
    if (key.until) params.set('until', key.until)
    if (key.read_status !== 'all') params.set('is_read', String(key.read_status === 'read'))
    if (key.star_status !== 'all') params.set('is_starred', String(key.star_status === 'starred'))
    if (key.ai_relevance !== 'all') params.set('ai_relevance', key.ai_relevance)
    const cursor = filters.page > 1 || history.firstPagePinned ? history.cursors.get(filters.page) : undefined
    if (history.legacy) params.set('page', String(filters.page))
    else if (cursor) params.set('cursor', cursor)
    return { window, filters, key, params, cursor, history, bounds }
  })
  const queries = useQueries({ queries: inputs.map((input) => ({
    queryKey: [...buildDashboardItemsQueryKey(input.key), input.history.legacy ? 'offset' : 'cursor', input.cursor ?? null],
    enabled: (isWideLayout || input.window.id === resolvedMobileWindowId)
      && (input.history.legacy || input.filters.page === 1 || Boolean(input.cursor)),
    retry: (count: number, error: unknown) => !invalidItemCursor(error) && count < 1,
    refetchInterval: input.filters.page === 1 ? 60_000 : false,
    placeholderData: (previous: Awaited<ReturnType<typeof itemsAccess.read<DashboardItemsPage>>> | undefined) =>
      itemsAccess.currentData(previous) === undefined ? undefined : previous,
    ...itemsAccess.queryOptions(async ({ signal }): Promise<DashboardItemsPage> => {
      if (input.history.legacy) return apiFetch<ItemListResponse>(`/items?${input.params}`, { signal })
      const result = requireLibraryPage(await apiFetch<ItemLibraryPage>(`/items/library?${input.params}`, { signal }))
      if (result.page_size !== input.key.page_size || result.items.length > result.page_size) {
        throw new Error('Article browsing returned an incompatible page size. Refresh the dashboard to try again.')
      }
      return { ...result, page: input.filters.page }
    }, 60_000, invalidItemCursor),
  })) })

  function changePage(id: string, page: number) {
    setWindows((current) => current.map((window) => window.id !== id || window.type !== 'rss' ? window : {
      ...window, rss_filters: { ...(window.rss_filters ?? createDefaultRssWindowFilters()), page },
    }))
  }
  function navigateRssPage(id: string, next: number) {
    const index = inputs.findIndex((input) => input.window.id === id)
    const input = inputs[index]
    const query = queries[index]
    if (!input || !query || query.isFetching || query.isError || query.isPlaceholderData || !query.data) return
    if (next < 1 || next !== input.filters.page - 1 && next !== input.filters.page + 1) return
    if (input.history.legacy) { changePage(id, next); return }
    const data = query.data
    if (!data.current_cursor) return
    input.history.bounds = input.bounds
    input.history.firstPagePinned = true
    input.history.cursors.set(input.filters.page, data.current_cursor)
    if (data.next_cursor) input.history.cursors.set(input.filters.page + 1, data.next_cursor)
    if (next < 1 || !input.history.cursors.has(next)) return
    while (input.history.cursors.size > MAX_RETAINED_CURSORS) {
      const oldest = [...input.history.cursors.keys()].find((key) => key !== 1 && key !== next)
      if (oldest === undefined) break
      input.history.cursors.delete(oldest)
    }
    changePage(id, next)
  }
  function restartRssPagination(id?: string) {
    for (const input of inputs) {
      if (id && input.window.id !== id || input.history.legacy && !id) continue
      input.history.cursors.clear()
      input.history.legacy = false
      input.history.firstPagePinned = false
      changePage(input.window.id, 1)
    }
  }
  const canPreviousRssPage = (id: string) => {
    const input = inputs.find((entry) => entry.window.id === id)
    return Boolean(input && input.filters.page > 1 && (input.history.legacy || input.history.cursors.has(input.filters.page - 1)))
  }
  return { queries, navigateRssPage, restartRssPagination, canPreviousRssPage,
    resetRssCursorHistory: () => histories.current.clear() }
}
