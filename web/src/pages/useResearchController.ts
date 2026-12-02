import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useLocation, useNavigate } from 'react-router-dom'

import { apiFetch } from '../api/client'
import { resolveApiErrorMessage } from '../api/errors'
import { isAmbiguousMutationError } from '../api/mutationResilience'
import { captureSessionLease } from '../api/sessionLifecycle'
import { useCurrentUser } from '../hooks/useCurrentUser'
import { isQueryAccessDenied, useQueryAccessScope } from '../hooks/useQueryAccessScope'
import { useUnsavedChangesWarning } from '../hooks/useUnsavedChangesWarning'
import type { ReportPreview, ReportQueueResponse } from '../types/reports'
import type {
  ResearchCapabilities,
  ResearchRun,
  ResearchRunStatusView,
  ResearchSessionDetail,
  ResearchSessionPage,
} from '../types/research'
import { hasRequiredPermissions } from '../workspace/workspaceModel'
import { requireResearchRun, requireResearchSession, researchWrite } from './ResearchApi'
import {
  newResearchDraft,
  researchDraftFromRun,
  researchIsActive,
  validateResearchDraft,
  type ResearchDraft,
} from './ResearchModel'
import { requireReportQueueResponse } from './reportingResilience'
import {
  mergeResearchRuns,
  researchSessionSummary,
  useResearchRunHistory,
} from './useResearchRunHistory'
import { useResearchStopStatus } from './useResearchStopStatus'

type Feedback = {
  kind: 'error' | 'success' | 'info'
  message: string
  reportId?: string
  sessionId?: string
}
type Preview = { runId: string; revision: number; generation: number; data: ReportPreview }

function researchPermissions(user: ReturnType<typeof useCurrentUser>) {
  const permissions = user.data?.access?.permissions ?? []
  return {
    hasWritePermission:
      !user.isError && hasRequiredPermissions(permissions, ['write:research', 'read:items']),
    canWriteReports: !user.isError && hasRequiredPermissions(permissions, ['write:reports']),
    canReadReports: !user.isError && hasRequiredPermissions(permissions, ['read:reports']),
    canCancelOwnRun:
      !user.isError && hasRequiredPermissions(permissions, ['read:research', 'write:research']),
  }
}

export function useResearchController(sessionId?: string) {
  const client = useQueryClient()
  const location = useLocation()
  const navigate = useNavigate()
  const currentUser = useCurrentUser()
  const [sessionLease] = useState(captureSessionLease)
  const mounted = useRef(true)
  const viewKey = useRef(location.key)
  viewKey.current = location.key
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])
  const viewCurrent = (key: string | undefined) => mounted.current && key === viewKey.current
  const { hasWritePermission, canWriteReports, canReadReports, canCancelOwnRun } =
    researchPermissions(currentUser)

  const capabilitiesAccess = useQueryAccessScope(['research', 'capabilities'])
  const capabilitiesKey = ['research', 'capabilities']
  const capabilitiesQuery = useQuery({
    queryKey: capabilitiesKey,
    ...capabilitiesAccess.queryOptions(({ signal }) =>
      apiFetch<ResearchCapabilities>('/research/capabilities', { signal }),
    ),
  })
  const capabilities = capabilitiesQuery.data
  const canWrite = hasWritePermission && Boolean(capabilities?.can_write)
  const capabilitiesCurrent = () =>
    !currentUser.isError &&
    client.getQueryState(capabilitiesKey)?.status !== 'error' &&
    Boolean(
      capabilitiesAccess.currentData<ResearchCapabilities>(client.getQueryData(capabilitiesKey)),
    )

  const [cursors, setCursors] = useState<Array<string | null>>([null])
  const [page, setPage] = useState(0)
  const libraryAccess = useQueryAccessScope(['research', 'sessions'])
  const cursor = cursors[page]
  const libraryQuery = useQuery({
    queryKey: ['research', 'sessions', cursor],
    ...libraryAccess.queryOptions(({ signal }) =>
      apiFetch<ResearchSessionPage>(
        `/research/sessions${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ''}`,
        { signal },
      ),
    ),
    enabled: !sessionId,
  })

  const sessionAccess = useQueryAccessScope(['research', 'session', sessionId ?? ''])
  const sessionKey = ['research', 'session', sessionId]
  const sessionQuery = useQuery({
    queryKey: sessionKey,
    ...sessionAccess.queryOptions(({ signal }) =>
      apiFetch<ResearchSessionDetail>(`/research/sessions/${encodeURIComponent(sessionId ?? '')}`, {
        signal,
      }).then(researchSessionSummary),
    ),
    enabled: Boolean(sessionId),
    refetchInterval: (query) =>
      sessionAccess.currentData(query.state.data)?.runs.some(researchIsActive) ? 3000 : false,
  })
  const session = sessionQuery.data
  const runHistory = useResearchRunHistory(sessionId, session, sessionAccess)
  const initialHistory = runHistory.history
  const [lastVerifiedRunId, setLastVerifiedRunId] = useState<string | null>(null)
  const explicitRunId = new URLSearchParams(location.search).get('run')
  const selectedRunId = explicitRunId ?? initialHistory[0]?.id ?? lastVerifiedRunId
  const runAccess = useQueryAccessScope(['research', 'run', selectedRunId ?? ''])
  const runKey = ['research', 'run', selectedRunId]
  const runQuery = useQuery({
    queryKey: runKey,
    ...runAccess.queryOptions(({ signal }) =>
      apiFetch<ResearchRun>(`/research/runs/${encodeURIComponent(selectedRunId ?? '')}`, {
        signal,
      }),
    ),
    enabled: Boolean(selectedRunId && session?.id === sessionId && !sessionAccess.denied),
    gcTime: 0,
    refetchInterval: (query) =>
      researchIsActive(runAccess.currentData(query.state.data)) ? 2500 : false,
  })
  const run =
    session &&
    runQuery.data &&
    runQuery.data.session_id === sessionId &&
    runQuery.data.id === selectedRunId
      ? runQuery.data
      : undefined
  useEffect(() => {
    if (run) setLastVerifiedRunId(run.id)
  }, [run])
  const stopStatus = useResearchStopStatus(
    sessionId,
    selectedRunId,
    sessionQuery.isError || runQuery.isError,
  )
  const history = mergeResearchRuns(initialHistory, run ? [run] : [])
  const runBelongsToSession = Boolean(
    run || initialHistory.some((saved) => saved.id === selectedRunId),
  )
  function currentSession() {
    if (!sessionId || currentUser.isError || client.getQueryState(sessionKey)?.status === 'error')
      return undefined
    const saved = sessionAccess.currentData<ResearchSessionDetail>(client.getQueryData(sessionKey))
    return saved?.id === sessionId ? saved : undefined
  }
  function currentRun() {
    const parent = currentSession()
    if (!parent || client.getQueryState(runKey)?.status === 'error') return undefined
    const saved = runAccess.currentData<ResearchRun>(client.getQueryData(runKey))
    return saved?.id === selectedRunId && saved.session_id === sessionId ? saved : undefined
  }

  const [draft, setDraft] = useState<ResearchDraft>(() => newResearchDraft())
  const [baseline, setBaseline] = useState(() => JSON.stringify(newResearchDraft()))
  const [draftOrigin, setDraftOrigin] = useState<string | null>(null)
  const [title, setTitle] = useState('')
  const initialized = useRef(false)
  const fingerprint = JSON.stringify(draft)
  const fingerprintRef = useRef(fingerprint)
  fingerprintRef.current = fingerprint
  useEffect(() => {
    if (!capabilities || initialized.current) return
    initialized.current = true
    const defaults = newResearchDraft(capabilities.limits)
    if (fingerprintRef.current === JSON.stringify(newResearchDraft())) {
      setDraft(defaults)
      setBaseline(JSON.stringify(defaults))
    }
  }, [capabilities])
  const dirty = sessionId ? fingerprint !== baseline : Boolean(title.trim())
  const confirmDiscard = useUnsavedChangesWarning(
    dirty,
    'Discard your unsaved research question or session title?',
    { ignoreSearchChanges: true },
  )
  const validation = validateResearchDraft(draft, capabilities, session?.revision ?? 0)
  const draftRequiresVerification = Boolean(
    draftOrigin && isQueryAccessDenied(client, ['research', 'run', draftOrigin]),
  )
  const [feedback, setFeedback] = useState<Feedback | null>(null)
  const [previewRecord, setPreviewRecord] = useState<Preview | null>(null)
  const [createdSession, setCreatedSession] = useState<{ id: string; view: string } | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<{
    id: string
    title: string
    revision: number
    runs: number
    generation: number
  } | null>(null)
  const [deletedSession, setDeletedSession] = useState(false)
  useEffect(() => {
    setDeleteTarget(null)
  }, [sessionAccess.generation])
  useEffect(() => {
    if (!createdSession || dirty || createdSession.view !== location.key) return
    setCreatedSession(null)
    navigate(`/research/${encodeURIComponent(createdSession.id)}`)
  }, [createdSession, dirty, location.key, navigate])
  useEffect(() => {
    if (deletedSession && !dirty) navigate('/research')
  }, [deletedSession, dirty, navigate])
  const preview =
    run &&
    previewRecord?.runId === run.id &&
    previewRecord.revision === run.revision &&
    previewRecord.generation === runAccess.generation &&
    !runAccess.denied
      ? previewRecord.data
      : undefined

  function refreshSession() {
    void client.invalidateQueries({ queryKey: ['research', 'session', sessionId] })
    void client.invalidateQueries({ queryKey: ['research', 'run', selectedRunId] })
    void client.invalidateQueries({ queryKey: ['research', 'run-status', selectedRunId] })
    void client.invalidateQueries({ queryKey: ['research', 'sessions'] })
  }
  function mutationError(error: unknown, fallback: string) {
    setFeedback({
      kind: 'error',
      sessionId,
      message: resolveApiErrorMessage(error, fallback, {
        ...(isAmbiguousMutationError(error)
          ? {
              retryGuidance:
                'The result is unconfirmed. Keep this tab open and refresh saved research before retrying; an explicit retry here reuses the request key.',
            }
          : {}),
      }),
    })
    refreshSession()
    void client.invalidateQueries({ queryKey: capabilitiesKey })
  }
  const createSession = useMutation({
    mutationFn: (submitted: string) => {
      sessionLease.assertCurrent()
      if (!canWrite || !capabilitiesCurrent() || !capabilities?.enabled)
        throw new Error(
          'Refresh research capabilities and verify write access before creating a session.',
        )
      return researchWrite(
        client,
        '/research/sessions',
        { ...(submitted.trim() ? { title: submitted.trim() } : {}) },
        requireResearchSession,
      )
    },
    onMutate: () => {
      setFeedback(null)
      return viewKey.current
    },
    onSuccess: (saved, submitted, key) => {
      void client.invalidateQueries({ queryKey: ['research', 'sessions'] })
      if (!viewCurrent(key)) return
      if (title === submitted) setTitle('')
      setCreatedSession({ id: saved.id, view: key! })
    },
    onError: (error, _submitted, key) => {
      if (viewCurrent(key))
        mutationError(error, 'The research session could not be created. Your title is preserved.')
    },
  })

  const createRun = useMutation({
    mutationFn: (submitted: ResearchDraft) => {
      sessionLease.assertCurrent()
      const saved = currentSession()
      if (
        !saved ||
        !canWrite ||
        !capabilitiesCurrent() ||
        !capabilities?.enabled ||
        !capabilities.ai_configured
      )
        throw new Error('Refresh the session and research capabilities before starting a run.')
      if (draftOrigin && isQueryAccessDenied(client, ['research', 'run', draftOrigin]))
        throw new Error(
          'Verify access to the run used for this draft before submitting its copied question or scope.',
        )
      if (saved.runs.some(researchIsActive))
        throw new Error(
          'Wait for the active run to finish or cancel it before starting another run.',
        )
      const checked = validateResearchDraft(submitted, capabilities, saved.revision)
      if (!checked.request) throw new Error(checked.errors.join(' '))
      return researchWrite(
        client,
        `/research/sessions/${encodeURIComponent(saved.id)}/runs`,
        checked.request,
        (value) => requireResearchRun(value, saved.id),
      )
    },
    onMutate: () => {
      setFeedback(null)
      return viewKey.current
    },
    onSuccess: (saved, submitted, key) => {
      refreshSession()
      if (!viewCurrent(key)) return
      if (fingerprintRef.current === JSON.stringify(submitted)) {
        const next = { ...submitted, question: '', externalToolIds: [] }
        setDraft(next)
        setBaseline(JSON.stringify(next))
      }
      setFeedback({
        kind: 'success',
        sessionId,
        message: 'Research run accepted. The saved status will show its progress.',
      })
      navigate(
        `/research/${encodeURIComponent(saved.session_id)}?run=${encodeURIComponent(saved.id)}`,
      )
    },
    onError: (error, _submitted, key) => {
      if (viewCurrent(key))
        mutationError(error, 'The research run could not be confirmed. Your question is preserved.')
    },
  })
  const cancelRun = useMutation({
    mutationFn: () => {
      sessionLease.assertCurrent()
      const saved = currentRun() ?? stopStatus.current()
      if (!canCancelOwnRun || !saved || !researchIsActive(saved) || saved.cancel_requested)
        throw new Error('Refresh the owned run status before requesting cancellation.')
      return apiFetch<ResearchRunStatusView>(
        `/research/runs/${encodeURIComponent(saved.id)}/cancel`,
        { method: 'POST', body: JSON.stringify({ expected_revision: saved.revision }) },
      )
    },
    onMutate: () => {
      setFeedback(null)
      return viewKey.current
    },
    onSuccess: (_saved, _variables, key) => {
      refreshSession()
      if (viewCurrent(key))
        setFeedback({
          kind: 'info',
          sessionId,
          message:
            'Cancellation was accepted. An in-flight tool or model call may finish before the saved run stops.',
        })
    },
    onError: (error, _variables, key) => {
      if (viewCurrent(key))
        mutationError(error, 'Cancellation could not be confirmed. Refresh the saved run status.')
    },
  })
  const reportPreview = useMutation({
    mutationFn: async () => {
      sessionLease.assertCurrent()
      const saved = currentRun()
      if (!canWrite || !canWriteReports || !saved || saved.status !== 'ready')
        throw new Error(
          'Verify research and report write access and refresh the completed run before previewing a report.',
        )
      if (saved.accepted_article_count === 0)
        throw new Error('No accepted local articles; this run cannot create an article report.')
      const generation = runAccess.generation
      const data = await apiFetch<ReportPreview>(
        `/research/runs/${encodeURIComponent(saved.id)}/report-preview`,
        { method: 'POST', body: '{}', timeoutMs: 60000 },
      )
      return { runId: saved.id, revision: saved.revision, generation, data }
    },
    onMutate: () => {
      setFeedback(null)
      setPreviewRecord(null)
      return viewKey.current
    },
    onSuccess: (saved, _variables, key) => {
      if (
        viewCurrent(key) &&
        currentRun()?.revision === saved.revision &&
        !runAccess.denied &&
        runAccess.generation === saved.generation
      )
        setPreviewRecord(saved)
    },
    onError: (error, _variables, key) => {
      if (viewCurrent(key)) mutationError(error, 'The research report preview could not be loaded.')
    },
  })
  const createReport = useMutation({
    mutationFn: () => {
      sessionLease.assertCurrent()
      const saved = currentRun()
      const currentPreview =
        saved &&
        previewRecord?.runId === saved.id &&
        previewRecord.revision === saved.revision &&
        runAccess.currentData({ generation: previewRecord.generation, value: true })
          ? previewRecord.data
          : undefined
      if (
        !canWrite ||
        !canWriteReports ||
        !saved ||
        saved.status !== 'ready' ||
        !currentPreview ||
        currentPreview.estimate.selected_source_count === 0
      )
        throw new Error('Preview the current run evidence before generating a report draft.')
      const path = `/research/runs/${encodeURIComponent(saved.id)}/report-draft`
      return researchWrite<ReportQueueResponse>(
        client,
        path,
        { expected_revision: saved.revision },
        (value) => requireReportQueueResponse(value, path),
      )
    },
    onMutate: () => {
      setFeedback(null)
      return viewKey.current
    },
    onSuccess: (saved, _variables, key) => {
      refreshSession()
      void client.invalidateQueries({ queryKey: ['reports'] })
      if (viewCurrent(key))
        setFeedback({
          kind: 'success',
          sessionId,
          message:
            'Report draft generation accepted. Open the saved report to review its progress.',
          reportId: saved.report_id,
        })
    },
    onError: (error, _variables, key) => {
      if (viewCurrent(key)) mutationError(error, 'Report draft generation could not be confirmed.')
    },
  })
  const deleteSession = useMutation({
    mutationFn: () => {
      sessionLease.assertCurrent()
      const saved = currentSession()
      if (
        !canWrite ||
        !saved ||
        !deleteTarget ||
        !sessionAccess.currentData({ generation: deleteTarget.generation, value: true }) ||
        saved.id !== deleteTarget.id ||
        saved.revision !== deleteTarget.revision ||
        saved.runs.some(researchIsActive)
      )
        throw new Error('The saved session changed. Refresh its history and review deletion again.')
      return apiFetch<void>(`/research/sessions/${encodeURIComponent(saved.id)}`, {
        method: 'DELETE',
        body: JSON.stringify({ expected_revision: saved.revision }),
      })
    },
    onMutate: () => {
      setFeedback(null)
      return viewKey.current
    },
    onSuccess: (_saved, _variables, key) => {
      void client.invalidateQueries({ queryKey: ['research', 'sessions'] })
      if (!viewCurrent(key)) return
      const next = newResearchDraft(capabilities?.limits)
      setDraft(next)
      setBaseline(JSON.stringify(next))
      setDraftOrigin(null)
      setDeleteTarget(null)
      setDeletedSession(true)
    },
    onError: (error, _variables, key) => {
      if (viewCurrent(key)) mutationError(error, 'Research history could not be deleted.')
    },
  })
  const busy = [
    createSession,
    createRun,
    cancelRun,
    reportPreview,
    createReport,
    deleteSession,
  ].some((action) => action.isPending)
  const sessionCurrent = Boolean(currentSession())
  const runCurrent = Boolean(currentRun())
  const activeRunExists = Boolean(session?.runs.some(researchIsActive))

  return {
    capabilitiesQuery,
    capabilities,
    canWrite,
    canWriteReports,
    canReadReports,
    canCancelOwnRun,
    stopStatus,
    capabilitiesVerified: capabilitiesCurrent(),
    libraryQuery,
    library: libraryQuery.data,
    libraryPage: page + 1,
    olderRunsQuery: runHistory.query,
    nextRunCursor: runHistory.nextCursor,
    loadOlderRuns: runHistory.loadOlder,
    previousPage: () => setPage((current) => Math.max(0, current - 1)),
    nextPage: () => {
      const next = libraryQuery.data?.next_cursor
      if (next && !libraryQuery.isFetching) {
        setCursors((current) => [...current.slice(0, page + 1), next])
        setPage((current) => current + 1)
      }
    },
    refreshLibrary: () => {
      setCursors([null])
      setPage(0)
      void client.invalidateQueries({ queryKey: ['research', 'sessions'] })
    },
    title,
    setTitle,
    createSession,
    sessionQuery,
    session,
    sessionCurrent,
    history,
    runQuery,
    run,
    runCurrent,
    selectedRunId,
    runBelongsToSession,
    selectRun: (id: string) =>
      navigate(`/research/${encodeURIComponent(sessionId ?? '')}?run=${encodeURIComponent(id)}`),
    runWithdrawn: (id: string) => isQueryAccessDenied(client, ['research', 'run', id]),
    draft,
    setDraft,
    validation,
    dirty,
    draftRequiresVerification,
    discardDialog: confirmDiscard.discardDialog,
    verifyDraftOrigin: () => {
      if (draftOrigin) {
        navigate(
          `/research/${encodeURIComponent(sessionId ?? '')}?run=${encodeURIComponent(draftOrigin)}`,
        )
        void client.invalidateQueries({ queryKey: ['research', 'run', draftOrigin] })
      }
    },
    resetDraft: () =>
      confirmDiscard(() => {
        const next = newResearchDraft(capabilities?.limits)
        setDraft(next)
        setBaseline(JSON.stringify(next))
        setDraftOrigin(null)
      }),
    resumeRun: (saved: ResearchRun) => {
      const admission = runAccess.captureResult()(true)
      return confirmDiscard(() => {
        const latest = currentRun()
        if (
          !runAccess.currentData(admission) ||
          !canWrite ||
          !latest ||
          latest.id !== saved.id ||
          latest.revision !== saved.revision
        ) {
          setFeedback({
            kind: 'error',
            sessionId,
            message:
              'The source run changed or its access requires verification. Refresh it before copying a question.',
          })
          return
        }
        const next = researchDraftFromRun(saved)
        setDraft(next)
        setDraftOrigin(saved.id)
        setFeedback({
          kind: 'info',
          sessionId,
          message:
            'The previous question, scope, and budget are ready to edit. Select any external tools again, then explicitly start a new run.',
        })
      })
    },
    feedback: feedback && feedback.sessionId === sessionId ? feedback : null,
    createRun,
    cancelRun,
    reportPreview,
    preview,
    createReport,
    busy,
    activeRunExists,
    refreshSession,
    deleteSession,
    deleteTarget,
    closeDelete: () => setDeleteTarget(null),
    deleteCurrent: Boolean(
      deleteTarget &&
      sessionAccess.currentData({ generation: deleteTarget.generation, value: true }),
    ),
    requestDelete: () => {
      const saved = currentSession()
      if (saved && !saved.runs.some(researchIsActive))
        setDeleteTarget({
          id: saved.id,
          title: saved.title,
          revision: saved.revision,
          runs: history.length,
          generation: sessionAccess.generation,
        })
    },
  }
}

export type ResearchController = ReturnType<typeof useResearchController>
