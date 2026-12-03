# AI workflow recovery

ThreatLens records accepted article enrichment, article reprocessing, and daily briefing work in PostgreSQL before publishing it to Celery. Keep the maintenance worker running: `app.tasks.ai_workflow_tasks.dispatch_pending_ai_workflows` runs every 30 seconds on the maintenance queue, independently of the AI worker backlog.

A queued task remains accepted when the broker is unavailable. The API returns its durable run identity, and publication resumes after the broker recovers. Celery inspection alone does not establish that a queued task was lost: messages waiting in Redis may not appear in worker inspection.

## Publication and execution

Each accepted task has an `ai_workflow_dispatches` record containing its task name, immutable arguments, delivery identity, publication claim, and next attempt time. Publication claims expire after 60 seconds. Failed publications use a bounded delay of 15–900 seconds. Published work that has not started becomes eligible for broker reconciliation after one hour.

Recovery inspects both the AI queue lists and Kombu's Redis `unacked` hash, which includes prefetched deliveries. It examines at most 2,000 entries. If that state is unavailable, malformed, or above the limit, ThreatLens waits instead of duplicating an uncertain delivery. A known delivery retains its identity; positively absent deliveries can be published again. These checks target the application's standard Redis transport and priority queues.

Each pass considers at most 50 tasks. At most 100 queued tasks with attempted publications occupy admission slots, including uncertain sends whose broker call failed. Further accepted work remains in PostgreSQL until slots become available. A short database claim serializes admission; no database publication lock is held across the broker call. The worker then atomically claims the logical run, so duplicate messages cannot run its body concurrently.

## Article reprocessing

The accepted selection is fixed in `ai_reprocess_members`. Each parent and article pair has one position, one child identity, and one terminal outcome. Replaying fanout finds the existing child rather than creating another attempt. Progress counts distinct selected articles, so a delivery order such as `A, A, B` cannot complete a two-article parent after only article A finishes.

Cancellation is recorded on the parent before child cancellation proceeds. New fanout observes that intent. Child identities and outcomes survive article deletion and remain until their parent history is removed. If a referenced child history row has disappeared before its outcome was captured, the member becomes `child_history_unavailable`; recovery does not manufacture a new paid operation.

For unfinished legacy work, recovery uses retained source lineage and existing children where available. When duplicate legacy children exist, an already ready child takes precedence. Selection without a retained snapshot is anchored to the original parent creation time. Existing provider selections are retained; changing routing does not silently retarget accepted work.

## Provider capacity and report stages

A provider concurrency or token-budget denial occurs before provider I/O. The worker returns the same logical task to its durable queue with a bounded delay. Article and daily briefing tasks check current settings, cancellation, permissions, source access, and the selected provider again when they resume.

Budget accounting starts with requests admitted while at least one provider workload limit is enabled. When both limits are zero, requests do not create budget reservations. Enabling a limit cannot retroactively reserve earlier requests or account for calls already running without a reservation.

Report completion payloads are stored in `ai_report_stage_artifacts` in the same transaction as successful provider receipts. After a capacity deferral, the report worker retains completed evidence batches and sections and commits the report state, task deferral, and generation lease release together. After a worker crash, an expired report lease can be replaced and the same logical task resumed only when every retained successful operation has its matching saved stage and no uncertain provider receipts remain. Receiptless legacy reports do not gain automatic replay permission. Replayed stages must match the original request fingerprint, report, active task, and current authorization. Changed inputs stop automatic replay rather than issuing another paid request for that stage. Replaying a saved completion does not create a second provider usage event.

The synchronous `POST /ai/daily-brief/generate` endpoint still returns a briefing with HTTP 200 when complete. When provider capacity is unavailable after acceptance, it returns HTTP 202 with `status: "queued"`, `reason`, and `run_id`. Clients should poll the run instead of treating that response as a briefing. The UI uses the existing queue endpoint.

## Interrupted provider calls

Recovery distinguishes queued work from a worker that disappeared during execution. A running task without unsafe provider receipts can receive a replacement delivery under the same logical run; its former delivery is fenced out. Reserved, ambiguous, or successful provider receipts without a replayable saved result do not authorize another provider call. Legacy pending provider work without a receipt also lacks safe replay evidence.

An ambiguous provider outcome can therefore leave a task in an error state requiring the existing provider receipt reconciliation procedure. This is intentional: the application cannot infer whether an external provider processed a request after a connection or worker failure. Normal history retention removes workflow records through their parent foreign keys. Migration downgrade refuses to remove the recovery tables while accepted dispatches or unfinished report artifacts remain.

## Execution ownership and cancellation

Worker deliveries carry an invocation-scoped identity through task deferral,
completion, child fanout and provider checkpoints. Recovery preserves the logical
provider operation and receipts while assigning a replacement delivery. A worker
that resumes after its delivery was superseded cannot change the replacement's
state. A supplied task identifier whose retained history is missing does not
create a fresh briefing operation.

The API records authorized cancellation intent before acquiring child locks.
It then handles at most 50 children, committing each child/progress transition
and rechecking current IAM and data policy before the next. Maintenance advances
accepted cancellation in batches of 50 even when broker inspection is unavailable.
Queued cancellation can settle under its task lock without a worker consuming the
message; running work observes cancellation at its checkpoints. Existing provider
receipts, including uncertain outcomes, remain unchanged. Cancellation does not
claim that an earlier external request was never processed.

Reprocessing completion updates its member directly and obtains progress counts
through SQL aggregation. Each repair pass restores at most 100 missing member
outcomes. Maintenance considers at most 500 stale leaf executions and 50 due
reprocessing parents per pass; parent checks are spaced by 60 seconds using their
running dispatch's next-attempt timestamp, without changing the worker heartbeat.
This keeps progress repair bounded while later parents remain eligible for a turn.


## Native research

Native research shares this outbox and AI queue with explicit `research` task,
provider and telemetry bindings. Research planner completions are encrypted in
`research_steps` and settle atomically with successful provider receipts. A known
paid response can settle after credential expiry or cancellation; its execution
identity must still match, and every next operation rechecks current authority.
Reserved/ambiguous receipts without matching artifacts and interrupted external
tool calls block automatic replay. Missing owner/run state terminalizes queued
or stale work without issuing another provider request.

Research has a separate bounded reconciliation pass of at most 50 runs. A running
delivery absent from a complete worker snapshot becomes eligible after 60 seconds
while its original deadline remains; unavailable snapshots never authorize this
replay. Expired queued/running runs and missing deadlines settle without an AI
consumer. The active-deadline index is added by `0127_research_deadlines`.
Maintenance acquires task/native rows with skip-locked ownership, so an active
provider transaction can save its known response before expiry stops further I/O.
Saved completions must be encrypted objects; malformed or plaintext checkpoints
block execution and remain unchanged during terminal bookkeeping.

Fresh Celery workers validate/install canonical API route governance at
`worker_init`, before prefork or solo task consumption. A failed validation aborts
startup. This closes the enforced-mode gap that in-process API tests could mask.
See the [research guide](research.md) and [qualification evidence](../engineering/work-log.md).
