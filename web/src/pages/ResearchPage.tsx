import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'

import { resolveApiErrorMessage } from '../api/errors'
import { formatDateTime } from '../utils/datetime'
import { ResearchComposer } from './ResearchComposer'
import { ResearchSessionView, ResearchStatus } from './ResearchSessionView'
import { useResearchController, type ResearchController } from './useResearchController'
import { researchIsActive } from './ResearchModel'

const PANEL =
  'rounded-lg border border-slate/20 bg-white/80 p-3 dark:border-cyan-900/40 dark:bg-[#041612]/90 sm:p-4'
const BUTTON =
  'min-h-10 rounded border border-slate/30 px-3 py-2 text-sm font-semibold disabled:opacity-50 dark:border-white/20'

export function ResearchPage() {
  const { sessionId } = useParams<{ sessionId: string }>()
  return sessionId ? (
    <ResearchSessionWorkspace key={sessionId} sessionId={sessionId} />
  ) : (
    <ResearchLibraryWorkspace />
  )
}

function ResearchLibraryWorkspace() {
  const controller = useResearchController()
  const { library, libraryQuery } = controller
  return (
    <div className="space-y-4">
      {controller.discardDialog}
      <ResearchHeader controller={controller} />
      <ResearchFeedback controller={controller} />
      {controller.canWrite && (
        <section className={PANEL} aria-labelledby="research-create-heading">
          <h2 id="research-create-heading" className="font-display text-lg">
            Create a research session
          </h2>
          <p className="mt-1 text-sm text-slate dark:text-slate-300">
            Save a workspace for a question and its follow-up runs. Creating a session does not call
            a model.
          </p>
          <form
            className="mt-3 flex flex-wrap items-end gap-3"
            onSubmit={(event) => {
              event.preventDefault()
              if (!controller.busy) controller.createSession.mutate(controller.title)
            }}
          >
            <label className="min-w-0 flex-1 text-sm font-semibold">
              Session title (optional)
              <input
                maxLength={160}
                value={controller.title}
                disabled={controller.busy}
                onChange={(event) => controller.setTitle(event.target.value)}
                className="mt-1 block w-full rounded border border-slate/30 bg-white px-3 py-2 text-sm dark:bg-[#072019]"
                placeholder="Campaign research"
              />
            </label>
            <button
              type="submit"
              className="min-h-11 rounded bg-ink px-4 py-2 text-sm font-semibold text-white disabled:opacity-50 dark:bg-cyan dark:text-[#053c2e]"
              disabled={
                controller.busy ||
                !controller.capabilitiesVerified ||
                !controller.capabilities?.enabled
              }
            >
              {controller.createSession.isPending ? 'Creating session…' : 'Create session'}
            </button>
          </form>
        </section>
      )}
      <section className={PANEL} aria-labelledby="research-sessions-heading">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 id="research-sessions-heading" className="font-display text-lg">
            Research sessions
          </h2>
          <button
            type="button"
            className={BUTTON}
            onClick={controller.refreshLibrary}
            disabled={libraryQuery.isFetching}
          >
            Refresh sessions
          </button>
        </div>
        {libraryQuery.isLoading && (
          <p role="status" className="mt-3 text-sm">
            Loading research sessions…
          </p>
        )}
        {libraryQuery.isError && (
          <div role="alert" className="mt-3 text-sm text-amber-900 dark:text-amber-200">
            <p>
              {resolveApiErrorMessage(libraryQuery.error, 'Research sessions could not be loaded.')}
              {library ? ' The last loaded page remains visible.' : ''}
            </p>
            <button
              type="button"
              className={`${BUTTON} mt-2`}
              onClick={() => {
                void libraryQuery.refetch()
              }}
            >
              Retry sessions
            </button>
          </div>
        )}
        {library && library.items.length > 0 && (
          <ul className="mt-3 divide-y divide-slate/15 dark:divide-white/10">
            {library.items.map((session) => (
              <li key={session.id}>
                <Link
                  to={`/research/${encodeURIComponent(session.id)}`}
                  className="flex min-h-16 flex-wrap items-start justify-between gap-3 rounded px-1 py-3 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2"
                >
                  <span className="min-w-0 flex-1">
                    <span className="block break-words text-sm font-semibold text-cyan-900 underline dark:text-cyan-200">
                      {session.title || 'Untitled research session'}
                    </span>
                    <span className="mt-1 block text-xs text-slate dark:text-slate-300">
                      Last saved {formatDateTime(session.updated_at)}
                    </span>
                  </span>
                  {session.latest_run_status ? (
                    <ResearchStatus status={session.latest_run_status} />
                  ) : (
                    <span className="text-xs text-slate dark:text-slate-300">No runs</span>
                  )}
                </Link>
              </li>
            ))}
          </ul>
        )}
        {library && !library.items.length && !libraryQuery.isError && (
          <p className="mt-3 text-sm text-slate dark:text-slate-300">
            No saved research sessions are available to your account.
          </p>
        )}
        <nav
          aria-label="Research session pages"
          className="mt-3 flex flex-wrap items-center justify-between gap-3 border-t border-slate/15 pt-3 text-xs dark:border-white/10"
        >
          <p role="status">
            Page {controller.libraryPage}
            {libraryQuery.isFetching ? ' · Refreshing…' : ''}
          </p>
          <div className="flex gap-2">
            <button
              type="button"
              className={BUTTON}
              disabled={controller.libraryPage === 1 || libraryQuery.isFetching}
              onClick={controller.previousPage}
            >
              Previous sessions
            </button>
            <button
              type="button"
              className={BUTTON}
              disabled={!library?.next_cursor || libraryQuery.isFetching || libraryQuery.isError}
              onClick={controller.nextPage}
            >
              Next sessions
            </button>
          </div>
        </nav>
      </section>
    </div>
  )
}

function ResearchSessionWorkspace({ sessionId }: { sessionId: string }) {
  const controller = useResearchController(sessionId)
  const initialRunSettled = Boolean(
    controller.session && (!controller.selectedRunId || !controller.runQuery.isLoading),
  )
  const [composerRevealed, setComposerRevealed] = useState(false)
  useEffect(() => {
    if (initialRunSettled) setComposerRevealed(true)
  }, [initialRunSettled])
  return (
    <div className="space-y-4">
      {controller.discardDialog}
      <ResearchHeader controller={controller} sessionWorkspace />
      <ResearchFeedback controller={controller} />
      <ResearchStopFallback controller={controller} />
      {controller.sessionQuery.isLoading && (
        <p role="status" className={PANEL}>
          Loading research session…
        </p>
      )}
      {controller.sessionQuery.isError && (
        <div role="alert" className={`${PANEL} text-amber-900 dark:text-amber-200`}>
          <p>
            {resolveApiErrorMessage(
              controller.sessionQuery.error,
              'The research session could not be loaded.',
            )}
            {controller.session
              ? ' The last loaded snapshot remains visible. Actions require a successful refresh.'
              : ''}
          </p>
          <button
            type="button"
            className={`${BUTTON} mt-2`}
            onClick={() => {
              void controller.sessionQuery.refetch()
            }}
          >
            Retry session
          </button>
        </div>
      )}
      {controller.session && (
        <>
          <ResearchSessionView controller={controller} />
          {/* Avoid moving an already-visible form below the initial saved findings. Once
              revealed, keep it mounted through later run reads to preserve the draft and focus. */}
          {(composerRevealed || initialRunSettled) && <ResearchComposer controller={controller} />}
        </>
      )}
    </div>
  )
}

function ResearchStopFallback({ controller }: { controller: ResearchController }) {
  const saved = controller.stopStatus.data
  if (controller.run) return null
  if (controller.stopStatus.query.isLoading)
    return (
      <p role="status" className={PANEL}>
        Verifying saved run status…
      </p>
    )
  if (!saved && !controller.stopStatus.query.isError) return null
  return (
    <section className={PANEL} aria-labelledby="research-stop-heading">
      <h2 id="research-stop-heading" className="font-display text-lg">
        Saved run status
      </h2>
      <p className="mt-2 text-sm">
        Research evidence is unavailable in this view. The owner can stop this saved run using its
        verified status.
      </p>
      {controller.stopStatus.query.isError && (
        <p role="alert" className="mt-2 text-sm text-amber-900 dark:text-amber-200">
          {resolveApiErrorMessage(
            controller.stopStatus.query.error,
            'The saved run status could not be verified.',
          )}{' '}
          <button
            type="button"
            className="font-semibold underline"
            onClick={() => {
              void controller.stopStatus.query.refetch()
            }}
          >
            Retry saved run status
          </button>
        </p>
      )}
      {saved && (
        <>
          <p className="mt-2 break-all text-xs">Run {saved.id}</p>
          <div className="mt-2">
            <ResearchStatus status={saved.status} />
            {saved.cancel_requested && (
              <p className="mt-1 text-xs font-semibold">Cancellation requested</p>
            )}
          </div>
          {controller.canCancelOwnRun && researchIsActive(saved) && (
            <button
              type="button"
              className={`${BUTTON} mt-3`}
              disabled={
                controller.busy || controller.stopStatus.query.isError || saved.cancel_requested
              }
              onClick={() => controller.cancelRun.mutate()}
            >
              {saved.cancel_requested ? 'Cancellation requested' : 'Stop saved research run'}
            </button>
          )}
        </>
      )}
    </section>
  )
}

function ResearchHeader({
  controller,
  sessionWorkspace = false,
}: {
  controller: ResearchController
  sessionWorkspace?: boolean
}) {
  return (
    <header className={PANEL}>
      {sessionWorkspace && (
        <Link
          to="/research"
          className="text-xs font-semibold text-cyan-900 underline dark:text-cyan-200"
        >
          All research sessions
        </Link>
      )}
      <h1 className="mt-1 break-words font-display text-2xl">
        {controller.session?.title || 'Research assistant'}
      </h1>
      <p className="mt-1 text-sm text-slate dark:text-slate-300">
        Investigate collected intelligence with bounded tools, retained evidence, and sourced
        findings.
      </p>
      {controller.capabilitiesQuery.isLoading && (
        <p role="status" className="mt-2 text-sm">
          Loading research capabilities…
        </p>
      )}
      {controller.capabilitiesQuery.isError && (
        <div role="alert" className="mt-2 text-sm text-amber-900 dark:text-amber-200">
          <p>
            {resolveApiErrorMessage(
              controller.capabilitiesQuery.error,
              'Research capabilities could not be verified.',
            )}
          </p>
          <button
            type="button"
            className="mt-1 font-semibold underline"
            onClick={() => {
              void controller.capabilitiesQuery.refetch()
            }}
          >
            Retry capabilities
          </button>
        </div>
      )}
      {controller.capabilities && !controller.capabilities.enabled && (
        <p role="status" className="mt-2 text-sm text-amber-900 dark:text-amber-200">
          Research is disabled. Saved sessions are available for review when permitted.
        </p>
      )}
      {controller.capabilities && !controller.canWrite && (
        <p className="mt-2 text-sm text-slate dark:text-slate-300">
          Research is read-only for your account.
        </p>
      )}
    </header>
  )
}

function ResearchFeedback({ controller }: { controller: ResearchController }) {
  const feedback = controller.feedback
  if (!feedback) return null
  return (
    <div
      role={feedback.kind === 'error' ? 'alert' : 'status'}
      className={`${PANEL} text-sm ${feedback.kind === 'error' ? 'text-red-900 dark:text-red-200' : ''}`}
    >
      <p>{feedback.message}</p>
      {feedback.reportId && (
        <Link
          className="mt-2 inline-block font-semibold text-cyan-900 underline dark:text-cyan-200"
          to={`/reporting/${encodeURIComponent(feedback.reportId)}`}
        >
          Open report draft
        </Link>
      )}
    </div>
  )
}
