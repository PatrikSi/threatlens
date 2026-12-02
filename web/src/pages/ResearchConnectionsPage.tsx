import { resolveApiErrorMessage } from '../api/errors'
import { SettingsPageHeader, SettingsReadOnlyNotice } from '../components/SettingsPageHeader'
import { formatDateTime } from '../utils/datetime'
import { ResearchConnectionEditor } from './ResearchConnectionEditor'
import { ResearchConnectionTools } from './ResearchConnectionTools'
import { useResearchConnections } from './useResearchConnections'

const BUTTON =
  'min-h-10 rounded border border-slate/30 px-3 py-2 text-sm font-semibold disabled:opacity-50 dark:border-white/20'

export function ResearchConnectionsPage() {
  const controller = useResearchConnections()
  const { data, query } = controller
  return (
    <div className="space-y-4">
      {controller.discardDialog}
      <SettingsPageHeader
        title="Research tools"
        scope="Organization"
        description="Configure approved external MCP destinations, review tool schemas, and bound the handling labels that may leave ThreatLens."
        actions={
          <button
            type="button"
            className={BUTTON}
            disabled={query.isFetching}
            onClick={controller.refresh}
          >
            Refresh connections
          </button>
        }
      >
        <div className="space-y-2 py-3">
          <p className="text-xs text-slate dark:text-slate-300">
            External execution requires the deployment feature to be enabled, a current explicit
            tool approval, and an analyst’s opt-in for each run. Connector credentials remain on the
            server.
          </p>
          {!controller.canWrite && (
            <SettingsReadOnlyNotice permission="administrator access and permission to manage integrations" />
          )}
        </div>
      </SettingsPageHeader>
      {!controller.canRead && (
        <p role="alert" className="rounded border border-amber-300 p-3 text-sm">
          Administrator access and read permission for integrations are required to view these
          connections.
        </p>
      )}
      {controller.feedback && (
        <div
          role={controller.feedback.kind === 'error' ? 'alert' : 'status'}
          className={`rounded border p-3 text-sm ${controller.feedback.kind === 'error' ? 'border-red-300 text-red-900 dark:text-red-200' : 'border-slate/20'}`}
        >
          {controller.feedback.message}
        </div>
      )}
      {query.isLoading && (
        <p role="status" className="rounded border border-slate/20 p-4 text-sm">
          Loading research connections…
        </p>
      )}
      {query.isError && (
        <div
          role="alert"
          className="rounded border border-amber-300 p-3 text-sm text-amber-900 dark:text-amber-200"
        >
          <p>
            {resolveApiErrorMessage(query.error, 'Research connections could not be verified.')}
            {data
              ? ' The last loaded configuration remains visible. Actions require a successful refresh.'
              : ''}
          </p>
          <button
            type="button"
            className={`${BUTTON} mt-2`}
            onClick={() => {
              void query.refetch()
            }}
          >
            Retry connections
          </button>
        </div>
      )}
      {data && (
        <div className="grid items-start gap-4 xl:grid-cols-[320px_minmax(0,1fr)]">
          <section
            className="rounded-lg border border-slate/20 bg-white/80 p-3 dark:border-cyan-900/40 dark:bg-[#041612]/90"
            aria-labelledby="research-connections-heading"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 id="research-connections-heading" className="font-display text-lg">
                Saved connections
              </h2>
              {controller.canWrite && (
                <button
                  type="button"
                  className={BUTTON}
                  disabled={controller.busy || query.isError}
                  onClick={controller.createDraft}
                >
                  New connection
                </button>
              )}
            </div>
            <ul className="mt-3 space-y-2">
              {data.items.map((connection) => (
                <li key={connection.id}>
                  <button
                    type="button"
                    className={`w-full rounded border p-3 text-left disabled:opacity-50 ${controller.editor?.id === connection.id ? 'border-cyan bg-cyan/5' : 'border-slate/20 dark:border-white/10'}`}
                    disabled={controller.busy || query.isError}
                    onClick={() => controller.choose(connection)}
                  >
                    <span className="block break-words text-sm font-semibold">
                      {connection.name}
                    </span>
                    <span className="mt-1 block break-all text-xs text-slate dark:text-slate-300">
                      {connection.endpoint}
                    </span>
                    <span className="mt-2 block text-xs font-semibold">
                      {connection.enabled ? 'Enabled' : 'Disabled'} ·{' '}
                      {connection.tools.filter((tool) => tool.approved).length} approved tools
                    </span>
                    <span className="mt-1 block text-xs text-slate dark:text-slate-300">
                      Last saved {formatDateTime(connection.updated_at)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
            {!data.items.length && (
              <p className="mt-3 text-sm text-slate dark:text-slate-300">
                No external research connections are configured.
              </p>
            )}
            <nav
              aria-label="Research connection pages"
              className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate/20 pt-3 text-xs"
            >
              <span>
                {data.total} total · Page {controller.page}
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  className={BUTTON}
                  disabled={controller.page === 1 || query.isFetching || controller.busy}
                  onClick={() => controller.goToPage(controller.page - 1)}
                >
                  Previous connections
                </button>
                <button
                  type="button"
                  className={BUTTON}
                  disabled={
                    data.offset + data.limit >= data.total ||
                    query.isFetching ||
                    query.isError ||
                    controller.busy
                  }
                  onClick={() => controller.goToPage(controller.page + 1)}
                >
                  Next connections
                </button>
              </div>
            </nav>
          </section>
          <div className="min-w-0 space-y-4">
            <ResearchConnectionEditor controller={controller} />
            <ResearchConnectionTools controller={controller} />
          </div>
        </div>
      )}
    </div>
  )
}
