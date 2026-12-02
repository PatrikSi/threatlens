import { useQuery } from '@tanstack/react-query'

import { apiFetch } from '../api/client'
import { useQueryAccessScope } from '../hooks/useQueryAccessScope'
import type { ResearchRunStatusView } from '../types/research'
import { researchIsActive } from './ResearchModel'

export function useResearchStopStatus(
  sessionId: string | undefined,
  runId: string | null,
  fullReadUnavailable: boolean,
) {
  const access = useQueryAccessScope(['research', 'run-status', runId ?? ''])
  const query = useQuery({
    queryKey: ['research', 'run-status', runId],
    ...access.queryOptions(({ signal }) =>
      apiFetch<ResearchRunStatusView>(`/research/runs/${encodeURIComponent(runId ?? '')}/status`, {
        signal,
      }),
    ),
    enabled: Boolean(sessionId && runId && fullReadUnavailable),
    refetchInterval: (query) => {
      const saved = access.currentData(query.state.data)
      return saved && ['queued', 'running'].includes(saved.status) ? 2500 : false
    },
  })
  const data =
    query.data && query.data.session_id === sessionId && query.data.id === runId
      ? query.data
      : undefined
  return {
    query,
    data,
    active: researchIsActive(data),
    current: () => (!query.isError && !access.denied ? data : undefined),
  }
}
