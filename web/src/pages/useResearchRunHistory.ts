import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'

import { apiFetch } from '../api/client'
import type { useQueryAccessScope } from '../hooks/useQueryAccessScope'
import type { ResearchRunSummary, ResearchSessionDetail } from '../types/research'

type HistoryCache = { generation: number; runs: ResearchRunSummary[]; tailCursor?: string | null }

export function mergeResearchRuns(...pages: ResearchRunSummary[][]) {
  const saved = new Map<string, ResearchRunSummary>()
  for (const page of pages)
    for (const run of page) {
      const previous = saved.get(run.id)
      if (!previous || run.revision >= previous.revision) saved.set(run.id, run)
    }
  return [...saved.values()].sort((a, b) => b.created_at.localeCompare(a.created_at))
}

/** History retains summaries; evidence is read only through the selected run. */
export function researchSessionSummary(value: ResearchSessionDetail): ResearchSessionDetail {
  return {
    ...value,
    runs: value.runs.map(
      ({
        id,
        session_id,
        revision,
        status,
        question,
        created_at,
        updated_at,
        cancel_requested,
      }) => ({
        id,
        session_id,
        revision,
        status,
        question,
        created_at,
        updated_at,
        cancel_requested,
      }),
    ),
  }
}

export function useResearchRunHistory(
  sessionId: string | undefined,
  session: ResearchSessionDetail | undefined,
  access: ReturnType<typeof useQueryAccessScope>,
) {
  const [cache, setCache] = useState<HistoryCache>({ generation: -1, runs: [] })
  const [cursor, setCursor] = useState<string | null>(null)
  const query = useQuery({
    queryKey: ['research', 'session', sessionId, 'older', cursor],
    ...access.queryOptions(({ signal }) =>
      apiFetch<ResearchSessionDetail>(
        `/research/sessions/${encodeURIComponent(sessionId ?? '')}?run_cursor=${encodeURIComponent(cursor ?? '')}&run_limit=10`,
        { signal },
      ).then(researchSessionSummary),
    ),
    enabled: Boolean(session && cursor && !access.denied),
    gcTime: 0,
  })
  useEffect(() => {
    setCursor(null)
    setCache({ generation: access.generation, runs: [] })
  }, [access.generation])
  useEffect(() => {
    if (!session) return
    setCache((current) => ({
      generation: access.generation,
      runs: mergeResearchRuns(
        current.generation === access.generation ? current.runs : [],
        session.runs,
      ),
      ...(current.generation === access.generation ? { tailCursor: current.tailCursor } : {}),
    }))
  }, [session, access.generation])
  useEffect(() => {
    if (!query.data || query.data.id !== sessionId || access.denied) return
    const older = query.data
    setCache((current) => ({
      generation: access.generation,
      runs: mergeResearchRuns(
        current.generation === access.generation ? current.runs : [],
        older.runs,
      ),
      tailCursor: older.next_run_cursor ?? null,
    }))
  }, [query.data, sessionId, access.denied, access.generation])
  const retained = session && cache.generation === access.generation ? cache.runs : []
  const nextCursor =
    cache.generation === access.generation && cache.tailCursor !== undefined
      ? cache.tailCursor
      : session?.next_run_cursor
  return {
    query,
    history: mergeResearchRuns(session?.runs ?? [], retained),
    nextCursor,
    loadOlder: () => {
      if (nextCursor && !query.isFetching) setCursor(nextCursor)
    },
  }
}
