import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'

import { apiFetch } from '../api/client'
import { resolveApiErrorMessage } from '../api/errors'
import { useQueryAccessScope } from '../hooks/useQueryAccessScope'
import type { ReportLibraryPage } from '../types/reports'

const INPUT =
  'mt-1 block w-full rounded border border-slate/30 bg-white px-3 py-2 text-sm dark:border-cyan-900/40 dark:bg-[#072019]'
const BUTTON =
  'min-h-10 rounded border border-slate/30 px-3 py-2 text-sm font-semibold disabled:opacity-50 dark:border-white/20'

export function ResearchBaselinePicker({
  value,
  onChange,
  canRead,
  disabled,
}: {
  value: string
  onChange: (id: string) => void
  canRead: boolean
  disabled: boolean
}) {
  const [open, setOpen] = useState(false)
  const [searchDraft, setSearchDraft] = useState('')
  const [search, setSearch] = useState('')
  const [cursors, setCursors] = useState<Array<string | null>>([null])
  const [page, setPage] = useState(0)
  const params = new URLSearchParams({ limit: '25', status: 'ready' })
  if (search) params.set('q', search)
  if (cursors[page]) params.set('cursor', cursors[page]!)
  const path = `/reports/library?${params}`
  const access = useQueryAccessScope(['reports', 'library'])
  const query = useQuery({
    queryKey: ['reports', 'library', path],
    ...access.queryOptions(({ signal }) => apiFetch<ReportLibraryPage>(path, { signal })),
    enabled: canRead && open && !disabled,
  })
  const data = canRead && !access.denied ? query.data : undefined
  const selected = data?.items.find((report) => report.id === value)
  const applySearch = () => {
    setSearch(searchDraft.trim())
    setPage(0)
    setCursors([null])
  }
  return (
    <details
      onToggle={(event) => setOpen(event.currentTarget.open)}
      className="mt-3 rounded border border-slate/20 p-3 dark:border-white/10"
    >
      <summary className="cursor-pointer text-sm font-semibold">
        Baseline report (optional){value ? ' · Selected' : ''}
      </summary>
      <p className="mt-2 text-xs text-slate dark:text-slate-300">
        Choose a completed report for comparison. Search and paging read the saved report library.
      </p>
      {!canRead ? (
        <p className="mt-2 text-sm text-slate dark:text-slate-300">
          Report read access is required to select a baseline.
        </p>
      ) : (
        <>
          <div
            role="search"
            aria-label="Find a baseline report"
            className="mt-3 flex flex-wrap items-end gap-2"
          >
            <label className="min-w-0 flex-1 text-xs font-semibold">
              Search baseline report titles
              <input
                type="search"
                maxLength={200}
                value={searchDraft}
                disabled={disabled}
                className={INPUT}
                onChange={(event) => setSearchDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter') {
                    event.preventDefault()
                    applySearch()
                  }
                }}
              />
            </label>
            <button
              type="button"
              className={BUTTON}
              disabled={disabled || query.isFetching}
              onClick={applySearch}
            >
              Search reports
            </button>
          </div>
          {query.isLoading && (
            <p role="status" className="mt-2 text-sm">
              Loading baseline reports…
            </p>
          )}
          {query.isError && (
            <div role="alert" className="mt-2 text-sm text-amber-900 dark:text-amber-200">
              <p>
                {resolveApiErrorMessage(query.error, 'Baseline reports could not be verified.')}
                {data ? ' The last loaded choices are shown; refresh before selecting.' : ''}
              </p>
              <button
                type="button"
                className={`${BUTTON} mt-2`}
                onClick={() => {
                  void query.refetch()
                }}
                disabled={disabled}
              >
                Retry baseline reports
              </button>
            </div>
          )}
          {data && (
            <>
              <label className="mt-3 block text-sm font-semibold">
                Baseline report
                <select
                  value={value}
                  className={INPUT}
                  disabled={disabled || query.isError || query.isFetching}
                  onChange={(event) => onChange(event.target.value)}
                >
                  <option value="">No baseline report</option>
                  {value && !selected && (
                    <option value={value}>Previously selected report (not on this page)</option>
                  )}
                  {data.items.map((report) => (
                    <option key={report.id} value={report.id}>
                      {report.title} · {report.publication_status ?? 'draft'}
                    </option>
                  ))}
                </select>
              </label>
              {!data.items.length && (
                <p className="mt-2 text-sm text-slate dark:text-slate-300">
                  No completed reports match this search.
                </p>
              )}
              <nav
                aria-label="Baseline report pages"
                className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs"
              >
                <span>Page {page + 1}</span>
                <div className="flex gap-2">
                  <button
                    type="button"
                    className={BUTTON}
                    disabled={disabled || query.isFetching || page === 0}
                    onClick={() => setPage((current) => Math.max(0, current - 1))}
                  >
                    Previous baseline reports
                  </button>
                  <button
                    type="button"
                    className={BUTTON}
                    disabled={disabled || query.isFetching || query.isError || !data.next_cursor}
                    onClick={() => {
                      if (data.next_cursor) {
                        setCursors((current) => [...current.slice(0, page + 1), data.next_cursor])
                        setPage((current) => current + 1)
                      }
                    }}
                  >
                    Next baseline reports
                  </button>
                </div>
              </nav>
            </>
          )}
        </>
      )}
      {value && (
        <button
          type="button"
          className={`${BUTTON} mt-2`}
          disabled={disabled}
          onClick={() => onChange('')}
        >
          Clear baseline report
        </button>
      )}
    </details>
  )
}
