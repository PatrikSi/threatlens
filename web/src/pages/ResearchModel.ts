import type {
  ResearchBudget,
  ResearchCapabilities,
  ResearchRun,
  ResearchRunRequest,
  ResearchRunStatusView,
  ResearchScope,
} from '../types/research'

export interface ResearchDraft {
  question: string
  query: string
  feedIds: string
  itemIds: string
  since: string
  until: string
  maxSteps: string
  maxSources: string
  maxTokens: string
  maxElapsedSeconds: string
  externalToolIds: string[]
  baselineReportId: string
}

export const RESEARCH_BUDGET_FIELDS = [
  { field: 'maxSteps', key: 'max_steps', label: 'Planner steps', min: 1 },
  { field: 'maxSources', key: 'max_sources', label: 'Evidence sources', min: 1 },
  { field: 'maxTokens', key: 'max_tokens', label: 'Token budget', min: 1024 },
  {
    field: 'maxElapsedSeconds',
    key: 'max_elapsed_seconds',
    label: 'Time budget (seconds)',
    min: 30,
  },
] as const

export function newResearchDraft(limits?: ResearchBudget): ResearchDraft {
  return {
    question: '',
    query: '',
    feedIds: '',
    itemIds: '',
    since: '',
    until: '',
    externalToolIds: [],
    baselineReportId: '',
    maxSteps: String(Math.min(6, limits?.max_steps ?? 12)),
    maxSources: String(Math.min(15, limits?.max_sources ?? 30)),
    maxTokens: String(Math.min(16000, limits?.max_tokens ?? 32000)),
    maxElapsedSeconds: String(Math.min(180, limits?.max_elapsed_seconds ?? 600)),
  }
}

export function researchDraftFromRun(run: ResearchRun): ResearchDraft {
  const scope = run.scope ?? {}
  return {
    question: run.question,
    query: scope.q ?? '',
    feedIds: (scope.feed_ids ?? []).join(', '),
    itemIds: (scope.item_ids ?? []).join(', '),
    since: scope.since ?? '',
    until: scope.until ?? '',
    externalToolIds: [],
    baselineReportId: run.baseline_report_id ?? '',
    maxSteps: String(run.budget.max_steps),
    maxSources: String(run.budget.max_sources),
    maxTokens: String(run.budget.max_tokens),
    maxElapsedSeconds: String(run.budget.max_elapsed_seconds),
  }
}

function parseIds(value: string) {
  return Array.from(
    new Set(
      value
        .split(',')
        .map((entry) => entry.trim())
        .filter(Boolean),
    ),
  )
}

function parseBoundary(value: string, label: string, errors: string[]) {
  if (!value.trim()) return undefined
  const normalized = value.trim()
  const date = new Date(normalized)
  const dateOnly = /^\d{4}-\d{2}-\d{2}$/.test(normalized)
  const zonedTimestamp =
    /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})$/i.test(
      normalized,
    )
  const calendarDay = new Date(normalized.slice(0, 10))
  const validCalendarDay =
    !Number.isNaN(calendarDay.getTime()) &&
    calendarDay.toISOString().slice(0, 10) === normalized.slice(0, 10)
  if ((!dateOnly && !zonedTimestamp) || !validCalendarDay || Number.isNaN(date.getTime())) {
    errors.push(`${label} must be a valid date or ISO timestamp with a timezone.`)
    return undefined
  }
  return date.toISOString()
}

export function validateResearchDraft(
  draft: ResearchDraft,
  capabilities: ResearchCapabilities | undefined,
  revision: number,
) {
  const errors: string[] = []
  if (!draft.question.trim()) errors.push('Enter a research question.')
  if (draft.question.trim().length > 6000)
    errors.push('The research question must contain at most 6,000 characters.')
  if (draft.question.includes('\0'))
    errors.push('The research question cannot contain NUL characters.')
  const budget = {} as ResearchBudget
  for (const { field, key, label, min } of RESEARCH_BUDGET_FIELDS) {
    const number = Number(draft[field])
    const max = capabilities?.limits[key] ?? min
    if (!draft[field].trim() || !Number.isSafeInteger(number) || number < min || number > max) {
      errors.push(
        `${label} must be a whole number between ${min.toLocaleString()} and ${max.toLocaleString()}.`,
      )
    }
    budget[key] = number
  }
  if (draft.query.length > 200)
    errors.push('The source search must contain at most 200 characters.')
  const since = parseBoundary(draft.since, 'From', errors)
  const until = parseBoundary(draft.until, 'Until', errors)
  if (since && until && since >= until) errors.push('From must be earlier than Until.')
  const feedIds = parseIds(draft.feedIds)
  const itemIds = parseIds(draft.itemIds)
  if (feedIds.length > 50 || itemIds.length > 30)
    errors.push('Select at most 50 feed IDs and 30 article IDs.')
  if (itemIds.length > budget.max_sources)
    errors.push('Explicit article IDs cannot exceed the run’s source budget.')
  const uuid = /^[a-f\d]{8}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{12}$/i
  if (feedIds.some((id) => !uuid.test(id)) || itemIds.some((id) => !uuid.test(id)))
    errors.push('Feed and article IDs must be valid UUIDs.')
  if (draft.baselineReportId.trim() && !uuid.test(draft.baselineReportId.trim()))
    errors.push('The baseline report ID must be a valid UUID.')
  const allowedExternal = new Set(
    capabilities?.tools.filter((tool) => tool.external).map((tool) => tool.id),
  )
  if (draft.externalToolIds.some((id) => !allowedExternal.has(id)))
    errors.push('An external tool is no longer approved. Clear it or refresh available tools.')
  if (draft.externalToolIds.length > 8) errors.push('Select at most eight approved external tools.')
  const scope: ResearchScope = {
    ...(draft.query.trim() ? { q: draft.query.trim() } : {}),
    ...(feedIds.length ? { feed_ids: feedIds } : {}),
    ...(itemIds.length ? { item_ids: itemIds } : {}),
    ...(since ? { since } : {}),
    ...(until ? { until } : {}),
  }
  const request: ResearchRunRequest = {
    question: draft.question.trim(),
    expected_revision: revision,
    scope,
    budget,
    external_tool_ids: [...draft.externalToolIds],
    ...(draft.baselineReportId.trim() ? { baseline_report_id: draft.baselineReportId.trim() } : {}),
  }
  return { errors, request: errors.length ? null : request }
}

export function researchIsActive(run: Pick<ResearchRunStatusView, 'status'> | undefined) {
  return run?.status === 'queued' || run?.status === 'running'
}

export function researchStatusLabel(status: string) {
  return status.replaceAll('_', ' ').replace(/^./, (character) => character.toUpperCase())
}

export function researchScopeDescription(scope: ResearchScope | undefined) {
  if (!scope) return 'Scope was not included in the saved run response.'
  return [
    scope.q ? `Search: ${scope.q}` : 'All accessible matching sources',
    scope.feed_ids?.length ? `${scope.feed_ids.length} selected feeds` : '',
    scope.item_ids?.length ? `${scope.item_ids.length} selected articles` : '',
    scope.since ? `From ${scope.since}` : '',
    scope.until ? `Until ${scope.until}` : '',
  ]
    .filter(Boolean)
    .join(' · ')
}
