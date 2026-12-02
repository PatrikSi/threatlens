import { ConfirmDialog } from '../components/ConfirmDialog'
import { formatDateTime } from '../utils/datetime'
import type { ResearchConnectionsController } from './useResearchConnections'

const BUTTON =
  'min-h-10 rounded border border-slate/30 px-3 py-2 text-sm font-semibold disabled:opacity-50 dark:border-white/20'

export function ResearchConnectionTools({
  controller,
}: {
  controller: ResearchConnectionsController
}) {
  const saved = controller.selected
  if (!saved || controller.editorHidden) return null
  return (
    <section
      className="rounded-lg border border-slate/20 bg-white/80 p-4 dark:border-cyan-900/40 dark:bg-[#041612]/90"
      aria-labelledby="research-approved-tools-heading"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="research-approved-tools-heading" className="font-display text-lg">
            Discovered tool schemas
          </h2>
          <p className="mt-1 text-xs text-slate dark:text-slate-300">
            Connection revision {saved.revision}. Discovery refreshes metadata and invalidates
            earlier approvals and run selections.
          </p>
        </div>
        {controller.canWrite && (
          <button
            type="button"
            className={BUTTON}
            disabled={controller.busy || controller.dirty || !controller.writeCurrent}
            onClick={() => controller.discover.mutate()}
          >
            {controller.discover.isPending ? 'Discovering tools…' : 'Discover current tools'}
          </button>
        )}
      </div>
      <p className="mt-3 text-xs text-slate dark:text-slate-300">
        Discovery connects to the saved endpoint and lists tools using protocol{' '}
        {saved.protocol_version}. Research evidence is sent only through approved tools selected for
        an authorized run.
      </p>
      {controller.dirty && (
        <p role="status" className="mt-2 text-sm text-amber-900 dark:text-amber-200">
          Save or discard connection edits before discovery or approval.
        </p>
      )}
      {saved.tools.length ? (
        <ul className="mt-3 space-y-3">
          {saved.tools.map((tool) => (
            <li key={tool.id} className="rounded border border-slate/20 p-3 dark:border-white/10">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <h3 className="min-w-0 break-words text-sm font-semibold">{tool.name}</h3>
                <span className="rounded border px-2 py-1 text-xs font-semibold">
                  {tool.approved ? 'Schema approved' : 'Approval required'}
                </span>
              </div>
              <p className="mt-2 whitespace-pre-wrap break-words text-sm">
                {tool.description || 'No description supplied by this server.'}
              </p>
              <p className="mt-2 text-xs text-slate dark:text-slate-300">
                Server read-only hint: {tool.read_only_hint ? 'Yes' : 'No'} · Approval revision{' '}
                {tool.approval_revision}
              </p>
              {tool.approved_at && (
                <p className="mt-1 text-xs text-slate dark:text-slate-300">
                  Approved {formatDateTime(tool.approved_at)}
                </p>
              )}
              {tool.approval_block_reason && (
                <p className="mt-2 break-words text-sm text-amber-900 dark:text-amber-200">
                  Approval blocked: {tool.approval_block_reason}
                </p>
              )}
              {tool.connector_revision !== saved.revision && (
                <p className="mt-2 text-sm text-amber-900 dark:text-amber-200">
                  This schema was discovered for an earlier connection revision. Discover the
                  current endpoint before approving it.
                </p>
              )}
              <details className="mt-2 text-xs">
                <summary className="cursor-pointer font-semibold">
                  Full discovered tool definition and digest
                </summary>
                <p className="mt-2 break-all font-mono">{tool.schema_digest}</p>
                <pre
                  tabIndex={0}
                  aria-label={`Full discovered tool definition for ${tool.name}`}
                  className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap break-words rounded bg-slate/5 p-3 dark:bg-white/5"
                >
                  {JSON.stringify(tool.definition ?? tool.input_schema, null, 2)}
                </pre>
              </details>
              {controller.canWrite && (
                <div className="mt-3 flex flex-wrap gap-2">
                  {tool.approved ? (
                    <button
                      type="button"
                      className={BUTTON}
                      disabled={controller.busy || controller.dirty || !controller.writeCurrent}
                      onClick={() =>
                        controller.approve.mutate({ connector: saved, tool, approved: false })
                      }
                    >
                      Revoke tool approval
                    </button>
                  ) : (
                    <button
                      type="button"
                      className={BUTTON}
                      disabled={
                        controller.busy ||
                        controller.dirty ||
                        !controller.writeCurrent ||
                        tool.connector_revision !== saved.revision ||
                        !tool.read_only_hint ||
                        Boolean(tool.approval_block_reason)
                      }
                      onClick={() => controller.requestApproval(tool)}
                    >
                      Review and approve tool
                    </button>
                  )}
                </div>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-3 text-sm text-slate dark:text-slate-300">
          No tools are saved for this connection. Discover its current metadata, then review each
          eligible schema.
        </p>
      )}
      <ResearchToolApproval controller={controller} />
    </section>
  )
}

function ResearchToolApproval({ controller }: { controller: ResearchConnectionsController }) {
  const pending = controller.approval
  return (
    <ConfirmDialog
      open={Boolean(pending)}
      title="Approve a read-only research tool?"
      description={
        pending
          ? `Authorize ${pending.tool.name} on ${pending.connector.endpoint} for explicitly opted-in research runs. This approval is bound to the displayed schema and connection revision ${pending.connector.revision}.`
          : undefined
      }
      confirmLabel="Approve reviewed tool"
      confirmTone="primary"
      isConfirming={controller.approve.isPending}
      confirmDisabled={
        !controller.canWrite ||
        !controller.writeCurrent ||
        !controller.approvalCurrent ||
        !controller.readOnlyConfirmed ||
        controller.dirty ||
        Boolean(pending?.tool.approval_block_reason) ||
        !pending?.tool.read_only_hint
      }
      onCancel={controller.closeApproval}
      onConfirm={() => {
        if (pending) controller.approve.mutate({ ...pending, approved: true })
      }}
    >
      {pending && (
        <div className="space-y-3">
          <p className="break-all text-xs">
            <span className="font-semibold">Schema digest: </span>
            {pending.tool.schema_digest}
          </p>
          <p className="text-xs font-semibold">Full discovered tool definition</p>
          <pre
            tabIndex={0}
            aria-label="Full discovered tool definition awaiting approval"
            className="max-h-64 overflow-auto whitespace-pre-wrap break-words rounded border border-slate/20 p-3 text-xs"
          >
            {JSON.stringify(pending.tool.definition ?? pending.tool.input_schema, null, 2)}
          </pre>
          <p className="text-xs">
            Tool descriptions and schema text come from the external server. Review their behavior
            and destination before granting access.
          </p>
          <label className="flex items-start gap-3 text-sm">
            <input
              type="checkbox"
              checked={controller.readOnlyConfirmed}
              disabled={controller.approve.isPending}
              className="mt-1 h-4 w-4 shrink-0"
              onChange={(event) => controller.setReadOnlyConfirmed(event.target.checked)}
            />
            <span>
              I reviewed this tool and its schema, and authorize it only for read-only evidence
              retrieval.
            </span>
          </label>
          {!controller.approvalCurrent && (
            <p role="alert" className="text-amber-900 dark:text-amber-200">
              Connection or approval access changed. Close this dialog and review the current saved
              schema.
            </p>
          )}
          {controller.feedback?.kind === 'error' && (
            <p role="alert" className="text-red-800 dark:text-red-200">
              {controller.feedback.message}
            </p>
          )}
        </div>
      )}
    </ConfirmDialog>
  )
}
