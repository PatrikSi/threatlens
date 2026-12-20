# Research assistant

The Research workspace runs a bounded, explicitly submitted question against a
saved article selection, an optional baseline report, and separately selected
approved MCP read tools. Opening a session or inspecting history does not call a
model. Every follow-up creates an independent run with its own accepted scope
and budget. Prior answers are not implicitly sent as a conversation transcript;
provide the needed context in the question or select a baseline report.
External-only runs can retrieve evidence through explicitly selected approved
tools when no local article matches. The question is governed as user-provided
Unrestricted input; the caller and destination must allow that label. Choose
appropriate inputs for the approved provider and external service. Research
questions, source passages, tool descriptions and results are untrusted
content; they cannot change authorization, destinations or execution limits.

## Enable and use

Native research defaults to disabled. Configure an enabled AI provider and set
`AI_ENABLED=true` and `RESEARCH_ENABLED=true` in the deployment environment.
Research uses the report
provider routing destination and the existing AI queue, shared provider quotas,
usage accounting and operation receipts. Keep `api`, `worker-ai`,
`worker-maintenance` and `beat` on the same application revision and environment.
Follow the deployment's normal backup/migration procedure before recreating
services; retain its existing Compose project, env file and override arguments.
Apply all release migrations through `0128_item_navigation`, including when upgrading a
preview database already at `0126_ai_research`. Migration 0128 requires stopped
writers and index-build disk/I/O headroom; see [navigation](item-navigation.md).
Migration 0127 adds an index for
active deadlines without rewriting history. Migration 0126 refuses downgrade while
research history or connector configuration remains. This includes retained research AI
task/usage history after its native sessions have been deleted. Use the normal
verified backup/restore procedure when rolling back a deployment with such state.

Built-in analysts can submit research and viewers can read their own research.
Custom roles and personal API credentials need explicit `read:research`,
`write:research` and `read:items` grants for submission. Reading source-bearing
results requires `read:research` and `read:items`; a baseline report additionally
requires current `read:reports` access. Sessions belong to individual users.
A service-account credential cannot run the native assistant.

1. Open **Research** and create a session.
2. Enter a question and choose a query, feeds, dates or explicit article IDs.
   The selection freezes the newest accessible matches at acceptance. The UI
   offers accessible feed names when `read:feeds` is granted. Inspect coverage
   warnings when a source limit narrows the match set.
3. Set source, planner-step, token-reservation and elapsed-time limits. Maximums
   are 30 selected local articles, 30 retained citation records, 12 planner
   rounds, 32,000 reserved tokens and 600 seconds. A baseline or tool result can
   summarize additional underlying records; byte and token limits also bound
   those inputs.
   Elapsed time starts at acceptance, including queue and capacity delays; a
   recovered run cannot reset its allowance. Conservative token reservations
   differ from billed usage. Shared provider limits also apply.
4. Optionally select an accessible baseline report and approved external tools.
   External selection is an explicit per-run disclosure choice. Returned evidence
   has its own administrator-assigned handling label. All selected result labels
   apply to the model destination and every selected connector, including repeated
   calls to the same tool. See
   [approved MCP sources](mcp.md#approved-external-mcp-sources-for-native-research).
5. Submit the run. Review its status, bounded evidence, citations, steps,
   reservations and coverage. Citation validation establishes that references
   identify accepted evidence; it does not prove a model's factual reasoning.
6. Stop an unwanted run. The server records cancellation against the stable run
   ID, including after evidence access is withdrawn. Its acknowledgement contains
   only owner status. A running external request may already have completed;
   cancellation cannot recall data already sent.

New native work also requires current initiating credential eligibility. Expired
or revoked credentials, withdrawn scopes, changed sources and revoked external
tool approvals stop further model/tool I/O. Saved context is rechecked against
the reader's current source handling access. A changed baseline report requires
a fresh run. Browser withdrawal clears protected query state; a minimal owned-run
status remains available so cancellation does not require exposing old findings.
External result reclassification also applies to saved AI provider exchanges and
usage artifacts under handling-label enforcement, including after a research
session is deleted. A captured restriction remains in force if a source is later
made less restrictive.

Authorized AI administrators can inspect retained model requests and responses
through AI operations, subject to handling-label policy. These exchanges can
contain the question, selected evidence, external results and answer. Owner scope
applies to native sessions; it does not hide operational AI history from authorized
administrators. Deleting a session does not remove that history.

## Reports and retention

After a ready run with accepted local articles, preview and explicitly queue an
**article report**. External-only runs do not offer this action. This uses
exactly the run's accepted article IDs, bounded further by report context limits,
and the research question as its objective. It reconstructs a report from those
articles; the research answer and external tool results are not copied into the
report provider context. Preview requires ordinary report permissions. Queued
reports always require human review and never publish or deliver automatically.
The question becomes the report title/objective, and the draft is visible to
other authorized report readers under normal report-library visibility. Required
review does not make it private. Its originating credential is sealed and rechecked before provider I/O.

Each owner can keep up to 200 sessions and each session up to 100 runs. History
responses are paged. Delete an unwanted terminal session from its history;
active work must settle first. This removes its research artifacts, not report
artifacts or provider usage/receipt history. Referenced AI task rows remain
protected from ordinary AI history pruning until the research history is removed.
Application encryption-key inventory includes research state, outbound connector
credentials and originating report-command authority. Preserve the configured
application data keys with the deployment's recovery material.

## Diagnose and recover

A queued run is durably accepted before broker publication. Check **System
health** and the maintenance/AI worker status if it does not advance. The bounded
AI workflow sweeper recovers publication without submitting a new logical run.
For interrupted execution, maintenance can recover a delivery absent from a
complete worker snapshot after 60 seconds, while its original deadline remains.
Unavailable liveness evidence does not authorize replay. Maintenance settles
expired queued/running runs and missing deadlines without waiting for an AI
consumer, releasing active-run limits. Recovery never grants a new time budget.
An active transaction saving a paid result retains its locks; maintenance skips
it so the known result can settle before any further operation is blocked.

Completed planner outputs and their successful provider receipts commit together.
Safe recovery reuses matching saved outputs; it does not issue another paid call
for that completed step. Reserved or ambiguous provider operations without a
matching saved completion block automatic replay. An interrupted outbound MCP
operation also blocks automatic replay. Inspect the error and existing
[provider recovery instructions](ai-workflow-recovery.md) before deliberately
starting another run. A new run can incur new charges; a browser refresh never
authorizes that action.

New research state and connector credentials require versioned ciphertext.
Plain JSON, structural wrappers containing plaintext, malformed tokens and
nonobject step payloads cannot authorize execution. Stopping corrupt work preserves
its original unreadable payload for diagnosis; do not repair it by wrapping or
reencrypting unverified imported content. Use the supported key recovery procedure
for a missing deployment key, or start a fresh run after correcting configuration.

Post-restore quarantine blocks active native research and completes AI dispatches.
It disables outbound connections, removes their stored credentials and revokes
all tool approvals. Reconfigure credentials, rediscover, explicitly approve tools
and start a new run only after the restored deployment is ready for external I/O.
No automatic resumption of restored outbound access is intended.

Outbound credentials are shared connection authority, not remote per-user
authorization. Administrators must scope the remote credential and its accessible
data for the users allowed to select the tool. Local source-label controls do
not add row-level authorization inside the remote service.

The native assistant is not an unrestricted agent runtime. It cannot install
software, execute a shell, follow arbitrary URLs, publish reports or send
notifications. The outbound transport supports the explicit protocol and bounded
schema subset documented on the MCP page; unsupported third-party capabilities
fail closed. Qualification evidence and outstanding release gates are recorded
in the [engineering work log](../engineering/work-log.md).
