import type { ResearchController } from './useResearchController'
import { RESEARCH_BUDGET_FIELDS } from './ResearchModel'
import { ExportMultiSelect } from './ExportMultiSelect'
import { ResearchBaselinePicker } from './ResearchBaselinePicker'

const INPUT =
  'mt-1 block w-full rounded border border-slate/30 bg-white px-3 py-2 text-sm dark:border-cyan-900/40 dark:bg-[#072019]'

export function ResearchComposer({ controller }: { controller: ResearchController }) {
  const { draft, setDraft, capabilities } = controller
  if (!capabilities || !controller.canWrite) return null
  if (controller.draftRequiresVerification)
    return (
      <section
        role="alert"
        className="rounded-lg border border-amber-300 p-4 text-sm text-amber-900 dark:border-amber-700 dark:text-amber-200"
      >
        <p>
          Your question includes content copied from a run whose access needs verification. Verify
          that run to continue editing, or discard the copied draft.
        </p>
        <div className="mt-3 flex flex-wrap gap-3">
          <button
            type="button"
            className="rounded border px-3 py-2 font-semibold"
            onClick={controller.verifyDraftOrigin}
          >
            Verify source run
          </button>
          <button
            type="button"
            className="rounded border px-3 py-2 font-semibold"
            onClick={controller.resetDraft}
          >
            Discard copied draft
          </button>
        </div>
      </section>
    )
  const change = <K extends keyof typeof draft>(key: K, value: (typeof draft)[K]) =>
    setDraft((current) => ({ ...current, [key]: value }))
  const blocked =
    !controller.sessionCurrent ||
    !controller.capabilitiesVerified ||
    !capabilities.enabled ||
    !capabilities.ai_configured ||
    controller.activeRunExists
  const externalTools = capabilities.tools.filter((tool) => tool.external)
  const selectedFeedIds = draft.feedIds
    .split(',')
    .map((id) => id.trim())
    .filter(Boolean)
  const unlistedFeedCount = capabilities.feeds
    ? selectedFeedIds.filter((id) => !capabilities.feeds!.some((feed) => feed.id === id)).length
    : 0
  return (
    <section
      aria-labelledby="research-question-heading"
      className="rounded-lg border border-slate/20 bg-white/80 p-3 dark:border-cyan-900/40 dark:bg-[#041612]/90 sm:p-4"
    >
      <h2 id="research-question-heading" className="font-display text-lg">
        {controller.history.length ? 'Ask a follow-up question' : 'Start research'}
      </h2>
      <p id="research-start-help" className="mt-1 text-sm text-slate dark:text-slate-300">
        Research starts when you submit a question. Each follow-up starts an independent bounded
        run; earlier answers are not included automatically. Select a baseline report when report
        context is needed. Each run saves its evidence and tool history within the limits below.
      </p>
      <p id="research-history-help" className="mt-2 text-sm text-slate dark:text-slate-300">
        Authorized AI administrators can inspect retained model requests and responses. Deleting
        a research session does not remove that operational history. Handling labels apply.
      </p>
      {!capabilities.ai_configured && (
        <p role="status" className="mt-2 text-sm text-amber-900 dark:text-amber-200">
          Configure an AI provider before starting research.
        </p>
      )}
      {!capabilities.enabled && (
        <p role="status" className="mt-2 text-sm text-amber-900 dark:text-amber-200">
          Research is disabled in this deployment.
        </p>
      )}
      {controller.activeRunExists && (
        <p role="status" className="mt-2 text-sm text-amber-900 dark:text-amber-200">
          A run is still active in this session. Wait for it to finish or request cancellation
          before starting another run.
        </p>
      )}
      {!controller.sessionCurrent && (
        <p role="status" className="mt-2 text-sm text-amber-900 dark:text-amber-200">
          Refresh the saved session before starting another run. Your question is preserved.
        </p>
      )}
      <form
        className="mt-4 space-y-4"
        onSubmit={(event) => {
          event.preventDefault()
          if (!blocked && !controller.busy && controller.validation.request)
            controller.createRun.mutate(structuredClone(draft))
        }}
      >
        <fieldset disabled={controller.busy || blocked} className="space-y-4 disabled:opacity-70">
          <legend className="sr-only">Research question and limits</legend>
          <label className="block text-sm font-semibold">
            Research question
            <textarea
              rows={4}
              required
              maxLength={6000}
              value={draft.question}
              className={INPUT}
              aria-describedby="research-start-help research-history-help"
              onChange={(event) => change('question', event.target.value)}
              placeholder="What does the collected evidence show about this campaign, and where are the gaps?"
            />
          </label>
          <label className="block text-sm font-semibold">
            Source search
            <input
              type="search"
              maxLength={200}
              value={draft.query}
              className={INPUT}
              onChange={(event) => change('query', event.target.value)}
              placeholder="Optional words to narrow the collected sources"
            />
          </label>
          {capabilities.feeds && (
            <div
              onKeyDown={(event) => {
                if (
                  event.key === 'Enter' &&
                  event.target instanceof HTMLInputElement &&
                  event.target.type === 'search'
                )
                  event.preventDefault()
              }}
            >
              <ExportMultiSelect
                id="research-feed-options"
                label="Source feeds"
                entries={capabilities.feeds}
                selectedIds={selectedFeedIds}
                onChange={(ids) => change('feedIds', ids.join(', '))}
                emptyMessage={
                  capabilities.feeds.length
                    ? 'No accessible feeds match this search.'
                    : 'No feed choices are available to this account.'
                }
              />
              <p className="mt-1 text-xs text-slate dark:text-slate-300">
                Leave the selection empty to include all accessible feeds.
                {capabilities.feeds_truncated
                  ? ' The chooser shows the first 100 accessible feeds; additional exact IDs can be entered in advanced scope.'
                  : ''}
                {unlistedFeedCount > 0
                  ? ` ${unlistedFeedCount} saved selections are outside this list; review them in advanced scope.`
                  : ''}
              </p>
            </div>
          )}
          <details className="rounded border border-slate/20 p-3 dark:border-white/10">
            <summary className="cursor-pointer text-sm font-semibold">
              Date range and exact source scope
            </summary>
            <p className="mt-2 text-xs text-slate dark:text-slate-300">
              Empty scope fields allow all sources available to your account. Selected conditions
              apply together. Dates use UTC.
            </p>
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <label className="text-sm font-semibold">
                From (UTC)
                <input
                  value={draft.since}
                  className={INPUT}
                  onChange={(event) => change('since', event.target.value)}
                  placeholder="2026-12-01T00:00:00Z"
                  aria-describedby="research-date-help"
                />
              </label>
              <label className="text-sm font-semibold">
                Until (UTC)
                <input
                  value={draft.until}
                  className={INPUT}
                  onChange={(event) => change('until', event.target.value)}
                  placeholder="2026-12-02T23:59:59Z"
                  aria-describedby="research-date-help"
                />
              </label>
            </div>
            <p id="research-date-help" className="mt-1 text-xs text-slate dark:text-slate-300">
              Use an ISO timestamp ending in Z, or a date such as 2026-12-01 (midnight UTC).
            </p>
            <details className="mt-3">
              <summary className="cursor-pointer text-xs font-semibold">
                Exact source IDs (advanced)
                {selectedFeedIds.length || draft.itemIds.trim() ? ' · Active filters' : ''}
              </summary>
              <div className="mt-2 grid gap-3 sm:grid-cols-2">
                <label className="text-sm font-semibold">
                  Feed IDs
                  <input
                    value={draft.feedIds}
                    className={INPUT}
                    onChange={(event) => change('feedIds', event.target.value)}
                    placeholder="Optional comma-separated feed IDs"
                    aria-describedby="research-scope-id-help"
                  />
                </label>
                <label className="text-sm font-semibold">
                  Article IDs
                  <input
                    value={draft.itemIds}
                    className={INPUT}
                    onChange={(event) => change('itemIds', event.target.value)}
                    placeholder="Optional comma-separated article IDs"
                    aria-describedby="research-scope-id-help"
                  />
                </label>
              </div>
              <p
                id="research-scope-id-help"
                className="mt-2 text-xs text-slate dark:text-slate-300"
              >
                Use exact feed or article IDs, separated by commas. Select at most 50 feeds and 30
                articles. Leave blank for all accessible feeds or articles.
              </p>
            </details>
          </details>
          <ResearchBaselinePicker
            value={draft.baselineReportId}
            onChange={(id) => change('baselineReportId', id)}
            canRead={controller.canReadReports}
            disabled={controller.busy || blocked}
          />
          <fieldset>
            <legend className="text-sm font-semibold">Run budget</legend>
            <p className="mt-1 text-xs text-slate dark:text-slate-300">
              The worker stops when a limit is reached. A budget is a ceiling; useful coverage
              depends on the available sources.
            </p>
            <div className="mt-2 grid grid-cols-2 gap-3 lg:grid-cols-4">
              {RESEARCH_BUDGET_FIELDS.map(({ field, key, label, min }) => (
                <label key={field} className="text-xs font-semibold">
                  {label}
                  <input
                    type="number"
                    inputMode="numeric"
                    min={min}
                    max={capabilities.limits[key]}
                    step={1}
                    required
                    value={draft[field]}
                    className={INPUT}
                    onChange={(event) => change(field, event.target.value)}
                  />
                </label>
              ))}
            </div>
          </fieldset>
          <fieldset className="rounded border border-slate/20 p-3 dark:border-white/10">
            <legend className="px-1 text-sm font-semibold">
              Approved external tools · opt in for this run
            </legend>
            <p className="text-xs text-slate dark:text-slate-300">
              Selected tools can receive research queries and the evidence needed for their request.
              Review each destination before allowing it.
            </p>
            {externalTools.length ? (
              <div className="mt-2 space-y-2">
                {externalTools.map((tool) => (
                  <label
                    key={tool.id}
                    className="flex items-start gap-3 rounded border border-slate/15 p-2 dark:border-white/10"
                  >
                    <input
                      type="checkbox"
                      checked={draft.externalToolIds.includes(tool.id)}
                      disabled={
                        !draft.externalToolIds.includes(tool.id) &&
                        draft.externalToolIds.length >= 8
                      }
                      className="mt-1 h-4 w-4 shrink-0 accent-cyan"
                      onChange={() =>
                        change(
                          'externalToolIds',
                          draft.externalToolIds.includes(tool.id)
                            ? draft.externalToolIds.filter((id) => id !== tool.id)
                            : [...draft.externalToolIds, tool.id],
                        )
                      }
                    />
                    <span className="min-w-0">
                      <span className="block break-words text-sm font-semibold">{tool.name}</span>
                      <span className="block break-words text-xs text-slate dark:text-slate-300">
                        {tool.description}
                      </span>
                      {tool.result_handling_label_name && (
                        <span className="mt-1 block text-xs font-semibold">
                          Returned evidence: {tool.result_handling_label_name}
                        </span>
                      )}
                    </span>
                  </label>
                ))}
              </div>
            ) : (
              <p className="mt-2 text-sm text-slate dark:text-slate-300">
                No external tools are approved for this account.
              </p>
            )}
            {draft.externalToolIds
              .filter((id) => !externalTools.some((tool) => tool.id === id))
              .map((id) => (
                <div key={id} role="alert" className="mt-2 text-sm text-red-800 dark:text-red-200">
                  An opted-in tool is no longer available.{' '}
                  <button
                    type="button"
                    className="underline"
                    onClick={() =>
                      change(
                        'externalToolIds',
                        draft.externalToolIds.filter((value) => value !== id),
                      )
                    }
                  >
                    Remove unavailable tool
                  </button>
                </div>
              ))}
          </fieldset>
          {capabilities.tools.some((tool) => !tool.external) && (
            <details className="text-xs text-slate dark:text-slate-300">
              <summary className="cursor-pointer font-semibold">
                Available native read tools
              </summary>
              <ul className="mt-2 list-disc space-y-1 pl-5">
                {capabilities.tools
                  .filter((tool) => !tool.external)
                  .map((tool) => (
                    <li key={tool.id}>
                      <span className="font-semibold">{tool.name}: </span>
                      {tool.description}
                    </li>
                  ))}
              </ul>
            </details>
          )}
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
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate/15 pt-3 dark:border-white/10">
          <p className="text-xs text-slate dark:text-slate-300">
            {controller.dirty
              ? 'Unsaved question · preserved if submission fails'
              : 'Question and tool consent are required for each new run.'}
          </p>
          <div className="flex gap-2">
            {controller.dirty && (
              <button
                type="button"
                className="min-h-11 rounded border border-slate/30 px-3 py-2 text-sm font-semibold disabled:opacity-50"
                disabled={controller.busy}
                onClick={controller.resetDraft}
              >
                Clear question draft
              </button>
            )}
            <button
              type="submit"
              disabled={blocked || controller.busy || !controller.validation.request}
              className="min-h-11 rounded bg-ink px-4 py-2 text-sm font-semibold text-white disabled:opacity-50 dark:bg-cyan dark:text-[#053c2e]"
            >
              {controller.createRun.isPending ? 'Starting research…' : 'Start research run'}
            </button>
          </div>
        </div>
      </form>
    </section>
  )
}
