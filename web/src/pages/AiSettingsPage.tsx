import {
  type Dispatch,
  type SetStateAction,
  useDeferredValue,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useLocation } from 'react-router-dom'

import { apiFetch } from '../api/client'
import { resolveApiErrorMessage } from '../api/errors'
import { accessibleQueryData } from '../api/queryData'
import { SettingsPageHeader } from '../components/SettingsPageHeader'
import { useCurrentUser } from '../hooks/useCurrentUser'
import { useQueryAccessScope } from '../hooks/useQueryAccessScope'
import { useUnsavedChangesWarning } from '../hooks/useUnsavedChangesWarning'
import { useAiProviderConnections } from './useAiProviderConnections'
import {
  AIReprocessQueueRequest,
  resolveAiReprocessQueueState,
  toApiDateTime,
} from './aiReprocessQueueState'
import {
  AISettingsDraft,
  createDraftFromSettings,
  createRequestFromDraft,
  DEFAULT_DRAFT,
  getFirstAISettingsDraftValidationError,
  validateAISettingsDraft,
} from './aiSettingsDraft'
import { resolveVisibleRunSelection } from './aiRunSelection'
import { type RunFilters } from './AiSettingsActivityTab'
import {
  AiSettingsPageView,
  type AiActivityTabProps,
  type AiConfigurationTabProps,
  type AiSettingsNotice,
  type AiTab,
} from './AiSettingsPageView'
import {
  deriveActiveTaskStatus,
  deriveAiQueryEnablement,
  deriveAiSettingsAvailability,
  deriveConfigurationSaveBlockedReason,
  deriveConnectionTestBlockedReason,
  getAiReadiness,
  getDailyBriefId,
  isCandidateItemSearchReady,
  isReprocessScopeDirty,
  validateDailyBriefReprocessDays,
} from './aiSettingsPageState'
import {
  AI_RUN_PAGE_SIZE,
  canCancelRun,
  formatRunTaskLabel,
  formatStatusLabel,
  invalidateAiQueries,
  markAiQueriesStale,
  parseTimestamp,
} from './aiSettingsUtils'
import {
  AIAuditEntryResponse,
  AIDailyBriefBackfillResponse,
  AIDailyBriefSourceItemResponse,
  AILiveStatusResponse,
  AIReprocessResponse,
  AISettings,
  AISettingsUpdateRequest,
  AITaskRunDetailResponse,
  AITaskRunListResponse,
  AITaskRunResponse,
  AITestConnectionResponse,
  Feed,
  ItemListEntry,
  ItemListResponse,
} from '../types/api'

const AI_QUERY_STALE_MS = 15_000
const AI_REFERENCE_STALE_MS = 60_000
const AI_CONNECTION_TEST_TIMEOUT_MS = 45_000
const CONNECTION_TEST_BLOCKING_TASK_TYPES = new Set(['item_enrichment', 'team_assessment', 'daily_brief', 'report', 'research', 'reprocess'])
const DEFAULT_RUN_FILTERS: RunFilters = {
  taskType: '',
  status: '',
  triggerSource: '',
  onlyFailures: false,
}
const DEFAULT_REPROCESS_DAYS = '7'
const DEFAULT_REPROCESS_LIMIT = '100'
const DEFAULT_DAILY_BRIEF_REPROCESS_DAYS = '1'
const INVALID_RUN_LINK_MESSAGE = 'This AI run link is invalid. Choose a run from Jobs instead.'

type RunsQueryArgs = {
  days: number
  selectedModel: string
  runPage: number
  runFilters: RunFilters
}

function buildRunsPath({ days, selectedModel, runPage, runFilters }: RunsQueryArgs) {
  const params = new URLSearchParams()
  params.set('limit', String(AI_RUN_PAGE_SIZE))
  params.set('offset', String(runPage * AI_RUN_PAGE_SIZE))
  params.set('days', String(days))
  if (selectedModel !== 'all') {
    params.set('model', selectedModel)
  }
  if (runFilters.taskType) {
    params.set('task_type', runFilters.taskType)
  }
  if (runFilters.status) {
    params.set('status', runFilters.status)
  }
  if (runFilters.triggerSource) {
    params.set('trigger_source', runFilters.triggerSource)
  }
  if (runFilters.onlyFailures) {
    params.set('only_failures', 'true')
  }
  return `/ai/ops/runs?${params.toString()}`
}

function buildRunsQueryKey({ days, selectedModel, runPage, runFilters }: RunsQueryArgs) {
  return ['ai', 'ops', 'runs', days, selectedModel, runPage, runFilters] as const
}

function isConnectionTestBlockingRun(run: AITaskRunResponse) {
  return CONNECTION_TEST_BLOCKING_TASK_TYPES.has(run.task_type)
}

function reprocessSourceReadState(ids: readonly string[], feeds: readonly Feed[] | undefined, currentGeneration: boolean, readFailed: boolean) {
  const retired = ids.length > 0 && (!currentGeneration || Boolean(feeds && ids.some((id) => !feeds.some((feed) => feed.id === id))))
  const blockingReason = retired
    ? 'Selected sources changed or are no longer readable. Reset the reprocess scope before queueing.'
    : ids.length > 0 && readFailed ? 'Refresh the selected source context before queueing.' : null
  return { retired, blockingReason }
}

function reprocessArticleReadState(selectedCount: number, currentGeneration: boolean, denied: boolean, resetAfterLoss: boolean, readFailed: boolean) {
  const retired = selectedCount > 0 && !currentGeneration
  const blockingReason = retired || denied && !resetAfterLoss
    ? 'Article access changed. Reset the reprocess scope and review its targets before queueing.'
    : selectedCount > 0 && readFailed ? 'Refresh the selected article context before queueing.' : null
  return { retired, blockingReason }
}

export function AiSettingsPage() {
  const queryClient = useQueryClient()
  const location = useLocation()
  const linkedRun = new URLSearchParams(location.search).get('run')
  const linkedRunId = linkedRun && /^[\da-f]{8}-[\da-f]{4}-[\da-f]{4}-[\da-f]{4}-[\da-f]{12}$/i.test(linkedRun)
    ? linkedRun.toLowerCase() : null
  const previousLinkedRun = useRef<string | null>(null)
  const currentUserQuery = useCurrentUser()
  const [activeTab, setActiveTab] = useState<AiTab>(linkedRunId ? 'activity' : 'overview')
  const [days, setDays] = useState(30)
  const [draft, setDraftState] = useState<AISettingsDraft>(DEFAULT_DRAFT)
  const [draftDirty, setDraftDirty] = useState(false)
  const [notice, setNotice] = useState<AiSettingsNotice | null>(null)
  const [testResult, setTestResult] = useState<AITestConnectionResponse | null>(null)
  const [dailyBriefReprocessDays, setDailyBriefReprocessDays] = useState(DEFAULT_DAILY_BRIEF_REPROCESS_DAYS)
  const [reprocessDays, setReprocessDays] = useState(DEFAULT_REPROCESS_DAYS)
  const [reprocessLimit, setReprocessLimit] = useState(DEFAULT_REPROCESS_LIMIT)
  const [reprocessStartTime, setReprocessStartTime] = useState('')
  const [reprocessEndTime, setReprocessEndTime] = useState('')
  const [reprocessFeedIds, setReprocessFeedIds] = useState<string[]>([])
  const [selectedFeedGeneration, setSelectedFeedGeneration] = useState(0)
  const [reprocessItemSearch, setReprocessItemSearch] = useState('')
  const [selectedReprocessItems, setSelectedReprocessItems] = useState<ItemListEntry[]>([])
  const [selectedItemGeneration, setSelectedItemGeneration] = useState(0)
  const [resetItemGeneration, setResetItemGeneration] = useState(0)
  const [queuedReprocessScopeFingerprint, setQueuedReprocessScopeFingerprint] = useState<string | null>(null)
  const [pendingReprocessScopeClear, setPendingReprocessScopeClear] = useState(false)
  const [cancelingRunId, setCancelingRunId] = useState<string | null>(null)
  const [pendingCancelRun, setPendingCancelRun] = useState<AITaskRunResponse | null>(null)
  const [selectedModel, setSelectedModel] = useState('all')
  const [runPage, setRunPage] = useState(0)
  const [runFilters, setRunFilters] = useState<RunFilters>(DEFAULT_RUN_FILTERS)
  const [selectedRunId, setSelectedRunId] = useState<string | null>(linkedRunId)
  const [pinnedRunId, setPinnedRunId] = useState<string | null>(linkedRunId)
  const [pendingRunNavigation, setPendingRunNavigation] = useState<string | null>(null)
  const [settledActiveTab, setSettledActiveTab] = useState<AiTab>('overview')
  const activityTabRef = useRef<HTMLElement | null>(null)
  const selectedRunSectionRef = useRef<HTMLDivElement | null>(null)
  const providerConnections = useAiProviderConnections(Boolean(currentUserQuery.data?.features.ai_enabled) && activeTab === 'configuration')

  useEffect(() => {
    // A location change also handles repeated links to the same run and browser
    // Back. Local tab changes keep the mounted configuration draft intact.
    if (linkedRunId) {
      setSelectedModel('all')
      setRunFilters(DEFAULT_RUN_FILTERS)
      setRunPage(0)
      setPinnedRunId(linkedRunId)
      setSelectedRunId(linkedRunId)
      setPendingRunNavigation(linkedRunId)
      setActiveTab('activity')
    } else if (previousLinkedRun.current) {
      setPinnedRunId(null)
      setSelectedRunId(null)
      setActiveTab('overview')
    }
    if (linkedRun && !linkedRunId) {
      setNotice({ tone: 'error', message: INVALID_RUN_LINK_MESSAGE })
    } else {
      setNotice((current) => current?.message === INVALID_RUN_LINK_MESSAGE ? null : current)
    }
    previousLinkedRun.current = linkedRunId
  }, [linkedRun, linkedRunId, location.key])

  const setDraft: Dispatch<SetStateAction<AISettingsDraft>> = (value) => {
    setDraftDirty(true)
    setTestResult(null)
    setDraftState(value)
  }
  const reprocessScopeFingerprint = useMemo(
    () =>
      JSON.stringify({
        days: reprocessDays.trim(),
        limit: reprocessLimit.trim(),
        startTime: reprocessStartTime.trim(),
        endTime: reprocessEndTime.trim(),
        feedIds: [...reprocessFeedIds].sort(),
        selectedItemIds: selectedReprocessItems.map((item) => item.id).sort(),
        itemSearch: reprocessItemSearch.trim(),
      }),
    [reprocessDays, reprocessEndTime, reprocessFeedIds, reprocessItemSearch, reprocessLimit, reprocessStartTime, selectedReprocessItems],
  )
  const rawReprocessScopeDirty = useMemo(
    () =>
      reprocessDays.trim() !== DEFAULT_REPROCESS_DAYS ||
      reprocessLimit.trim() !== DEFAULT_REPROCESS_LIMIT ||
      reprocessStartTime.trim() !== '' ||
      reprocessEndTime.trim() !== '' ||
      reprocessFeedIds.length > 0 ||
      selectedReprocessItems.length > 0 ||
      reprocessItemSearch.trim() !== '',
    [reprocessDays, reprocessEndTime, reprocessFeedIds, reprocessItemSearch, reprocessLimit, reprocessStartTime, selectedReprocessItems],
  )
  const reprocessScopeDirty = isReprocessScopeDirty(
    rawReprocessScopeDirty,
    queuedReprocessScopeFingerprint,
    reprocessScopeFingerprint,
  )
  const unsavedAiSettingsMessage = useMemo(() => {
    if (providerConnections.dirty) {
      return 'You have unsaved AI provider, assignment or settings changes. Leave without saving your work?'
    }
    if (draftDirty && reprocessScopeDirty) {
      return 'You have unsaved AI settings changes and a reprocess scope in progress. Leave without saving or queueing that work?'
    }
    if (draftDirty) {
      return 'You have unsaved AI settings changes. Leave without saving?'
    }
    return 'You have a reprocess scope in progress. Leave without queueing or clearing it?'
  }, [draftDirty, providerConnections.dirty, reprocessScopeDirty])
  const confirmDiscardUnsavedAiSettingsChanges = useUnsavedChangesWarning(
    draftDirty || providerConnections.dirty || reprocessScopeDirty,
    unsavedAiSettingsMessage,
    { ignoreSearchChanges: true },
  )

  const queryEnablement = deriveAiQueryEnablement(currentUserQuery.data, activeTab, settledActiveTab)
  const aiEnabled = queryEnablement.aiEnabled
  const activityQueriesEnabled = queryEnablement.activity
  const configurationQueriesEnabled = queryEnablement.configuration
  const workloadQueriesEnabled = queryEnablement.workload
  const deferredItemSearch = useDeferredValue(reprocessItemSearch.trim())

  useEffect(() => {
    setSettledActiveTab(activeTab)
  }, [activeTab])

  const settingsAccess = useQueryAccessScope(['ai', 'settings'])
  const runsAccess = useQueryAccessScope(['ai', 'ops', 'runs'])
  // Prefetch uses the current scope without restarting for every render.
  const runsAccessRef = useRef(runsAccess)
  runsAccessRef.current = runsAccess
  const liveAccess = useQueryAccessScope(['ai', 'ops', 'live'])
  const detailAccess = useQueryAccessScope(['ai', 'ops', 'run', selectedRunId ?? ''])
  const promptHistoryAccess = useQueryAccessScope(['ai', 'ops', 'prompt-history'])
  const manualActionsAccess = useQueryAccessScope(['ai', 'ops', 'manual-actions'])
  const settingsQuery = useQuery({
    queryKey: ['ai', 'settings'],
    ...settingsAccess.queryOptions(({ signal }) => apiFetch<AISettings>('/ai/settings', { signal }), AI_REFERENCE_STALE_MS),
    enabled: aiEnabled,
  })
  const draftValidation = useMemo(() => validateAISettingsDraft(draft), [draft])
  const draftValidationError = getFirstAISettingsDraftValidationError(draftValidation)
  const settingsAvailability = deriveAiSettingsAvailability({
    aiEnabled,
    settings: settingsQuery.data,
    isLoading: settingsQuery.isLoading,
    isError: settingsQuery.isError,
    draftDirty,
    draftValidationError,
  })
  const settingsReadyToSave = settingsAvailability.readyToSave
  const settingsSaveBlockedReason = settingsAvailability.saveBlockedReason
  const queueWorkBlockedReason = providerConnections.dirty
    ? 'Save or discard your provider and assignment changes before queueing AI work.'
    : settingsAvailability.queueWorkBlockedReason
  const dailyBriefProviderBlockedReason = settingsQuery.data?.effective_feature_configured?.daily_brief === false
    ? 'The daily brief provider is unavailable. Check its assignment, enabled state and credentials in Configuration.' : null
  const itemProviderBlockedReason = settingsQuery.data?.effective_feature_configured?.item_enrichment === false
    ? 'The article enrichment provider is unavailable. Check its assignment, enabled state and credentials in Configuration.' : null

  const liveStatusQuery = useQuery({
    queryKey: ['ai', 'ops', 'live'],
    ...liveAccess.queryOptions(({ signal }) => apiFetch<AILiveStatusResponse>('/ai/ops/live', { signal }), 2500),
    enabled: workloadQueriesEnabled,
    refetchInterval: 5000,
  })

  const queuedRunsQuery = useQuery({
    queryKey: ['ai', 'ops', 'runs', 'queued-top'],
    ...runsAccess.queryOptions(({ signal }) => apiFetch<AITaskRunListResponse>('/ai/ops/runs?status=queued&limit=10&days=30', { signal }), 2500),
    enabled: workloadQueriesEnabled,
    refetchInterval: 5000,
  })

  const runningRunsQuery = useQuery({
    queryKey: ['ai', 'ops', 'runs', 'running-top'],
    ...runsAccess.queryOptions(({ signal }) => apiFetch<AITaskRunListResponse>('/ai/ops/runs?status=running&limit=10&days=30', { signal }), 2500),
    enabled: workloadQueriesEnabled,
    refetchInterval: 5000,
  })

  const feedsAccess = useQueryAccessScope(['feeds'])
  const feedsQuery = useQuery({
    queryKey: ['feeds', 'ai-reprocess'],
    ...feedsAccess.queryOptions(({ signal }) => apiFetch<Feed[]>('/feeds', { signal }), AI_REFERENCE_STALE_MS),
    enabled: activityQueriesEnabled,
  })
  const { retired: retiredFeedSelection, blockingReason: feedScopeBlockedReason } = reprocessSourceReadState(
    reprocessFeedIds, feedsQuery.data,
    Boolean(feedsAccess.currentData({ generation: selectedFeedGeneration, value: true })), feedsQuery.isError,
  )
  function currentFeedRead() {
    const key = ['feeds', 'ai-reprocess']
    return queryClient.getQueryState(key)?.status === 'error' ? undefined
      : feedsAccess.currentData<Feed[]>(queryClient.getQueryData(key))
  }
  const selectReprocessFeeds: Dispatch<SetStateAction<string[]>> = (value) => {
    const feeds = currentFeedRead()
    if (!feeds || retiredFeedSelection) return
    const next = typeof value === 'function' ? value(reprocessFeedIds) : value
    if (next.some((id) => !feeds.some((feed) => feed.id === id))) return
    setSelectedFeedGeneration(feedsAccess.captureResult()(true).generation)
    setReprocessFeedIds(next)
  }

  const candidateItemsReady = isCandidateItemSearchReady(
    deferredItemSearch,
    reprocessFeedIds.length,
    reprocessStartTime,
    reprocessEndTime,
  )

  const candidateItemsPath = useMemo(() => {
    const params = new URLSearchParams()
    params.set('page', '1')
    params.set('page_size', '12')
    params.set('sort', 'published_at_desc')
    params.set('has_article', 'true')
    params.set('date_basis', 'published_at_or_first_seen_at')
    if (deferredItemSearch) {
      params.set('q', deferredItemSearch)
    }
    if (reprocessFeedIds.length) {
      params.set('feed_ids', reprocessFeedIds.join(','))
    }
    const startTime = toApiDateTime(reprocessStartTime)
    const endTime = toApiDateTime(reprocessEndTime)
    if (startTime) {
      params.set('since', startTime)
    }
    if (endTime) {
      params.set('until', endTime)
    }
    return `/items?${params.toString()}`
  }, [deferredItemSearch, reprocessEndTime, reprocessFeedIds, reprocessStartTime])

  const candidateAccess = useQueryAccessScope(['ai', 'reprocess-items'])
  const candidateKey = ['ai', 'reprocess-items', deferredItemSearch, reprocessFeedIds, reprocessStartTime, reprocessEndTime]
  const candidateItemsQuery = useQuery({
    queryKey: candidateKey,
    ...candidateAccess.queryOptions(({ signal }) => apiFetch<ItemListResponse>(candidateItemsPath, { signal }), AI_QUERY_STALE_MS),
    enabled: Boolean(activityQueriesEnabled && candidateItemsReady),
  })
  const { retired: retiredItemSelection, blockingReason: candidateScopeBlockedReason } = reprocessArticleReadState(
    selectedReprocessItems.length, Boolean(candidateAccess.currentData({ generation: selectedItemGeneration, value: true })),
    candidateAccess.denied, resetItemGeneration === candidateAccess.generation, candidateItemsQuery.isError,
  )
  function currentCandidateRead() {
    return queryClient.getQueryState(candidateKey)?.status === 'error' ? undefined
      : candidateAccess.currentData<ItemListResponse>(queryClient.getQueryData(candidateKey))
  }

  const promptHistoryQuery = useQuery({
    queryKey: ['ai', 'ops', 'prompt-history'],
    ...promptHistoryAccess.queryOptions(({ signal }) => apiFetch<AIAuditEntryResponse[]>('/ai/ops/prompt-history?limit=12', { signal }), AI_REFERENCE_STALE_MS),
    enabled: configurationQueriesEnabled,
  })

  const manualActionsQuery = useQuery({
    queryKey: ['ai', 'ops', 'manual-actions'],
    ...manualActionsAccess.queryOptions(({ signal }) => apiFetch<AIAuditEntryResponse[]>('/ai/ops/manual-actions?limit=12', { signal }), AI_REFERENCE_STALE_MS),
    enabled: configurationQueriesEnabled,
  })

  const runsPath = useMemo(
    () => buildRunsPath({ days, selectedModel, runPage, runFilters }),
    [days, runFilters, runPage, selectedModel],
  )
  const runsQueryKey = useMemo(
    () => buildRunsQueryKey({ days, selectedModel, runPage, runFilters }),
    [days, runFilters, runPage, selectedModel],
  )

  const runsQuery = useQuery({
    queryKey: runsQueryKey,
    ...runsAccess.queryOptions(({ signal }) => apiFetch<AITaskRunListResponse>(runsPath, { signal }), 5000),
    enabled: activityQueriesEnabled,
    refetchInterval: 10000,
    placeholderData: (previous) => runsAccess.currentData(previous) === undefined ? undefined : previous,
  })

  const runDetailQuery = useQuery({
    queryKey: ['ai', 'ops', 'run', selectedRunId],
    ...detailAccess.queryOptions(({ signal }) => apiFetch<AITaskRunDetailResponse>(`/ai/ops/runs/${selectedRunId}`, { signal }), 5000),
    enabled: Boolean(activityQueriesEnabled && selectedRunId),
    refetchInterval: 10000,
  })

  const selectedDailyBriefId = getDailyBriefId(runDetailQuery.data)
  const briefSourcesAccess = useQueryAccessScope(['ai', 'daily-brief-sources', selectedDailyBriefId ?? ''])
  const briefSourcesQuery = useQuery({
    // Parent recovery requires a fresh dependent read, even for the same brief.
    queryKey: ['ai', 'daily-brief-sources', selectedDailyBriefId, selectedRunId, detailAccess.generation],
    ...briefSourcesAccess.queryOptions(({ signal }) =>
      apiFetch<AIDailyBriefSourceItemResponse[]>(
        `/ai/daily-briefs/${selectedDailyBriefId}/sources?limit=50`,
        { signal },
      ), AI_QUERY_STALE_MS),
    enabled: Boolean(activityQueriesEnabled && selectedDailyBriefId),
  })

  useEffect(() => {
    if (!settingsQuery.data || draftDirty) {
      return
    }
    setDraftState(createDraftFromSettings(settingsQuery.data))
  }, [draftDirty, settingsQuery.data])

  useEffect(() => {
    if (!runsQuery.data || runsQuery.isPlaceholderData) {
      return
    }
    if (pinnedRunId && selectedRunId === pinnedRunId) {
      return
    }
    const nextSelectedRunId = resolveVisibleRunSelection(runsQuery.data?.items, selectedRunId)
    if (nextSelectedRunId !== selectedRunId) {
      setSelectedRunId(nextSelectedRunId)
    }
  }, [pinnedRunId, runsQuery.data, runsQuery.isPlaceholderData, selectedRunId])

  useEffect(() => {
    if (!activityQueriesEnabled || !runsQuery.data || runsQuery.isPlaceholderData) {
      return
    }
    const totalPages = Math.max(1, Math.ceil(runsQuery.data.total / AI_RUN_PAGE_SIZE))
    const pagesToPrefetch = [runPage + 1, runPage - 1].filter((page) => page >= 0 && page < totalPages)
    pagesToPrefetch.forEach((page) => {
      const prefetchArgs = { days, selectedModel, runPage: page, runFilters }
      void queryClient.prefetchQuery({
        queryKey: buildRunsQueryKey(prefetchArgs),
        ...runsAccessRef.current.queryOptions(({ signal }) => apiFetch<AITaskRunListResponse>(buildRunsPath(prefetchArgs), { signal }), 5000),
      })
    })
  }, [
    activityQueriesEnabled,
    days,
    queryClient,
    runFilters,
    runPage,
    runsQuery.data,
    runsQuery.isPlaceholderData,
    selectedModel,
  ])

  const showActionError = (error: unknown, fallback: string) => {
    setNotice({ tone: 'error', message: resolveApiErrorMessage(error, fallback) })
  }

  const saveMutation = useMutation({
    mutationKey: ['ai', 'settings', 'save'],
    mutationFn: (payload: AISettingsUpdateRequest) => {
      const capture = settingsAccess.captureResult()
      return apiFetch<AISettings>('/ai/settings', {
        method: 'PUT',
        body: JSON.stringify(payload),
      }).then(capture)
    },
    onSuccess: (result) => {
      const saved = settingsAccess.currentData(result)
      if (!saved) {
        void queryClient.invalidateQueries({ queryKey: ['ai', 'settings'] })
        return
      }
      queryClient.setQueryData(['ai', 'settings'], result)
      setDraftState(createDraftFromSettings(saved))
      setDraftDirty(false)
      setNotice({ tone: 'success', message: 'AI settings saved.' })
      setTestResult(null)
      invalidateAiQueries(queryClient)
      void queryClient.invalidateQueries({ queryKey: ['auth', 'me'] })
    },
    onError: (error) => {
      showActionError(error, 'Failed to save AI settings.')
    },
  })

  const testConnectionMutation = useMutation({
    mutationKey: ['ai', 'settings', 'test-connection'],
    mutationFn: () => {
      return apiFetch<AITestConnectionResponse>('/ai/test-connection', {
        method: 'POST',
        timeoutMs: AI_CONNECTION_TEST_TIMEOUT_MS,
      })
    },
    onSuccess: (result) => {
      setTestResult(result)
      setNotice({
        tone: result.success ? 'success' : 'error',
        message: result.success
          ? 'Saved AI connection test succeeded.'
          : result.skipped
            ? result.error ?? 'Saved AI connection test was paused because AI work is running or queued.'
            : 'Saved AI connection test failed.',
      })
      invalidateAiQueries(queryClient)
    },
    onError: (error) => {
      setTestResult(null)
      showActionError(error, 'Failed to test the saved AI connection.')
    },
  })

  const reprocessDailyBriefMutation = useMutation({
    mutationKey: ['ai', 'daily-brief', 'backfill'],
    mutationFn: (daysToReprocess: number) =>
      apiFetch<AIDailyBriefBackfillResponse>('/ai/daily-brief/backfill', {
        method: 'POST',
        body: JSON.stringify({ days: daysToReprocess }),
      }),
    onSuccess: (result) => {
      const rangeLabel = result.days === 1 ? 'today' : `the last ${result.days} days`
      setNotice({
        tone: 'success',
        message: `Queued daily brief reprocessing for ${rangeLabel} (${result.run_id ?? result.task_id}).`,
      })
      markAiQueriesStale(queryClient)
      void queryClient.invalidateQueries({ queryKey: ['auth', 'me'] })
    },
    onError: (error) => {
      showActionError(error, 'Failed to queue daily brief reprocessing.')
    },
  })

  const reprocessMutation = useMutation({
    mutationKey: ['ai', 'reprocess'],
    mutationFn: (payload: AIReprocessQueueRequest) => {
      if (payload.feed_ids.length && (!feedsAccess.currentData({ generation: selectedFeedGeneration, value: true })
        || !payload.feed_ids.every((id) => currentFeedRead()?.some((feed) => feed.id === id)))) {
        throw new Error('Refresh the selected source context before queueing.')
      }
      if (payload.item_ids?.length && (!currentCandidateRead() || !candidateAccess.currentData({ generation: selectedItemGeneration, value: true }))) {
        throw new Error('Refresh the selected article context before queueing.')
      }
      return apiFetch<AIReprocessResponse>('/ai/reprocess', {
        method: 'POST',
        body: JSON.stringify(payload),
      })
    },
    onMutate: () => reprocessScopeFingerprint,
    onSuccess: (result, _payload, submittedScope) => {
      if (submittedScope === reprocessScopeFingerprint) clearReprocessScope()
      else setQueuedReprocessScopeFingerprint(null)
      setNotice({ tone: 'success', message: `Queued AI reprocessing run ${result.run_id ?? result.task_id}.` })
      markAiQueriesStale(queryClient)
    },
    onError: (error) => {
      setQueuedReprocessScopeFingerprint(null)
      showActionError(error, 'Failed to queue AI reprocessing.')
    },
  })

  const cancelRunMutation = useMutation({
    mutationKey: ['ai', 'ops', 'runs', 'cancel'],
    mutationFn: (runId: string) =>
      apiFetch<AITaskRunResponse>(`/ai/ops/runs/${runId}/cancel`, {
        method: 'POST',
      }),
    onMutate: (runId) => {
      setCancelingRunId(runId)
    },
    onSuccess: (run) => {
      setNotice({
        tone: 'success',
        message: `${formatRunTaskLabel(run)} ${formatStatusLabel(run.status, run.reason).toLowerCase()}.`,
      })
      setPendingCancelRun(null)
      invalidateAiQueries(queryClient)
    },
    onError: (error) => {
      showActionError(error, 'Failed to cancel the AI task.')
    },
    onSettled: () => {
      setCancelingRunId(null)
    },
  })

  function currentCancelableRun(runId: string) {
    if (currentUserQuery.isError) return undefined
    if (selectedRunId === runId) {
      const run = !runDetailQuery.isError && !detailAccess.denied ? runDetailQuery.data?.run : undefined
      return run && canCancelRun(run) ? run : undefined
    }
    for (const query of [runningRunsQuery, queuedRunsQuery]) {
      if (query.isError || runsAccess.denied) continue
      const run = query.data?.items.find((entry) => entry.id === runId)
      if (run && canCancelRun(run)) return run
    }
    return undefined
  }

  useEffect(() => {
    if (runsAccess.denied || (detailAccess.denied && pendingCancelRun?.id === selectedRunId)) {
      setPendingCancelRun(null)
    }
  }, [runsAccess.denied, detailAccess.denied, pendingCancelRun?.id, selectedRunId])

  const requestRunCancellation = (run: AITaskRunResponse) => {
    if (!currentCancelableRun(run.id)) return
    setNotice(null)
    setPendingCancelRun(run)
  }

  const confirmRunCancellation = () => {
    if (!pendingCancelRun || !currentCancelableRun(pendingCancelRun.id)) {
      return
    }
    cancelRunMutation.mutate(pendingCancelRun.id)
  }

  const readiness = useMemo(() => getAiReadiness(settingsQuery.data), [settingsQuery.data])

  const modelOptions = useMemo(() => {
    const values = new Set<string>()
    if (settingsQuery.data?.model) {
      values.add(settingsQuery.data.model)
    }
    for (const run of runsQuery.data?.items ?? []) {
      if (run.model) {
        values.add(run.model)
      }
    }
    return ['all', ...Array.from(values)]
  }, [runsQuery.data?.items, settingsQuery.data?.model])

  const queuedRunsData = accessibleQueryData(queuedRunsQuery)
  const runningRunsData = accessibleQueryData(runningRunsQuery)
  const activeTopLevelRuns = useMemo(() => {
    const byId = new Map<string, AITaskRunResponse>()
    for (const run of [...(runningRunsData?.items ?? []), ...(queuedRunsData?.items ?? [])]) {
      if (run.parent_run_id || run.finished_at || (run.status !== 'queued' && run.status !== 'running')) {
        continue
      }
      byId.set(run.id, run)
    }
    return Array.from(byId.values()).sort((left, right) => {
      const leftRunning = left.status === 'running' ? 0 : 1
      const rightRunning = right.status === 'running' ? 0 : 1
      if (leftRunning !== rightRunning) {
        return leftRunning - rightRunning
      }
      return (parseTimestamp(right.updated_at)?.getTime() ?? 0) - (parseTimestamp(left.updated_at)?.getTime() ?? 0)
    })
  }, [queuedRunsData?.items, runningRunsData?.items])

  const connectionTestBlockingRuns = useMemo(
    () => activeTopLevelRuns.filter(isConnectionTestBlockingRun),
    [activeTopLevelRuns],
  )

  const candidateItems = useMemo(() => {
    const selectedIds = new Set(selectedReprocessItems.map((item) => item.id))
    return (candidateItemsQuery.data?.items ?? []).filter((item) => !selectedIds.has(item.id))
  }, [candidateItemsQuery.data?.items, selectedReprocessItems])

  const reprocessQueueState = useMemo(
    () =>
      resolveAiReprocessQueueState({
        days: reprocessDays,
        limit: reprocessLimit,
        startTime: reprocessStartTime,
        endTime: reprocessEndTime,
        feedIds: reprocessFeedIds,
        selectedItems: selectedReprocessItems,
        itemSearch: reprocessItemSearch,
      }),
    [
      reprocessDays,
      reprocessEndTime,
      reprocessFeedIds,
      reprocessItemSearch,
      reprocessLimit,
      reprocessStartTime,
      selectedReprocessItems,
    ],
  )
  const dailyBriefHistoryLimit = settingsQuery.data?.daily_brief_history_limit
  const dailyBriefReprocessValidation = useMemo(
    () => validateDailyBriefReprocessDays(dailyBriefReprocessDays, dailyBriefHistoryLimit),
    [dailyBriefHistoryLimit, dailyBriefReprocessDays],
  )

  const activeTaskStatus = deriveActiveTaskStatus(
    workloadQueriesEnabled,
    liveStatusQuery,
    queuedRunsQuery,
    runningRunsQuery,
  )
  const activeTasksLoading = activeTaskStatus.loading
  const activeTasksRefreshing = activeTaskStatus.refreshing
  const activeTasksErrorMessage = activeTaskStatus.errorMessage
  const configurationSaveBlockedReason = deriveConfigurationSaveBlockedReason(
    settingsSaveBlockedReason,
    testConnectionMutation.isPending,
    draftDirty,
  )
  const connectionTestBlockedReason = deriveConnectionTestBlockedReason(
    configurationQueriesEnabled,
    activeTasksLoading,
    connectionTestBlockingRuns.length,
  )

  function clearReprocessScope() {
    setQueuedReprocessScopeFingerprint(null)
    setReprocessDays(DEFAULT_REPROCESS_DAYS)
    setReprocessLimit(DEFAULT_REPROCESS_LIMIT)
    setReprocessStartTime('')
    setReprocessEndTime('')
    setReprocessFeedIds([])
    setReprocessItemSearch('')
    setSelectedReprocessItems([])
  }

  function requestClearReprocessScope() {
    if (!reprocessScopeDirty) {
      setResetItemGeneration(candidateAccess.captureResult()(true).generation)
      clearReprocessScope()
      return
    }
    setPendingReprocessScopeClear(true)
  }

  function confirmClearReprocessScope() {
    setPendingReprocessScopeClear(false)
    setResetItemGeneration(candidateAccess.captureResult()(true).generation)
    clearReprocessScope()
  }

  function openRunInHistory(runId: string) {
    setSelectedModel('all')
    setRunFilters(DEFAULT_RUN_FILTERS)
    setRunPage(0)
    setPinnedRunId(runId)
    setSelectedRunId(runId)
    setPendingRunNavigation(runId)
    setActiveTab('activity')
    // Selecting the run starts its scoped detail query. A separate raw prefetch
    // must not populate that key outside the run's current read generation.
  }

  useEffect(() => {
    if (activeTab !== 'activity' || !pendingRunNavigation) {
      return
    }
    const timer = window.setTimeout(() => {
      const target = selectedRunSectionRef.current ?? activityTabRef.current
      target?.scrollIntoView({ behavior: 'smooth', block: 'start' })
      setPendingRunNavigation(null)
    }, 90)
    return () => window.clearTimeout(timer)
  }, [activeTab, pendingRunNavigation])

  useEffect(() => {
    if (!reprocessScopeDirty) {
      setPendingReprocessScopeClear(false)
    }
  }, [reprocessScopeDirty])

  function queueDailyBrief() {
    const blockedReason = queueWorkBlockedReason ?? dailyBriefProviderBlockedReason ?? dailyBriefReprocessValidation
    if (blockedReason) {
      setNotice({ tone: 'error', message: blockedReason })
      return
    }
    setNotice(null)
    reprocessDailyBriefMutation.mutate(Number(dailyBriefReprocessDays.trim()))
  }

  function queueReprocess() {
    if (queueWorkBlockedReason || itemProviderBlockedReason || candidateScopeBlockedReason || feedScopeBlockedReason) {
      setNotice({ tone: 'error', message: queueWorkBlockedReason ?? itemProviderBlockedReason ?? candidateScopeBlockedReason ?? feedScopeBlockedReason! })
      return
    }
    if (!reprocessQueueState.payload) {
      setNotice({ tone: 'error', message: 'Fix the reprocess scope inputs before queueing the job.' })
      return
    }
    setNotice(null)
    setQueuedReprocessScopeFingerprint(reprocessScopeFingerprint)
    reprocessMutation.mutate(reprocessQueueState.payload)
  }

  function saveSettings() {
    if (configurationSaveBlockedReason) {
      setNotice({ tone: 'error', message: configurationSaveBlockedReason })
      return
    }
    setNotice(null)
    saveMutation.mutate(createRequestFromDraft(draft))
  }

  function testConnection() {
    if (connectionTestBlockedReason) {
      setNotice({ tone: 'error', message: connectionTestBlockedReason })
      return
    }
    setNotice(null)
    testConnectionMutation.mutate()
  }

  function getActivityProps(): AiActivityTabProps {
    return {
      days,
      setDays,
      selectedModel,
      setSelectedModel,
      modelOptions,
      onRefresh: () => invalidateAiQueries(queryClient),
      runs: activeTopLevelRuns,
      live: accessibleQueryData(liveStatusQuery),
      activeTasksLoading,
      activeTasksRefreshing,
      activeTasksErrorMessage,
      onOpenRun: openRunInHistory,
      onCancelRun: requestRunCancellation,
      cancellationUnavailable: (runId) => !currentCancelableRun(runId),
      cancelingRunId,
      dailyBriefEnabled: draft.daily_brief_enabled,
      dailyBriefDays: dailyBriefReprocessDays,
      setDailyBriefDays: setDailyBriefReprocessDays,
      dailyBriefPending: reprocessDailyBriefMutation.isPending,
      dailyBriefProviderBlockedReason,
      itemProviderBlockedReason,
      dailyBriefValidation: dailyBriefReprocessValidation,
      retainedDailyBriefLimit: settingsQuery.data?.daily_brief_history_limit ?? null,
      onQueueDailyBrief: queueDailyBrief,
      reprocessDays,
      setReprocessDays,
      reprocessLimit,
      setReprocessLimit,
      reprocessStartTime,
      setReprocessStartTime,
      reprocessEndTime,
      setReprocessEndTime,
      feeds: feedsQuery.data ?? [],
      selectedFeedIds: retiredFeedSelection ? [] : reprocessFeedIds,
      setSelectedFeedIds: selectReprocessFeeds,
      itemSearch: reprocessItemSearch,
      setItemSearch: setReprocessItemSearch,
      candidateItems,
      selectedItems: retiredItemSelection ? [] : selectedReprocessItems,
      onAddItem: (item) => {
        const saved = !retiredItemSelection && currentCandidateRead()?.items.find((entry) => entry.id === item.id)
        if (!saved) return
        setSelectedItemGeneration(candidateAccess.captureResult()(true).generation)
        setSelectedReprocessItems((current) => current.some((entry) => entry.id === saved.id) ? current : [...current, saved])
      },
      onRemoveItem: (itemId) => {
        setSelectedReprocessItems((current) => current.filter((item) => item.id !== itemId))
      },
      onClearScope: requestClearReprocessScope,
      reprocessPending: reprocessMutation.isPending,
      reprocessValidation: reprocessQueueState.validation,
      reprocessQueueDisabled: !reprocessQueueState.payload || Boolean(queueWorkBlockedReason) || Boolean(candidateScopeBlockedReason) || Boolean(feedScopeBlockedReason),
      queueWorkBlockedReason,
      onQueueReprocess: queueReprocess,
      itemSearchLoading: candidateItemsQuery.isLoading,
      itemSearchError: feedScopeBlockedReason ?? candidateScopeBlockedReason ?? (candidateItemsQuery.isError
        ? resolveApiErrorMessage(candidateItemsQuery.error, 'Candidate items could not be loaded')
        : ''),
      itemSearchReady: candidateItemsReady,
      filters: runFilters,
      setFilters: setRunFilters,
      runPage,
      setRunPage,
      runsQuery,
      selectedRunId,
      onSelectRun: (runId) => {
        setPinnedRunId(null)
        setSelectedRunId(runId)
      },
      runDetailQuery,
      briefSources: accessibleQueryData(briefSourcesQuery) ?? [],
      briefSourcesLoading: briefSourcesQuery.isLoading,
      briefSourcesErrorMessage: briefSourcesQuery.isError
        ? resolveApiErrorMessage(briefSourcesQuery.error, 'Daily brief sources could not be loaded')
        : '',
      selectedRunSectionRef,
    }
  }

  function getConfigurationProps(): AiConfigurationTabProps {
    return {
      providers: providerConnections,
      draft,
      setDraft,
      draftDirty,
      settings: settingsQuery.data,
      readiness,
      isLoading: settingsQuery.isLoading,
      isError: settingsQuery.isError,
      errorMessage: settingsQuery.isError
        ? resolveApiErrorMessage(settingsQuery.error, 'AI settings could not be loaded')
        : '',
      savePending: saveMutation.isPending,
      saveDisabled:
        !settingsReadyToSave ||
        !draftDirty ||
        testConnectionMutation.isPending ||
        providerConnections.busy ||
        Boolean(draftValidationError),
      saveDisabledReason: configurationSaveBlockedReason,
      validation: draftValidation,
      onSave: saveSettings,
      onTestConnection: testConnection,
      testPending: testConnectionMutation.isPending,
      testDisabledReason: connectionTestBlockedReason,
      testResult,
      promptHistory: promptHistoryQuery.data ?? [],
      manualActions: manualActionsQuery.data ?? [],
    }
  }

  if (currentUserQuery.isLoading) {
    return (
      <div className="space-y-4">
        <SettingsPageHeader
          scope="Organization"
          title="AI automation"
          description="Monitor AI health and jobs, and manage the provider configuration used across this organization."
        />
        <div role="status" className="rounded-xl border border-slate/20 bg-white/80 p-4 text-sm dark:border-cyan-900/40 dark:bg-[#041612]/90">
          Loading AI automation settings...
        </div>
      </div>
    )
  }

  if (!aiEnabled) {
    return (
      <SettingsPageHeader
        scope="Organization"
        title="AI automation"
        description="AI automation is unavailable because it is disabled for this deployment."
      >
        <p className="py-3 text-sm text-slate dark:text-white/75">
          AI features are disabled by the deployment configuration. Enable `AI_ENABLED=true` and restart ThreatLens to use
          this section.
        </p>
      </SettingsPageHeader>
    )
  }

  return (
    <AiSettingsPageView
      activeTab={activeTab}
      setActiveTab={setActiveTab}
      notice={notice}
      settings={settingsQuery.data}
      activityProps={getActivityProps()}
      configurationProps={getConfigurationProps()}
      activityTabRef={activityTabRef}
      pendingReprocessScopeClear={pendingReprocessScopeClear}
      setPendingReprocessScopeClear={setPendingReprocessScopeClear}
      confirmClearReprocessScope={confirmClearReprocessScope}
      pendingCancelRun={pendingCancelRun && currentCancelableRun(pendingCancelRun.id) ? pendingCancelRun : null}
      setPendingCancelRun={setPendingCancelRun}
      confirmRunCancellation={confirmRunCancellation}
      cancelPending={cancelRunMutation.isPending}
      discardDialog={confirmDiscardUnsavedAiSettingsChanges.discardDialog}
    />
  )
}
