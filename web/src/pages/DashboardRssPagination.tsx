import { calculateDashboardTotalPages, MOBILE_DASHBOARD_PAGE_SIZE, resolvePanelPageSize } from './dashboardPanelPresentation'
import { createDefaultRssWindowFilters, PAGE_SIZE_OPTIONS, type DashboardRssWindowFilters } from './dashboardSavedViews'
import type { DashboardPageController } from './useDashboardPageController'

type DashboardWindow = DashboardPageController['renderedWindows'][number]
export function DashboardRssPagination({ controller, windowLayout }: { controller: DashboardPageController; windowLayout: DashboardWindow }) {
  const { rssQueriesByWindowId, navigateRssPage, restartRssPagination, canPreviousRssPage, updateWindowRssFilters } = controller
  const rssFilters = windowLayout.rss_filters ?? createDefaultRssWindowFilters()
  const rssQuery = rssQueriesByWindowId[windowLayout.id]
  const knownTotal = typeof rssQuery?.data?.total === 'number'
  const rssTotalPages = calculateDashboardTotalPages(rssQuery?.data?.total,
    resolvePanelPageSize(rssQuery?.data?.page_size, rssFilters.page_size))
  return (
    <div className="grid grid-cols-[auto_1fr_auto] items-center gap-2 border-t border-slate/20 px-2 py-2 text-xs sm:flex sm:flex-wrap sm:justify-between sm:px-3 dark:border-cyan-900/40">
      <div className="flex gap-1">
      <button type="button" className="rounded border border-slate/20 px-2 py-1 disabled:opacity-50 dark:border-cyan-900/40"
        disabled={rssFilters.page <= 1 || rssQuery?.isFetching} aria-label={`${windowLayout.title} first page`}
        onClick={() => restartRssPagination(windowLayout.id)}>First</button>
      <button
        className="min-w-11 rounded border border-slate/20 px-2 py-1 disabled:opacity-50 sm:min-w-0 dark:border-cyan-900/40"
        disabled={!canPreviousRssPage(windowLayout.id) || rssQuery?.isFetching || rssQuery?.isError}
        title={rssFilters.page > 1 && !canPreviousRssPage(windowLayout.id)
          ? 'Earlier positions were released. First restarts article browsing.' : 'Previous page'}
        onClick={() =>
          navigateRssPage(windowLayout.id, rssFilters.page - 1)
        }
      >
        Prev
      </button>
      </div>
      <span className="text-center sm:w-auto">
        <span className="sm:hidden">Page {rssFilters.page}{knownTotal ? ` of ${rssTotalPages}` : ''} · {MOBILE_DASHBOARD_PAGE_SIZE} per page</span>
        <span className="hidden sm:inline">Page {rssFilters.page}{knownTotal ? ` / ${rssTotalPages}` : ''}</span>
      </span>
      <button
        className="min-w-11 rounded border border-slate/20 px-2 py-1 disabled:opacity-50 sm:order-4 sm:min-w-0 dark:border-cyan-900/40"
        disabled={rssQuery?.isFetching || rssQuery?.isError || (knownTotal ? rssFilters.page >= rssTotalPages : !rssQuery?.data?.next_cursor)}
        onClick={() =>
          navigateRssPage(windowLayout.id, rssFilters.page + 1)
        }
      >
        Next
      </button>
      <div className="hidden items-center justify-center gap-1 sm:order-3 sm:ml-auto sm:flex sm:gap-2">
        <label className="hidden text-xs text-slate sm:inline dark:text-slate-300">Per page</label>
        <select
          className="hidden rounded border border-slate/20 bg-white px-2 py-1 text-xs sm:block dark:border-cyan-900/40 dark:bg-[#072019]"
          value={rssFilters.page_size}
          onChange={(event) =>
            updateWindowRssFilters(windowLayout.id, (current) => ({
              ...current,
              page_size: Number(event.target.value) as DashboardRssWindowFilters['page_size'],
            }))
          }
          aria-label={`${windowLayout.title} results per page`}
        >
          {PAGE_SIZE_OPTIONS.map((option) => (
            <option key={option} value={option}>
              {option}
            </option>
          ))}
        </select>
      </div>
    </div>
  )
}
