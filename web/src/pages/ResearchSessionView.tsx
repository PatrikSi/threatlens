import { Link } from 'react-router-dom'
import { ConfirmDialog } from '../components/ConfirmDialog'

import { resolveApiErrorMessage } from '../api/errors'
import type { ResearchRun } from '../types/research'
import { formatDateTime } from '../utils/datetime'
import { sanitizeHref } from './dashboardContent'
import { ReportMarkdownText } from './ReportMarkdownText'
import { researchIsActive, researchScopeDescription, researchStatusLabel } from './ResearchModel'
import type { ResearchController } from './useResearchController'

const PANEL =
  'rounded-lg border border-slate/20 bg-white/80 p-3 dark:border-cyan-900/40 dark:bg-[#041612]/90 sm:p-4'
const BUTTON =
  'min-h-10 rounded border border-slate/30 px-3 py-2 text-sm font-semibold disabled:opacity-50 dark:border-white/20'

export function ResearchStatus({ status }: { status: string }) {
  const tone =
    status === 'ready' || status === 'success'
      ? 'bg-emerald-100 text-emerald-900 dark:bg-emerald-950 dark:text-emerald-200'
      : ['error', 'blocked', 'failed'].includes(status)
        ? 'bg-red-100 text-red-900 dark:bg-red-950 dark:text-red-200'
        : 'bg-slate/10 text-slate-800 dark:bg-white/10 dark:text-slate-200'
  return (
    <span className={`inline-flex shrink-0 rounded px-2 py-1 text-xs font-semibold ${tone}`}>
      {researchStatusLabel(status)}
    </span>
  )
}

export function ResearchSessionView({ controller }: { controller: ResearchController }) {
  const { session, history, run } = controller
  if (!session) return null
  return (
    <>
      <section className={PANEL} aria-labelledby="research-runs-heading">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 id="research-runs-heading" className="font-display text-lg">
              Saved runs
            </h2>
            <p className="mt-1 text-xs text-slate dark:text-slate-300">
              Session last saved {formatDateTime(session.updated_at)} · Revision {session.revision}
            </p>
          </div>
          <button
            type="button"
            className={BUTTON}
            disabled={controller.sessionQuery.isFetching || controller.runQuery.isFetching}
            onClick={controller.refreshSession}
          >
            Refresh saved status
          </button>
        </div>
        {history.length ? (
          <label className="mt-3 block text-sm font-semibold">
            Research run
            <select
              value={controller.runBelongsToSession ? (controller.selectedRunId ?? '') : ''}
              className="mt-1 block w-full rounded border border-slate/30 bg-white p-2 text-sm dark:bg-[#072019]"
              onChange={(event) => controller.selectRun(event.target.value)}
            >
              {!controller.runBelongsToSession && <option value="">Choose a saved run</option>}
              {history.map((saved) => (
                <option key={saved.id} value={saved.id}>
                  {controller.runWithdrawn(saved.id)
                    ? 'Run access requires verification'
                    : `${formatDateTime(saved.created_at)} · ${researchStatusLabel(saved.status)} · ${saved.question.slice(0, 100)}`}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <p className="mt-3 text-sm text-slate dark:text-slate-300">
            This session has no research runs yet.
          </p>
        )}
        {controller.olderRunsQuery.isError && (
          <p role="alert" className="mt-3 text-sm text-amber-900 dark:text-amber-200">
            {resolveApiErrorMessage(
              controller.olderRunsQuery.error,
              'Older research runs could not be loaded.',
            )}{' '}
            <button
              type="button"
              className="font-semibold underline"
              onClick={() => {
                void controller.olderRunsQuery.refetch()
              }}
            >
              Retry older runs
            </button>
          </p>
        )}
        <div className="mt-3 flex flex-wrap gap-2">
          {controller.nextRunCursor && (
            <button
              type="button"
              className={BUTTON}
              disabled={controller.olderRunsQuery.isFetching || !controller.sessionCurrent}
              onClick={controller.loadOlderRuns}
            >
              {controller.olderRunsQuery.isFetching ? 'Loading older runs…' : 'Load older runs'}
            </button>
          )}
          {controller.canWrite && (
            <button
              type="button"
              className={`${BUTTON} text-red-800 dark:text-red-200`}
              disabled={controller.busy || !controller.sessionCurrent || controller.activeRunExists}
              onClick={controller.requestDelete}
            >
              Delete research history
            </button>
          )}
        </div>
      </section>
      {controller.selectedRunId &&
        !controller.runBelongsToSession &&
        !controller.sessionQuery.isFetching &&
        !controller.runQuery.isFetching &&
        !controller.runQuery.isError && (
          <div role="alert" className={PANEL}>
            The selected run is not in this session. Choose a saved run to continue.
          </div>
        )}
      {!controller.runBelongsToSession && controller.sessionQuery.isFetching && (
        <p role="status" className={PANEL}>
          Refreshing saved run membership…
        </p>
      )}
      {controller.selectedRunId && controller.runQuery.isLoading && (
        <p role="status" className={PANEL}>
          Loading saved research…
        </p>
      )}
      {controller.selectedRunId && controller.runQuery.isError && (
        <div role="alert" className={`${PANEL} text-amber-900 dark:text-amber-200`}>
          <p>
            {resolveApiErrorMessage(
              controller.runQuery.error,
              'The saved research run could not be refreshed.',
            )}
            {run
              ? ' The last loaded snapshot remains visible. Actions require a successful refresh.'
              : ''}
          </p>
          <button
            type="button"
            className={`${BUTTON} mt-2`}
            onClick={() => {
              void controller.runQuery.refetch()
            }}
          >
            Retry run
          </button>
        </div>
      )}
      {run && <ResearchRunView controller={controller} run={run} />}
      <ResearchSessionDelete controller={controller} />
    </>
  )
}

function ResearchSessionDelete({ controller }: { controller: ResearchController }) {
  return (
    <ConfirmDialog
      open={Boolean(controller.deleteTarget)}
      title="Delete all history in this research session?"
      description={
        controller.deleteTarget
          ? `Delete “${controller.deleteTarget.title}” and all its saved runs, retained evidence, and tool history. This removes the entire session, including runs beyond the ${controller.deleteTarget.runs} currently loaded. This cannot be undone.`
          : undefined
      }
      confirmLabel="Delete entire research session"
      isConfirming={controller.deleteSession.isPending}
      confirmDisabled={
        !controller.canWrite ||
        !controller.sessionCurrent ||
        !controller.deleteCurrent ||
        controller.activeRunExists ||
        controller.session?.revision !== controller.deleteTarget?.revision
      }
      onCancel={controller.closeDelete}
      onConfirm={() => controller.deleteSession.mutate()}
    >
      {controller.feedback?.kind === 'error' && (
        <p role="alert" className="text-red-800 dark:text-red-200">
          {controller.feedback.message}
        </p>
      )}
    </ConfirmDialog>
  )
}

function ResearchRunView({
  controller,
  run,
}: {
  controller: ResearchController
  run: ResearchRun
}) {
  const citationTargets = new Map(
    run.evidence
      .filter((source) => /^S\d+$/.test(source.key))
      .map((source) => [source.key, `research-source-${run.id}-${run.evidence.indexOf(source)}`]),
  )
  const names = new Map(controller.capabilities?.tools.map((tool) => [tool.id, tool.name]))
  return (
    <>
      <section className={PANEL} aria-labelledby="research-run-heading">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0 flex-1">
            <h2 id="research-run-heading" className="font-display text-lg">
              Research findings
            </h2>
            <p className="mt-2 whitespace-pre-wrap break-words text-sm font-semibold">
              {run.question}
            </p>
          </div>
          <div aria-live="polite" aria-atomic="true">
            <ResearchStatus status={run.status} />
            {researchIsActive(run) && run.cancel_requested && (
              <p className="mt-1 text-xs font-semibold">Cancellation requested</p>
            )}
          </div>
        </div>
        <p className="mt-2 text-xs text-slate dark:text-slate-300">
          Last saved {formatDateTime(run.updated_at)} · Run revision {run.revision}
        </p>
        <p className="mt-2 break-words text-xs text-slate dark:text-slate-300">
          {researchScopeDescription(run.scope)}
        </p>
        {run.external_tool_ids && (
          <p className="mt-1 break-words text-xs text-slate dark:text-slate-300">
            External tools allowed for this run:{' '}
            {run.external_tool_ids.length
              ? run.external_tool_ids
                  .map((id) => names.get(id) ?? 'Previously approved tool')
                  .join(', ')
              : 'None'}
          </p>
        )}
        {run.baseline_report_id && (
          <p className="mt-1 break-all text-xs text-slate dark:text-slate-300">
            Baseline report: {run.baseline_report_id}
          </p>
        )}
        {(run.error_message || run.error_code) && (
          <div
            role="alert"
            className="mt-3 rounded border border-red-300 bg-red-50 p-3 text-sm text-red-900 dark:border-red-800 dark:bg-red-950/30 dark:text-red-200"
          >
            <p>{run.error_message ?? 'The run stopped without a completed answer.'}</p>
            {run.error_code && <p className="mt-1 text-xs">Reason: {run.error_code}</p>}
          </div>
        )}
        {run.warnings && run.warnings.length > 0 && (
          <div
            role="status"
            className="mt-3 rounded border border-amber-300 p-3 text-sm text-amber-900 dark:border-amber-700 dark:text-amber-200"
          >
            <h3 className="font-semibold">Coverage warnings</h3>
            <ul className="mt-1 list-disc space-y-1 pl-5">
              {run.warnings.map((warning, index) => (
                <li key={index}>{warning}</li>
              ))}
            </ul>
          </div>
        )}
        {run.answer_markdown ? (
          <>
            <p className="mt-4 text-xs font-semibold text-slate dark:text-slate-300">
              Model synthesis · inspect the cited evidence and coverage gaps before relying on a
              finding
            </p>
            <ReportMarkdownText value={run.answer_markdown} citationTargets={citationTargets} />
          </>
        ) : (
          <p className="mt-4 text-sm text-slate dark:text-slate-300">
            {researchIsActive(run)
              ? 'Research is in progress. Saved tool steps and evidence appear below as the worker records them.'
              : 'No answer was saved for this run. Review its tool steps and stopping reason.'}
          </p>
        )}
        <div className="mt-4 flex flex-wrap gap-2">
          {controller.canWrite && researchIsActive(run) && (
            <button
              type="button"
              className={BUTTON}
              disabled={!controller.runCurrent || controller.busy || run.cancel_requested}
              onClick={() => controller.cancelRun.mutate()}
            >
              {controller.cancelRun.isPending
                ? 'Requesting cancellation…'
                : run.cancel_requested
                  ? 'Cancellation requested'
                  : 'Cancel research run'}
            </button>
          )}
          {controller.canWrite && !researchIsActive(run) && (
            <button
              type="button"
              className={BUTTON}
              disabled={!controller.runCurrent || controller.busy}
              onClick={() => controller.resumeRun(run)}
            >
              Resume as a new run
            </button>
          )}
          {run.report_id && (
            <Link
              className={`${BUTTON} inline-flex items-center underline`}
              to={`/reporting/${encodeURIComponent(run.report_id)}`}
            >
              Open report draft
            </Link>
          )}
        </div>
      </section>
      <ResearchUsage run={run} />
      <section className={PANEL} aria-labelledby="research-steps-heading">
        <h2 id="research-steps-heading" className="font-display text-lg">
          Tool history
        </h2>
        <p className="mt-1 text-xs text-slate dark:text-slate-300">
          Saved tool requests and outcomes. Tool output is evidence to assess; it cannot grant
          permission for another action.
        </p>
        {run.steps.length ? (
          <ol className="mt-3 space-y-2">
            {[...run.steps]
              .sort((a, b) => a.position - b.position)
              .map((step) => (
                <li
                  key={step.id}
                  className="rounded border border-slate/20 p-3 dark:border-white/10"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="min-w-0 break-words text-sm font-semibold">
                      {step.position}. {names.get(step.tool) ?? researchStatusLabel(step.tool)}
                    </h3>
                    <ResearchStatus status={step.status} />
                  </div>
                  {step.output_summary && (
                    <p className="mt-2 whitespace-pre-wrap break-words text-sm">
                      {step.output_summary}
                    </p>
                  )}
                  {step.input_summary && (
                    <details className="mt-2 text-xs">
                      <summary className="cursor-pointer font-semibold">Request summary</summary>
                      <p className="mt-1 whitespace-pre-wrap break-words">{step.input_summary}</p>
                    </details>
                  )}
                  <div className="mt-2 flex flex-wrap gap-3 text-xs text-slate dark:text-slate-300">
                    {step.elapsed_ms != null && (
                      <span>{(step.elapsed_ms / 1000).toFixed(1)} seconds</span>
                    )}
                    {step.error_code && (
                      <span className="text-red-800 dark:text-red-200">
                        Reason: {step.error_code}
                      </span>
                    )}
                  </div>
                </li>
              ))}
          </ol>
        ) : (
          <p className="mt-3 text-sm text-slate dark:text-slate-300">
            No tool step has been saved yet.
          </p>
        )}
      </section>
      <section className={PANEL} aria-labelledby="research-evidence-heading">
        <h2 id="research-evidence-heading" className="font-display text-lg">
          Source evidence and citations
        </h2>
        <p className="mt-1 text-xs text-slate dark:text-slate-300">
          Passages retained for this run. Source pages and underlying records may have changed since
          retrieval.
        </p>
        {run.evidence.length ? (
          <ol className="mt-3 space-y-3">
            {run.evidence.map((source, index) => {
              const href = sanitizeHref(source.url)
              return (
                <li
                  key={`${source.key}-${index}`}
                  id={`research-source-${run.id}-${index}`}
                  tabIndex={-1}
                  className="rounded border border-slate/20 p-3 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 dark:border-white/10"
                >
                  <h3 className="break-words text-sm font-semibold">
                    [{source.key}] {source.title}
                  </h3>
                  <p className="mt-1 text-xs text-slate dark:text-slate-300">
                    {researchStatusLabel(source.source_kind)}
                    {source.published_at
                      ? ` · Published ${formatDateTime(source.published_at)}`
                      : ' · Publication date unknown'}
                  </p>
                  {source.quote ? (
                    <blockquote className="mt-2 whitespace-pre-wrap break-words border-l-2 border-slate/30 pl-3 text-sm leading-6">
                      {source.quote}
                    </blockquote>
                  ) : (
                    <p className="mt-2 text-sm text-amber-900 dark:text-amber-200">
                      No passage was retained for this source.
                    </p>
                  )}
                  {href && (
                    <a
                      className="mt-2 inline-block break-all text-sm font-semibold text-cyan-900 underline dark:text-cyan-200"
                      href={href}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      Open source page
                      <span className="sr-only"> for {source.title} (opens in a new tab)</span>
                    </a>
                  )}
                  <details className="mt-2 text-xs text-slate dark:text-slate-300">
                    <summary className="cursor-pointer font-semibold">Source provenance</summary>
                    <dl className="mt-2 space-y-1 break-all">
                      <div>
                        <dt className="inline font-semibold">Saved source revision: </dt>
                        <dd className="inline">{source.source_revision || 'Unknown'}</dd>
                      </div>
                      {source.item_id && (
                        <div>
                          <dt className="inline font-semibold">Article ID: </dt>
                          <dd className="inline">{source.item_id}</dd>
                        </div>
                      )}
                      {source.report_id && (
                        <div>
                          <dt className="inline font-semibold">Report ID: </dt>
                          <dd className="inline">{source.report_id}</dd>
                        </div>
                      )}
                    </dl>
                  </details>
                </li>
              )
            })}
          </ol>
        ) : (
          <p className="mt-3 text-sm text-slate dark:text-slate-300">
            No source evidence was saved. The run has no retained evidence to support a finding.
          </p>
        )}
      </section>
      {run.status === 'ready' && <ResearchReportActions controller={controller} run={run} />}
    </>
  )
}

function ResearchUsage({ run }: { run: ResearchRun }) {
  const metrics = [
    { label: 'Tool calls', value: run.usage.tool_calls, max: run.budget.max_steps },
    { label: 'Sources retained', value: run.evidence.length, max: run.budget.max_sources },
    { label: 'Tokens reserved', value: run.usage.tokens_reserved, max: run.budget.max_tokens },
    {
      label: 'Elapsed seconds',
      value: Math.ceil(run.usage.elapsed_ms / 1000),
      max: run.budget.max_elapsed_seconds,
    },
  ]
  return (
    <section className={PANEL} aria-labelledby="research-budget-heading">
      <h2 id="research-budget-heading" className="font-display text-lg">
        Budget and coverage
      </h2>
      <dl className="mt-3 grid grid-cols-2 gap-3 lg:grid-cols-4">
        {metrics.map(({ label, value, max }) => (
          <div
            key={label}
            className="min-w-0 rounded border border-slate/15 p-3 dark:border-white/10"
          >
            <dt className="text-xs font-semibold text-slate dark:text-slate-300">{label}</dt>
            <dd className="mt-1 break-words text-lg font-semibold tabular-nums">
              {value.toLocaleString()}{' '}
              <span className="text-xs font-normal">/ {max.toLocaleString()}</span>
              <progress
                aria-label={label}
                className="mt-2 block h-1.5 w-full accent-cyan"
                max={max}
                value={Math.min(value, max)}
              />
            </dd>
          </div>
        ))}
      </dl>
      <p className="mt-3 text-xs text-slate dark:text-slate-300">
        {run.accepted_article_count != null
          ? `${run.accepted_article_count} native articles accepted for this run. `
          : ''}
        Token reservations include capacity held for model requests. Retained evidence reflects this
        run’s bounded retrieval; it does not establish complete intelligence coverage.
      </p>
    </section>
  )
}

function ResearchReportActions({
  controller,
  run,
}: {
  controller: ResearchController
  run: ResearchRun
}) {
  const preview = controller.preview
  if (run.accepted_article_count === 0)
    return (
      <section className={PANEL} aria-labelledby="research-report-heading">
        <h2 id="research-report-heading" className="font-display text-lg">
          Create an article report
        </h2>
        <p role="status" className="mt-2 text-sm text-slate dark:text-slate-300">
          No accepted local articles; this run cannot create an article report.
        </p>
      </section>
    )
  return (
    <section className={PANEL} aria-labelledby="research-report-heading">
      <h2 id="research-report-heading" className="font-display text-lg">
        Create an article report
      </h2>
      <p className="mt-1 text-sm text-slate dark:text-slate-300">
        Generate a report from the retained native articles, using this question as its objective.
        The research answer and external tool results stay in this session. Preview the article
        sources, then queue a draft for editorial review.
      </p>
      {!controller.canWrite || !controller.canWriteReports ? (
        <p className="mt-3 text-sm text-slate dark:text-slate-300">
          Creating a report draft requires write access to research and reports.
        </p>
      ) : (
        <>
          <button
            type="button"
            className={`${BUTTON} mt-3`}
            disabled={controller.busy || !controller.runCurrent}
            onClick={() => controller.reportPreview.mutate()}
          >
            {controller.reportPreview.isPending
              ? 'Loading report preview…'
              : 'Preview article report sources'}
          </button>
          {preview && (
            <div className="mt-3 space-y-3 rounded border border-slate/20 p-3 dark:border-white/10">
              <p role="status" className="text-sm font-semibold">
                {preview.estimate.selected_source_count} selected sources ·{' '}
                {preview.estimate.omitted_source_count} omitted ·{' '}
                {preview.estimate.estimated_model_calls} estimated model calls
              </p>
              <p className="text-xs text-slate dark:text-slate-300">
                Estimated peak input:{' '}
                {(
                  preview.estimate.estimated_peak_input_tokens ??
                  preview.estimate.estimated_source_tokens
                ).toLocaleString()}{' '}
                tokens · {preview.estimate.coverage_percent}% source coverage
              </p>
              {preview.estimate.warnings.length > 0 && (
                <ul className="list-disc pl-5 text-sm text-amber-900 dark:text-amber-200">
                  {preview.estimate.warnings.map((warning, index) => (
                    <li key={index}>{warning}</li>
                  ))}
                </ul>
              )}
              <ul className="max-h-60 space-y-2 overflow-auto text-sm">
                {preview.items.map((item) => (
                  <li key={item.id} className="break-words">
                    <span className="font-semibold">{item.title}</span>
                    <span className="ml-2 text-xs">
                      {item.selected
                        ? 'Included'
                        : `Omitted${item.exclusion_reason ? `: ${item.exclusion_reason}` : ''}`}
                    </span>
                  </li>
                ))}
              </ul>
              {preview.estimate.selected_source_count === 0 && (
                <p role="status" className="text-sm text-amber-900 dark:text-amber-200">
                  No eligible report sources are available for this run.
                </p>
              )}
              <p className="rounded border border-amber-300 p-3 text-sm text-amber-900 dark:border-amber-700 dark:text-amber-200">
                Your research question becomes the report title and objective. Report drafts are
                visible to other authorized report readers; required editorial review does not make
                them private. Generation uses the accepted native articles. The research answer and
                external tool results stay in this session.
              </p>
              <button
                type="button"
                className="min-h-11 rounded bg-ink px-4 py-2 text-sm font-semibold text-white disabled:opacity-50 dark:bg-cyan dark:text-[#053c2e]"
                disabled={
                  controller.busy ||
                  !controller.runCurrent ||
                  preview.estimate.selected_source_count === 0 ||
                  Boolean(run.report_id)
                }
                onClick={() => controller.createReport.mutate()}
              >
                {controller.createReport.isPending
                  ? 'Queueing report draft…'
                  : run.report_id
                    ? 'Report draft already created'
                    : 'Generate article report draft'}
              </button>
            </div>
          )}
        </>
      )}
    </section>
  )
}
