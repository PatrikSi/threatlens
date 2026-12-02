import { resolveApiErrorMessage } from '../api/errors'
import type { ResearchConnectionDraft } from './ResearchConnectionModel'
import type { ResearchConnectionsController } from './useResearchConnections'

const INPUT =
  'mt-1 block w-full rounded border border-slate/30 bg-white px-3 py-2 text-sm dark:border-cyan-900/40 dark:bg-[#072019]'
const BUTTON =
  'min-h-10 rounded border border-slate/30 px-3 py-2 text-sm font-semibold disabled:opacity-50 dark:border-white/20'

export function ResearchConnectionEditor({
  controller,
}: {
  controller: ResearchConnectionsController
}) {
  const editor = controller.editor
  if (!editor)
    return (
      <p className="rounded-lg border border-slate/20 p-4 text-sm">
        Choose a saved connection or create a new connection to review endpoint, handling scope, and
        approved tools.
      </p>
    )
  if (controller.editorHidden)
    return (
      <section
        role="alert"
        className="rounded-lg border border-amber-300 p-4 text-sm text-amber-900 dark:border-amber-700 dark:text-amber-200"
      >
        <p>
          Connection access changed. Your unsaved settings are preserved and hidden until the
          current configuration is verified.
        </p>
        {controller.selected && (
          <button type="button" className={`${BUTTON} mt-2`} onClick={controller.reloadEditor}>
            Reload verified connection
          </button>
        )}
      </section>
    )
  const draft = editor.draft
  const change = <K extends keyof ResearchConnectionDraft>(
    key: K,
    value: ResearchConnectionDraft[K],
  ) => controller.changeDraft({ ...draft, [key]: value })
  const changedRevision = editor.id && controller.selected?.revision !== editor.baseline?.revision
  const disabled = !controller.canWrite || controller.busy || !controller.writeCurrent
  return (
    <section
      className="rounded-lg border border-slate/20 bg-white/80 p-4 dark:border-cyan-900/40 dark:bg-[#041612]/90"
      aria-labelledby="research-connection-editor-heading"
    >
      <h2 id="research-connection-editor-heading" className="font-display text-lg">
        {editor.id ? 'Connection settings' : 'New connection'}
      </h2>
      {editor.baseline && (
        <p className="mt-1 text-xs text-slate dark:text-slate-300">
          Saved revision {editor.baseline.revision} ·{' '}
          {editor.baseline.credential_configured
            ? 'Encrypted bearer credential saved'
            : 'No bearer credential saved'}
        </p>
      )}
      {editor.baseline?.credential_error && (
        <p role="alert" className="mt-2 text-sm text-red-800 dark:text-red-200">
          The saved credential is unavailable. Replace or clear it before use.
        </p>
      )}
      {changedRevision && (
        <div role="status" className="mt-2 text-sm text-amber-900 dark:text-amber-200">
          <p>
            The connection has a newer saved revision. Your draft is preserved; reload before
            changing settings or tool approvals.
          </p>
          <button type="button" className={`${BUTTON} mt-2`} onClick={controller.reloadEditor}>
            Reload current connection
          </button>
        </div>
      )}
      <form
        className="mt-4 space-y-4"
        onSubmit={(event) => {
          event.preventDefault()
          if (
            !disabled &&
            controller.validation.payload &&
            controller.returnedLabelVerified &&
            !controller.ambiguousCreate
          )
            controller.save.mutate()
        }}
      >
        <fieldset disabled={disabled} className="space-y-4 disabled:opacity-70">
          <legend className="sr-only">Endpoint, credentials, and handling labels</legend>
          <label className="block text-sm font-semibold">
            Connection name
            <input
              required
              maxLength={120}
              value={draft.name}
              className={INPUT}
              onChange={(event) => change('name', event.target.value)}
            />
          </label>
          <label className="block text-sm font-semibold">
            Public HTTPS MCP endpoint
            <input
              required
              type="url"
              maxLength={2000}
              value={draft.endpoint}
              className={INPUT}
              onChange={(event) => change('endpoint', event.target.value)}
              placeholder="https://evidence.example/mcp"
              aria-describedby="research-connection-endpoint-help"
            />
          </label>
          <p
            id="research-connection-endpoint-help"
            className="text-xs text-slate dark:text-slate-300"
          >
            Use a public HTTPS endpoint without URL credentials, query parameters, or fragments. The
            server validates destination policy before any connection.
          </p>
          <label className="block text-sm font-semibold">
            MCP protocol
            <select
              value={draft.protocolVersion}
              className={INPUT}
              onChange={(event) =>
                change(
                  'protocolVersion',
                  event.target.value as ResearchConnectionDraft['protocolVersion'],
                )
              }
            >
              <option value="2026-07-28">2026-07-28 · Stateless requests</option>
              <option value="2025-11-25">2025-11-25 · Legacy session protocol</option>
            </select>
          </label>
          <p className="text-xs text-slate dark:text-slate-300">
            Discovery and execution use the selected protocol exactly. Protocol changes invalidate
            previous tool approvals and require fresh discovery.
          </p>
          {editor.id ? (
            <label className="flex items-center gap-3 text-sm font-semibold">
              <input
                type="checkbox"
                checked={draft.enabled}
                onChange={(event) => change('enabled', event.target.checked)}
              />
              Enable this connection for approved research runs
            </label>
          ) : (
            <p className="text-xs text-slate dark:text-slate-300">
              New connections are saved disabled. Enable the saved connection when its destination
              and handling scope are ready, then discover and approve the current tool schemas.
            </p>
          )}
          <label className="block text-sm font-semibold">
            Bearer credential handling
            <select
              value={draft.credentialMode}
              className={INPUT}
              onChange={(event) =>
                controller.changeDraft({
                  ...draft,
                  credentialMode: event.target.value as ResearchConnectionDraft['credentialMode'],
                  credential: '',
                })
              }
            >
              {editor.id ? (
                <>
                  <option value="retain">Retain saved credential</option>
                  <option value="clear">Clear saved credential</option>
                </>
              ) : (
                <option value="none">No credential</option>
              )}
              <option value="replace">
                {editor.id ? 'Replace bearer credential' : 'Add bearer credential'}
              </option>
            </select>
          </label>
          {draft.credentialMode === 'replace' && (
            <label className="block text-sm font-semibold">
              {editor.id ? 'Replacement bearer token' : 'Bearer token'}
              <input
                type="password"
                autoComplete="new-password"
                maxLength={4096}
                required
                value={draft.credential}
                className={INPUT}
                onChange={(event) => change('credential', event.target.value)}
                aria-describedby="research-bearer-help"
              />
              <span
                id="research-bearer-help"
                className="mt-1 block text-xs font-normal text-slate dark:text-slate-300"
              >
                Enter the raw token. The server stores it encrypted and never returns its value.
              </span>
            </label>
          )}
          {draft.credentialMode === 'clear' && (
            <p role="status" className="text-sm text-amber-900 dark:text-amber-200">
              Saving explicitly removes the encrypted credential from this connection.
            </p>
          )}
          <ResearchHandlingLabels controller={controller} />
          <ResearchReturnedEvidenceLabel controller={controller} />
        </fieldset>
        {controller.dirty && controller.validation.errors.length > 0 && (
          <div
            role="alert"
            className="rounded border border-amber-300 p-3 text-sm text-amber-900 dark:border-amber-700 dark:text-amber-200"
          >
            <ul className="list-disc space-y-1 pl-5">
              {controller.validation.errors.map((error) => (
                <li key={error}>{error}</li>
              ))}
            </ul>
          </div>
        )}
        <p className="text-xs text-slate dark:text-slate-300">
          Every saved configuration edit invalidates all tool approvals and existing run selections.
          Review and approve the current schemas again before outbound use.
        </p>
        {controller.ambiguousCreate && (
          <p role="alert" className="text-sm text-amber-900 dark:text-amber-200">
            Creation is unconfirmed. Review the refreshed connection list and choose the saved
            connection, or explicitly start a separate new connection. This draft cannot be
            submitted again.
          </p>
        )}
        {controller.canWrite && (
          <button
            type="submit"
            disabled={
              disabled ||
              !controller.validation.payload ||
              !controller.returnedLabelVerified ||
              !controller.dirty ||
              controller.ambiguousCreate
            }
            className="min-h-11 rounded bg-ink px-4 py-2 text-sm font-semibold text-white disabled:opacity-50 dark:bg-cyan dark:text-[#053c2e]"
          >
            {controller.save.isPending
              ? 'Saving connection…'
              : editor.id
                ? 'Save and invalidate tool approvals'
                : 'Save disabled connection'}
          </button>
        )}
      </form>
    </section>
  )
}

function ResearchReturnedEvidenceLabel({
  controller,
}: {
  controller: ResearchConnectionsController
}) {
  const draft = controller.editor!.draft
  const labels = controller.labels?.filter((label) => label.is_active) ?? []
  return (
    <div>
      <label className="block text-sm font-semibold">
        Returned evidence handling label
        <select
          required
          value={draft.resultHandlingLabelId}
          className={INPUT}
          disabled={
            !controller.canReadLabels ||
            controller.labelsQuery.isError ||
            controller.labelsQuery.isLoading
          }
          onChange={(event) =>
            controller.changeDraft({ ...draft, resultHandlingLabelId: event.target.value })
          }
        >
          <option value="">Choose an active handling label</option>
          {draft.resultHandlingLabelId &&
            !labels.some((label) => label.id === draft.resultHandlingLabelId) && (
              <option value={draft.resultHandlingLabelId}>Saved label requires verification</option>
            )}
          {labels.map((label) => (
            <option key={label.id} value={label.id}>
              {label.name}
            </option>
          ))}
        </select>
      </label>
      <p className="mt-1 text-xs text-slate dark:text-slate-300">
        Apply a label that covers all data accessible through this connection’s shared credential.
        Returned data is governed by this label before AI processing. The outbound allowlist above
        separately controls what may be sent to the destination.
      </p>
      <p className="mt-2 text-xs text-slate dark:text-slate-300">
        Returned evidence can appear in later tool arguments. Outbound labels must cover this tool’s
        returned evidence and every other selected tool’s evidence.
      </p>
      {draft.resultHandlingLabelId &&
        !draft.allowedLabelIds.includes(draft.resultHandlingLabelId) && (
          <p role="status" className="mt-2 text-sm text-amber-900 dark:text-amber-200">
            The outbound allowlist does not cover this connection’s returned evidence label. Its
            tools will remain unavailable for research until that label is allowed.
          </p>
        )}
      {!controller.returnedLabelVerified && (
        <p role="status" className="mt-2 text-sm text-amber-900 dark:text-amber-200">
          Choose a currently verified, active returned evidence label before saving.
        </p>
      )}
    </div>
  )
}

function ResearchHandlingLabels({ controller }: { controller: ResearchConnectionsController }) {
  const draft = controller.editor!.draft
  const labels = controller.labels
  const unavailable = draft.allowedLabelIds.filter(
    (id) => !labels?.some((label) => label.id === id),
  )
  return (
    <fieldset>
      <legend className="text-sm font-semibold">Allowed handling labels</legend>
      <p className="mt-1 text-xs text-slate dark:text-slate-300">
        Only research payloads within this allowlist may be sent to this connection. An empty
        selection blocks all runtime tool calls.
      </p>
      {!controller.canReadLabels && (
        <p className="mt-2 text-sm">
          Handling label choices require read access to access governance. Existing selections are
          retained.
        </p>
      )}
      {controller.canReadLabels && controller.labelsQuery.isLoading && (
        <p role="status" className="mt-2 text-sm">
          Loading handling labels…
        </p>
      )}
      {controller.labelsQuery.isError && (
        <p role="alert" className="mt-2 text-sm text-amber-900 dark:text-amber-200">
          {resolveApiErrorMessage(
            controller.labelsQuery.error,
            'Handling labels could not be verified. Existing selections are preserved.',
          )}{' '}
          <button
            type="button"
            className="font-semibold underline"
            onClick={() => {
              void controller.labelsQuery.refetch()
            }}
          >
            Retry handling labels
          </button>
        </p>
      )}
      {labels && (
        <div className="mt-2 max-h-60 space-y-1 overflow-auto rounded border border-slate/20 p-2 dark:border-white/10">
          {labels.map((label) => (
            <label key={label.id} className="flex items-start gap-3 p-1 text-sm">
              <input
                type="checkbox"
                className="mt-1 h-4 w-4"
                disabled={
                  controller.labelsQuery.isError ||
                  (!label.is_active && !draft.allowedLabelIds.includes(label.id))
                }
                checked={draft.allowedLabelIds.includes(label.id)}
                onChange={(event) =>
                  controller.changeDraft({
                    ...draft,
                    allowedLabelIds: event.target.checked
                      ? [...draft.allowedLabelIds, label.id]
                      : draft.allowedLabelIds.filter((id) => id !== label.id),
                  })
                }
              />
              <span>
                <span className="font-semibold">
                  {label.name}
                  {!label.is_active ? ' (inactive)' : ''}
                </span>
                <span className="block text-xs text-slate dark:text-slate-300">
                  {label.description}
                </span>
              </span>
            </label>
          ))}
        </div>
      )}
      {unavailable.length > 0 && (
        <p className="mt-2 text-xs text-amber-900 dark:text-amber-200">
          {unavailable.length} saved label selections are unavailable in the current label catalog
          and remain preserved.
        </p>
      )}
      {draft.allowedLabelIds.length > 0 && (
        <button
          type="button"
          className={`${BUTTON} mt-2`}
          onClick={() => controller.changeDraft({ ...draft, allowedLabelIds: [] })}
        >
          Clear allowed labels and block all calls
        </button>
      )}
      {draft.allowedLabelIds.length === 0 && (
        <p role="status" className="mt-2 text-sm font-semibold text-amber-900 dark:text-amber-200">
          All runtime calls are blocked until at least one handling label is allowed.
        </p>
      )}
    </fieldset>
  )
}
