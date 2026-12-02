import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '../api/client'
import { resolveApiErrorMessage } from '../api/errors'
import { isAmbiguousMutationError } from '../api/mutationResilience'
import { captureSessionLease } from '../api/sessionLifecycle'
import { useCurrentUser } from '../hooks/useCurrentUser'
import { useQueryAccessScope } from '../hooks/useQueryAccessScope'
import { useUnsavedChangesWarning } from '../hooks/useUnsavedChangesWarning'
import type { DataPolicyOverview } from '../types/governance'
import type {
  ResearchConnection,
  ResearchConnectionPage,
  ResearchConnectionTool,
} from '../types/researchConnectors'
import { hasRequiredPermissions } from '../workspace/workspaceModel'
import { researchConnectionDraft, validateResearchConnection } from './ResearchConnectionModel'
import { researchConnectionWrite } from './ResearchConnectionApi'

type Editor = {
  id: string | null
  baseline?: ResearchConnection
  draft: ReturnType<typeof researchConnectionDraft>
  generation: number
}
type Approval = { connector: ResearchConnection; tool: ResearchConnectionTool }

function researchConnectionPermissions(me: ReturnType<typeof useCurrentUser>) {
  const admin = !me.isError && me.data?.role === 'admin'
  const permissions = me.data?.access?.permissions ?? []
  return {
    canRead: admin && hasRequiredPermissions(permissions, ['read:integrations']),
    canWrite: admin && hasRequiredPermissions(permissions, ['write:integrations']),
    canReadLabels: admin && hasRequiredPermissions(permissions, ['read:iam']),
  }
}

export function useResearchConnections() {
  const me = useCurrentUser()
  const client = useQueryClient()
  const [sessionLease] = useState(captureSessionLease)
  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])
  const { canRead, canWrite, canReadLabels } = researchConnectionPermissions(me)
  const [page, setPage] = useState(0)
  const access = useQueryAccessScope(['research', 'connectors'])
  const key = ['research', 'connectors', page]
  const query = useQuery({
    queryKey: key,
    ...access.queryOptions(({ signal }) =>
      apiFetch<ResearchConnectionPage>(`/research/connectors?limit=25&offset=${page * 25}`, {
        signal,
      }),
    ),
    enabled: canRead,
  })
  const labelsAccess = useQueryAccessScope(['research', 'connector-labels'])
  const labelsQuery = useQuery({
    queryKey: ['research', 'connector-labels'],
    ...labelsAccess.queryOptions(({ signal }) =>
      apiFetch<DataPolicyOverview>('/iam/data-policies', { signal }),
    ),
    enabled: canReadLabels,
  })
  const [editor, setEditor] = useState<Editor | null>(null)
  const [reloadId, setReloadId] = useState<string | null>(null)
  const [feedback, setFeedback] = useState<{
    kind: 'error' | 'info' | 'success'
    message: string
  } | null>(null)
  const [ambiguousCreate, setAmbiguousCreate] = useState(false)
  const [approval, setApproval] = useState<Approval | null>(null)
  const [readOnlyConfirmed, setReadOnlyConfirmed] = useState(false)
  useEffect(() => {
    setApproval(null)
    setReadOnlyConfirmed(false)
  }, [access.generation])
  const baselineFingerprint = JSON.stringify(researchConnectionDraft(editor?.baseline))
  const dirty = Boolean(editor && JSON.stringify(editor.draft) !== baselineFingerprint)
  const discard = useUnsavedChangesWarning(
    dirty,
    'Discard unsaved research connection settings or the replacement credential?',
  )
  const selected = editor?.id
    ? query.data?.items.find((connection) => connection.id === editor.id)
    : undefined
  const denied = !canRead || access.denied
  const editorHidden = denied || Boolean(editor?.id && editor.generation !== access.generation)
  const currentRead = () =>
    canRead && client.getQueryState(key)?.status === 'success' && !access.denied
  function currentConnection(id: string) {
    if (!currentRead()) return undefined
    return access
      .currentData<ResearchConnectionPage>(client.getQueryData(key))
      ?.items.find((connection) => connection.id === id)
  }
  function assertWrite(id?: string) {
    sessionLease.assertCurrent()
    if (!canWrite || !currentRead())
      throw new Error('Refresh connection access before changing research tools.')
    const saved = id ? currentConnection(id) : undefined
    if (
      id &&
      (editor?.id !== id ||
        !saved ||
        saved.revision !== editor?.baseline?.revision ||
        editor?.generation !== access.generation)
    )
      throw new Error(
        'Reload the current connection revision before changing it. Your draft is preserved.',
      )
    return saved
  }
  function refresh() {
    void client.invalidateQueries({ queryKey: ['research', 'connectors'] })
    void client.invalidateQueries({ queryKey: ['research', 'capabilities'] })
  }
  useEffect(() => {
    if (!reloadId || query.isFetching || query.isError || access.denied) return
    const saved = query.data?.items.find((connection) => connection.id === reloadId)
    if (!saved) return
    setEditor({
      id: saved.id,
      baseline: saved,
      draft: researchConnectionDraft(saved),
      generation: access.generation,
    })
    setReloadId(null)
  }, [access.denied, access.generation, query.data, query.isError, query.isFetching, reloadId])
  const save = useMutation({
    mutationFn: async () => {
      if (!editor) throw new Error('Choose a connection or create a new draft.')
      const saved = assertWrite(editor.id ?? undefined)
      if (!saved && ambiguousCreate)
        throw new Error(
          'Review the saved connection list before starting a separate new connection.',
        )
      const checked = validateResearchConnection(editor.draft, saved)
      if (!checked.payload) throw new Error(checked.errors.join(' '))
      const currentLabels = labelsAccess.currentData<DataPolicyOverview>(
        client.getQueryData(['research', 'connector-labels']),
      )
      if (
        !canReadLabels ||
        client.getQueryState(['research', 'connector-labels'])?.status !== 'success' ||
        !currentLabels?.labels.some(
          (label) => label.id === editor.draft.resultHandlingLabelId && label.is_active,
        )
      )
        throw new Error(
          'Refresh the handling label catalog and explicitly select an active returned evidence handling label before saving.',
        )
      const result = await researchConnectionWrite(
        client,
        saved ? `/research/connectors/${encodeURIComponent(saved.id)}` : '/research/connectors',
        { method: saved ? 'PUT' : 'POST', body: JSON.stringify(checked.payload) },
      )
      return result
    },
    onMutate: () => {
      setFeedback(null)
      return { id: editor?.id, generation: access.generation }
    },
    onSuccess: (saved, _variables, submitted) => {
      refresh()
      if (!mounted.current || submitted?.generation !== access.generation || access.denied) return
      setEditor(null)
      if (submitted?.id === null) setPage(0)
      setAmbiguousCreate(false)
      setApproval(null)
      setReloadId(saved.id)
      setFeedback({
        kind: 'success',
        message:
          'Connection saved. Tool approvals were invalidated; discover and approve the current schemas before use.',
      })
    },
    onError: (error, _variables, submitted) => {
      if (!mounted.current) return
      if (submitted?.id === null && isAmbiguousMutationError(error)) setAmbiguousCreate(true)
      setFeedback({
        kind: 'error',
        message: resolveApiErrorMessage(
          error,
          'Connection settings could not be confirmed. Your draft is preserved.',
          {
            ...(isAmbiguousMutationError(error)
              ? {
                  retryGuidance:
                    'Refresh and review saved connections before retrying an unconfirmed change.',
                }
              : {}),
          },
        ),
      })
      refresh()
    },
  })
  const discover = useMutation({
    mutationFn: () => {
      const saved = editor?.id ? assertWrite(editor.id) : undefined
      if (!saved || dirty)
        throw new Error('Save or discard connection edits before discovering tools.')
      return researchConnectionWrite(
        client,
        `/research/connectors/${encodeURIComponent(saved.id)}/discover`,
        { method: 'POST', body: JSON.stringify({ revision: saved.revision }), timeoutMs: 120000 },
      )
    },
    onSuccess: (saved) => {
      if (!mounted.current) return
      setReloadId(saved.id)
      setApproval(null)
      setFeedback({
        kind: 'success',
        message:
          'Discovery completed. Review each current schema and explicitly approve the tools that may read evidence.',
      })
      refresh()
    },
    onError: (error) => {
      if (mounted.current) {
        setFeedback({
          kind: 'error',
          message: resolveApiErrorMessage(
            error,
            'Tool discovery could not be confirmed. Refresh the saved connection before retrying.',
          ),
        })
        refresh()
      }
    },
  })
  const approve = useMutation({
    mutationFn: (command: {
      connector: ResearchConnection
      tool: ResearchConnectionTool
      approved: boolean
    }) => {
      const saved = assertWrite(command.connector.id)
      const tool = saved?.tools.find((entry) => entry.id === command.tool.id)
      if (
        !saved ||
        !tool ||
        saved.revision !== command.connector.revision ||
        tool.schema_digest !== command.tool.schema_digest ||
        tool.approval_revision !== command.tool.approval_revision ||
        dirty
      )
        throw new Error(
          'The saved connection or tool approval changed. Reload and review its current schema.',
        )
      if (
        command.approved &&
        (!readOnlyConfirmed || !tool.read_only_hint || tool.approval_block_reason)
      )
        throw new Error(
          'Review the supported schema and explicitly confirm read-only access before approving.',
        )
      return researchConnectionWrite(
        client,
        `/research/connectors/${encodeURIComponent(saved.id)}/tools/${encodeURIComponent(tool.id)}/approval`,
        {
          method: 'POST',
          body: JSON.stringify({
            connector_revision: saved.revision,
            expected_approval_revision: tool.approval_revision,
            schema_digest: tool.schema_digest,
            approved: command.approved,
            read_only_confirmed: command.approved && readOnlyConfirmed,
          }),
        },
      )
    },
    onSuccess: (saved, command) => {
      if (!mounted.current) return
      setReloadId(saved.id)
      setApproval(null)
      setReadOnlyConfirmed(false)
      setFeedback({
        kind: 'success',
        message: command.approved
          ? 'The reviewed tool schema is approved. Analysts must still opt in for each research run.'
          : 'Tool approval revoked. Future use requires a new explicit approval.',
      })
      refresh()
    },
    onError: (error) => {
      if (mounted.current) {
        setFeedback({
          kind: 'error',
          message: resolveApiErrorMessage(
            error,
            'The tool approval change could not be confirmed. Reload before retrying.',
          ),
        })
        refresh()
      }
    },
  })
  const busy = save.isPending || discover.isPending || approve.isPending
  const validation = editor
    ? validateResearchConnection(editor.draft, editor.baseline)
    : { errors: [], payload: null }
  const approvalCurrent =
    approval &&
    selected?.id === approval.connector.id &&
    selected.revision === approval.connector.revision &&
    selected.tools.some(
      (tool) =>
        tool.id === approval.tool.id &&
        tool.schema_digest === approval.tool.schema_digest &&
        tool.approval_revision === approval.tool.approval_revision,
    )
  return {
    query,
    data: canRead ? query.data : undefined,
    page: page + 1,
    canRead,
    canWrite,
    canReadLabels,
    labelsQuery,
    labels: canReadLabels ? labelsQuery.data?.labels : undefined,
    editor,
    editorHidden,
    selected,
    dirty,
    busy,
    feedback,
    validation,
    ambiguousCreate,
    save,
    discover,
    approve,
    returnedLabelVerified: Boolean(
      editor &&
      canReadLabels &&
      !labelsQuery.isError &&
      labelsQuery.data?.labels.some(
        (label) => label.id === editor.draft.resultHandlingLabelId && label.is_active,
      ),
    ),
    writeCurrent:
      currentRead() &&
      !editorHidden &&
      (!editor?.id || selected?.revision === editor.baseline?.revision),
    discardDialog: discard.discardDialog,
    refresh,
    choose: (connection: ResearchConnection) =>
      discard(() => {
        const current = currentConnection(connection.id)
        if (!current) return
        setEditor({
          id: current.id,
          baseline: current,
          draft: researchConnectionDraft(current),
          generation: access.generation,
        })
        setFeedback(null)
        setAmbiguousCreate(false)
        setApproval(null)
      }),
    createDraft: () =>
      discard(() => {
        if (!currentRead()) return
        setEditor({ id: null, draft: researchConnectionDraft(), generation: access.generation })
        setFeedback(null)
        setAmbiguousCreate(false)
        setApproval(null)
      }),
    reloadEditor: () =>
      discard(() => {
        if (selected) {
          setEditor({
            id: selected.id,
            baseline: selected,
            draft: researchConnectionDraft(selected),
            generation: access.generation,
          })
          setApproval(null)
          setReadOnlyConfirmed(false)
        }
      }),
    changeDraft: (next: Editor['draft']) =>
      setEditor((current) => (current ? { ...current, draft: next } : null)),
    goToPage: (next: number) =>
      discard(() => {
        setEditor(null)
        setApproval(null)
        setPage(Math.max(0, next - 1))
      }),
    approval,
    approvalCurrent: Boolean(approvalCurrent) && currentRead(),
    readOnlyConfirmed,
    setReadOnlyConfirmed,
    requestApproval: (tool: ResearchConnectionTool) => {
      if (selected) {
        setApproval({ connector: selected, tool })
        setReadOnlyConfirmed(false)
      }
    },
    closeApproval: () => {
      setApproval(null)
      setReadOnlyConfirmed(false)
    },
  }
}

export type ResearchConnectionsController = ReturnType<typeof useResearchConnections>
