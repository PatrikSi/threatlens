# ADR 0009: Bounded research and explicit MCP report commands

- Status: Accepted; implemented and locally qualified; hosted release gates pending
- Date: 2026-12-02
- Base revision: `845f37b268bc4a9dcc949832a7896cab68235a83`
- Supersedes ADR 0007's read-only restriction only for explicitly enabled,
  separately consented report-draft commands. Existing read grants remain reads.

## Decision and scope

Extend the modular monolith, existing MCP transport, provider accounting,
authorization services and durable AI dispatch. Implement all four work units:

1. Research reads: report search, complete section and retained evidence
   pagination, and additive article search filters.
2. Explicit report commands: preview, queue a reviewed draft, and report-scoped
   progress. REST, MCP and the research UI share command services.
3. Native research: owner-scoped sessions, explicit question/follow-up runs,
   bounded model-directed retrieval, cited answers, tool history, cancellation,
   replay-safe recovery and report creation from the selected evidence.
4. Outbound MCP: administrator-configured HTTPS servers, separately approved
   read tools/schema revisions, isolated credentials, explicit per-run opt-in,
   egress controls and bounded transport. Include operator configuration UI.

JSON/PDF/STIX/TAXII ingestion remains the independently proposed source roadmap;
this decision does not claim those adapters exist. This implementation makes
research and the MCP integration complete against the supported stored sources.

## State and authority

The session groups its initiating user’s explicitly submitted questions and
retained results. Runs are independent: prior answers are not implicitly sent as
a transcript. A user can reuse source settings or select a baseline report. Each run owns accepted
intent, credential scope ceiling, provider/config selection, evidence selection,
tool authorization and cumulative budgets. Steps retain validated arguments,
source revisions, results, errors and accounting. Store sensitive question,
answer and tool payloads encrypted; logs/audit contain bounded metadata.

Current actor authority and source access are rechecked at read, tool, provider
and publication boundaries. New tool/provider I/O and publication also revalidate
the original accepting credential and its scope ceiling. Native historical reads
use the current requesting owner and current source/result clearance; they do not
require the original accepting credential to remain valid. A delegated grant
expires/revokes its queued authority; MCP consent is never promoted into the
owner's unrestricted permissions. Native browser/API runs retain their own
accepting credential. Handling controls preserve the configured policy mode;
approved remote destinations additionally constrain disclosure explicitly.

Do not retain an inbound MCP read transaction across durable commits or model
calls. Native tools invoke shared services using fresh current authority.
Mutating MCP calls use a distinct acceptance/response path. Read cursors remain
bound to actor, credential, policy, arguments and exact retained revisions.

## Model and tool execution

Use the existing provider runtime with a validated bounded JSON planner;
OpenAI-compatible models do not have to implement native function calling.
Register research explicitly with provider binding, egress/telemetry lineage,
selection snapshots and durable workflow recovery. Never disguise research as
a connection test or privileged system operation.

The server validates every named tool and argument. Source text, descriptions
and results are evidence, not authority. There is no model-selected code,
shell, URL, credential, provider administration or tool installation. Track
steps, source count, response bytes, conservative token reservations, provider
attempts and absolute elapsed deadline across retries and recovery.

Persist acceptance and dispatch atomically. Duplicate delivery and stale workers
cannot settle another execution. Committed completions are reusable; successful
or ambiguous provider receipts without durable matching artifacts require
reconciliation instead of another paid call. Cancellation fences future I/O and
settlement without pretending to undo already completed effects.

## Draft commands and external servers

Draft commands require explicit MCP mutation consent and ordinary report
permissions. Require stable idempotency keys; updates use expected revisions.
Generation returns an operation handle and runs in existing workers. Force human
review and suppress automatic publication/delivery for assistant-created drafts.
Do not expose global administrator AI operations through analyst tools.

Remote MCP servers use exact administrator-approved HTTPS endpoints and approved
tool/schema revisions. Store credentials separately from model keys and inbound
MCP tokens. Use pinned safe transport, operation deadlines, response limits and
no redirects; do not follow returned resource links or service server-initiated
sampling/elicitation. Remote tool hints alone never authorize execution. Changes
to endpoint, credentials, schemas or approval invalidate prior run selections.

Returned external evidence has a separate required handling label; a database
fallback is quarantine. Capture declared result provenance before planning, and
apply every selected result floor to the model and all selected destinations.
This deliberately prevents a private tool result being passed as a public-only
tool argument, including in repeated calls to the same tool. Original and current
result classifications constrain retained native history, provider exchanges and
derived usage artifacts. External lineage retains a connector identity; shared
artifact predicates check its current active result label as well as captured
labels. Classification changes advance the global policy revision under the
exclusive IAM-ordered policy fence, invalidating stale artifact responses.
Remote credentials are
shared configured authority; local labels do not federate remote per-user access.

Fresh Celery workers install the same validated canonical route attestation as
the API before accepting work. Both mount actual routers from the shared route
registry; workers build a canonical-only application for static validation without
importing the API application's middleware, lifespan or startup composition.
In-process API tests alone cannot qualify this
bootstrap: an isolated actual worker exposed the missing installation. Failure
to validate must abort startup, including through Celery's exception-swallowing
signal dispatcher. Known paid completions settle durably under execution ownership
even if authority expires during I/O; every subsequent I/O still rechecks access.

## Lifecycle, alternatives and verification

Additive migrations preserve existing data and old MCP clients. Downgrade refuses
to discard retained research/connector history. Restore quarantine terminalizes
research work and disables external connections before workers resume. Define
bounded deletion/retention without leaving protected evidence in caches.

Rejected alternatives: a second orchestration framework; self-HTTP calls with a
privileged token; unrestricted external MCP discovery; implicit publication;
unbounded chat history; interpreting a tool annotation as an access control.

Required gates include actor/source swaps, access revocation, expired grants,
stale cursors and revisions, duplicate acceptance/delivery, broker outage,
provider ambiguity, cancellation, cumulative limits, malicious tool proposals,
remote schema changes, SSRF/redirect/oversize controls, restore quarantine,
legacy MCP protocol compatibility, native UI keyboard/denial/draft recovery and
real-server interaction coverage. Qualification must use synthetic isolated
services; paid-provider and hosted-client results require their actual targets.

This ADR records implementation decisions, not completed tests or release
clearance. The work log records actual progress and remaining gates.
