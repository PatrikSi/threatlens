# Data Models and Contracts

## Backend Database Models (`backend/app/models`)

### `User`

- `id: UUID` (PK)
- `email: string` (unique, indexed)
- `password_hash: string`
- `role: string` (`admin|analyst|viewer`, default `viewer`)
- `is_active: bool` (default `true`)
- `created_at: timestamptz`

### `UserPasskey` and `ExternalIdentity`

`user_passkeys` stores a unique credential ID, public key, relying party ID,
signature counter, backup eligibility, display label and creation and last-use
times. Deleting the owning user cascades to these rows. Challenges expire in
Redis. The database never receives authenticator private keys.

`external_identities.manual_base_role` records explicit local management of
an SSO-provisioned account's base role. The role itself stays on the user.
See [account management and recovery](../pages/authentication.md).

### `ApiToken`

- `id: UUID` (PK)
- `user_id: UUID` (FK users)
- `name: string(255)`
- `token_prefix: string(32)` (unique index)
- `token_hash: string(64)` (unique)
- `scopes: JSON string[]`
- `last_used_at: timestamptz?`
- `expires_at: timestamptz?`
- `revoked_at: timestamptz?`
- `created_at: timestamptz`

### Access Governance and Data Policy

IAM state is normalized across these models:

- `IAMPolicyState` is a revisioned singleton used to fence authorization
  mutations.
- `IAMRole` stores sealed system roles and mutable custom roles. Permissions are
  rows in `IAMRolePermission` and must come from the code-owned catalog.
- `IAMUserRoleAssignment`, `IAMGroupMembership`, and
  `IAMGroupRoleAssignment` preserve direct, local-group, and leased OIDC sources
  independently so identity synchronization cannot erase local grants.
- `IAMGroup` distinguishes local, OIDC, and sealed system groups and carries its
  own optimistic revision.
- Service accounts, temporary elevations, access reviews, workspace role policy,
  and user workspace preferences use separate models rather than overloading
  human users or the legacy fixed role.

Handling policy is normalized across:

- `DataPolicyState`: singleton mode (`disabled|audit|enforced`), policy revision,
  application coverage version, and enforcement actor/time.
- `HandlingLabel`: immutable key plus display metadata, active/system flags, and
  optimistic revision. The fixed `unrestricted` and `quarantine` label IDs are
  database invariants.
- `DataPolicyRoleGrant`: durable IAM-role access to a label.
- `DataAccessEnvelope`: unique `(resource_type, resource_id)` snapshot with the
  derivation policy revision and aggregate source count.
- `DataAccessEnvelopeSource`: immutable source type/ID/version, optional feed and
  parent source, captured label and policy revision, optional source digest, and
  capture time.
- `DataAccessEnvelopeLabel`: per-envelope label counts derived from normalized
  sources.

`ActionApprovalRequest` snapshots the action and audit names, requester and
approver permissions, action-definition and target-policy versions, target ID,
target revision and body, canonical payload digest, requester/decision/execution
evidence, expiry, status, and optimistic revision. Its data-policy fields are:

- `data_access_scope: system|governed`
- `data_access_lineage_complete: bool`
- `data_access_source_type: system_control_plane|ai_task_run|unresolved`
- `data_access_source_id: UUID?`

A system-scoped approval must match an exact registered control-plane or AI
connection-test contract and must not have an envelope. A governed approval must
have a complete normalized `action_approval` envelope whose source is an exact
copy of the target AI run or explicit quarantine lineage. PostgreSQL check
constraints and the coverage-aware writer trigger enforce these shapes.

`ActionExecutionReceipt` is one-to-one with an executed approval and freezes the
target revision, payload digest, requester/approver/executor identities, result
snapshot, result schema version, and execution time. Governance operation
receipts separately provide idempotent replay for supported mutations.

AI telemetry also carries explicit `system|governed` scope. Only exact
connection-test task runs and usage can use system scope without envelopes;
content-derived AI task runs and usage require governed envelopes.

### `Feed`

- `id: UUID` (PK)
- `name: string`
- `url: text` (unique)
- `description: text?`
- `site_url: text?`
- `language: string(64)?`
- `enabled: bool`
- `fetch_mode: string(16)` (`interval|schedule`)
- `fetch_interval_seconds: int`
- `schedule_cron: text?`
- `etag: text?`
- `last_modified: text?`
- `last_fetch_at: timestamptz?`
- `last_success_at: timestamptz?`
- `next_fetch_at: timestamptz?`
- `error_count: int`
- `last_error: text?`
- `created_at: timestamptz`

### `Item`

- `id: UUID` (PK)
- `feed_id: UUID` (FK feeds)
- `source_guid: text?`
- `url: text`
- `canonical_url: text?`
- `url_domain: string(253)?`
- `title: text`
- `summary: text?`
- `published_at: timestamptz?`
- `first_seen_at: timestamptz`
- `dedupe_key: text` (original identity within the feed)
- `dedupe_digest: string(64)` (generated, unique with `feed_id`)
- `content_hash: string(64)`
- `classification_required_version: bigint` (default `1`)
- `classification_completed_version: bigint` (default `0`; between `0` and the required revision)
- `tagging_pending: boolean` (default `false`)
- `tagging_retry_at: timestamptz?`
- `tagging_attempts: integer` (between `0` and `5`)
- `tagging_error_code: string(32)?`
- `status: string(32)` (default `new`)
- `last_error: text?`
- `updated_at: timestamptz`

Indexes include feed/source/canonical/domain/published/first_seen/status/content hash, feed-time composites, PostgreSQL trigram text-search helpers, and partial unique `(feed_id, source_guid)` when GUID exists.

Migration `0089_tagging_recovery` adds independent tagging recovery state and a
partial pending-work index. Incomplete evaluation preserves existing automatic
tags; retrying tags does not acknowledge pending classification work.

### `Article`

- `id: UUID` (PK)
- `item_id: UUID` (FK items, unique)
- `final_url: text`
- `retrieved_at: timestamptz`
- `http_status: int`
- `content_type: text?`
- `title_extracted: text?`
- `text: text?`
- `extraction_method: text?`
- `language: text?`
- `word_count: int?`
- `fetch_ms: int?`
- `error: text?`
- `content_purged_at: timestamptz?`
- `content_purge_run_id: UUID?` (FK lifecycle runs, set null if the run ledger is removed)

The partial retention index covers only rows whose fetched text remains present.
Lifecycle cleanup clears extracted payload fields and sets the purge marker while
retaining the row's fetch outcome and its Item ingestion identity.

### `ItemState`

Composite PK `(user_id, item_id)`:

- `user_id: UUID` (FK users)
- `item_id: UUID` (FK items)
- `is_read: bool`
- `is_starred: bool`
- `note: text?`
- `updated_at: timestamptz`

### `Tag` and `ItemTag`

`Tag`:

- `id: UUID` (PK)
- `name: string` (unique)

`ItemTag` (join table, composite PK):

- `item_id: UUID` (FK items)
- `tag_id: UUID` (FK tags)
- `confidence: float`
- `source: string(16)` (`rule|ioc|manual|ml`)
- `rules_version: string(64)?`
- `updated_at: timestamptz`

### `TagFeedbackEvent`

- `id: UUID` (PK)
- `item_id: UUID` (FK items)
- `user_id: UUID` (FK users)
- `tag_name: string(64)`
- `signal_type: string(24)` (`manual_add|manual_remove|star|unstar|read|unread`)
- `signal_value: float`
- `created_at: timestamptz`

### `SavedView`

- `id: UUID` (PK)
- `user_id: UUID` (FK users)
- `name: string`
- `query_json: JSON object`
- `created_at: timestamptz`

### Derived ingestion statistics

`stats_item_buckets` stores signed count fragments by feed, UTC day and
status. Statement triggers maintain the fragments transactionally. Readers
sum them after selecting currently visible feeds. [Reconciliation](../pages/stats.md)
compares the derived counts with the underlying items.

### `AuditLog`

The private `threatlens_audit.history` table records digest transitions
for inserts, updates and deletions. The independent [checkpoint verifier](audit-integrity.md)
checks prior evidence as well as current rows. The runtime has no access to the ledger.

- `id: UUID` (PK)
- `actor_user_id: UUID?` (FK users, `SET NULL` on delete)
- additive actor principal, credential, request, source-IP, elevation, approval,
  and execution-receipt context
- `data_access_governed: bool`
- compatibility `data_access_label_ids: JSON string[]`
- `action: text`
- `resource_type: text`
- `resource_id: text?`
- `success: bool`
- `metadata_json: JSON object`
- `created_at: timestamptz`

Governed audit evidence also uses normalized `AuditLogDataAccessLabel` and
`AuditLogDataAccessFeed` rows. Full activation preflight checks those immutable
snapshots against the compatibility label JSON and any linked resource envelope.

### `ItemClassification`

Primary key on `item_id`:

- `item_id: UUID` (FK items)
- `primary_category: string(64)`
- `secondary_categories: JSON string[]`
- `confidence: float`
- `scores_json: JSON {category: score}`
- `matched_terms_json: JSON {category: terms[]}`
- `source_hash: string(64)`
- `rules_version: string(32)` (default `v1` in DB model)
- `classified_at: timestamptz`

### `IOC` and `ItemIOC`

`IOC`:

- `id: UUID` (PK)
- `type: string(32)`
- `value_raw: text`
- `value_norm: text`
- `first_seen_at: timestamptz`
- `last_seen_at: timestamptz`
- Unique constraint: `(type, value_norm)`

`ItemIOC` (join table, composite PK):

- `item_id: UUID`
- `ioc_id: UUID`
- `source_section: string(32)`
- `occurrences: int`
- `confidence: float`

### `AlertInterest`

- `id: UUID` (PK)
- `user_id: UUID?` (FK users; exclusive with `team_id`)
- `team_id: UUID?` (FK teams; immutable owner)
- `name: string(255)`
- `category: string(64)`
- `keywords: JSON string[]`
- `enabled: bool`
- `severity: string(16)` (`low|medium|high|critical`)
- `revision: int`
- `row_version: int`
- `durable_since: timestamptz?`
- `suppression_until: timestamptz?`
- `suppression_reason: string(500)?`
- `due_after_minutes: int?` (defaults for new team occurrences)
- `escalation_after_minutes: int?` (delay after the due time)
- `created_at: timestamptz`
- `updated_at: timestamptz`

### Alerting V2

Team-owned alert matches, occurrences and retained metrics have nullable
`user_id`/`team_id` ownership with an exclusive-owner constraint. Occurrences add
`assignee_user_id`, `due_at`, `escalation_after_minutes` and `escalated_at`; claim,
assignment and deadline changes use the occurrence's optimistic version and
activity history. Shared rows survive creator deletion. Retained metric
uniqueness includes team identity.

`Team` stores a stable unique key, name, description, member group, optional
manager group, active flag, revision, optional creator and timestamps. Membership
is evaluated against current eligible `IAMGroupMembership` records, including
OIDC assertion expiry. Saved views add an exclusive team/personal owner and a
revision; investigations use team group authority when `team_id` is present.

`AlertEvaluationRequest` is the durable, idempotent intent to evaluate one item
content hash. It records live, reconciliation, backfill, and replay provenance;
publish and processing leases; bounded retry/dead-letter state; cutover and
notification policy; accepted/evaluated counts; safe errors; and an optimistic
version. `(item_id, item_content_hash)` is unique.

`AlertEvaluationMatch` is the immutable rule snapshot accepted by an evaluation.
It retains the rule ID and revision, owner, names, categories, keywords, severity,
and suppression decision even when the live rule is later deleted. A request may
contain only one row for a rule revision.

`AlertEvaluationRequestActivity` is the append-only operator history for acceptance,
promotion, retry, failure, replay, and completion. `AlertBackfillPreview` stores an
administrator-bound, expiring candidate snapshot and its keyset continuation before
non-notifying reconciliation is applied.

`AlertOccurrence` is the durable analyst record. Its identity is unique across rule
ID snapshot, rule revision, item ID snapshot, and item content hash. Optional live
foreign keys use `SET NULL`; bounded source and rule snapshots preserve evidence.
Lifecycle state, disposition, analyst attribution, suppression, snooze, integration
event, optimistic version, and metrics-aggregation timestamps are retained.

`AlertOccurrenceActivity` stores the append-only occurrence timeline.
`AlertOccurrenceMetric` stores daily retained counts by owner, severity, lifecycle
state, and suppression after closed detailed occurrences age out.

### Investigations

`Investigation` is the versioned aggregate for a collaborative analyst collection:
title, description, `open|monitoring|closed|archived` status, severity,
`private|team` visibility, disposition, assignee, creator, and lifecycle timestamps.

`InvestigationMember` maps users to the `owner`, `editor`, or `viewer` object role.
The composite membership key is unique and deletion of a member user is restricted
until ownership and membership are deliberately reconciled.

`InvestigationEvidence` links one unique `item`, `ioc`, `report`, or
`alert_occurrence` to an investigation. It retains bounded title, description, URL,
metadata, and analyst-note snapshots instead of copying full article text or private
item notes.

`InvestigationNote` is a versioned, soft-deletable analyst note.
`InvestigationActivity` is the append-only audit timeline for aggregate, membership,
evidence, and note changes.

### Generic Integration Platform

`IntegrationInstance` stores connector configuration, encrypted secret material, health, per-instance concurrency/rate limits, and circuit-breaker state. SMTP hooks may reference another SMTP instance as a credential source.

`IntegrationRun` stores connector operations that are not event deliveries. SMTP test runs record success or failure, timing, normalized error details, and safe diagnostic metadata such as test action, recipient, draft-settings use, and the bounded SMTP server response. These runs do not enter the delivery retry or metrics state machine.

`IntegrationSubscription` maps an instance to an event type, enabled state, feed scope, structured filter, and transform. Selected feeds are normalized through `IntegrationSubscriptionFeed`.

`IntegrationEvent` is the transactional outbox record. Its unique idempotency key, routing state, attempt count, claim timestamps, and `available_at` field support crash-safe routing recovery.

`IntegrationDelivery` is the generic delivery state machine. It links an event, subscription, instance, owner, and optional replay source; stores bounded attempt/backoff state; and records terminal, dead-letter, aggregation, and last-error details. Live event/subscription pairs and delivery idempotency keys are unique.

`IntegrationAttempt` is an immutable numbered attempt for a delivery, including duration, response status, normalized error, retryability, and safe response metadata.

`IntegrationDeliveryMetric` stores hourly success, failure, dead-letter, attempt, and duration aggregates before detailed terminal history expires.

### `NotificationWebhook`

- `id: UUID` (PK)
- `user_id: UUID` (FK users)
- `name: string(255)`
- `enabled: bool`
- `event_type: string(64)` (`rss_item_new|alert_match|feed_failing|webhook_failed|daily_digest|report_ready`)
- `url_template: text`
- `method: string(16)`
- `feed_scope: string(16)` (`all|selected`)
- `feed_ids_json: JSON string[]`
- `query_params_json: JSON [{key,value}]`
- `headers_json: JSON [{key,value}]`
- `body_mode: string(16)` (`none|json|form|raw`)
- `body_fields_json: JSON [{key,value}]`
- `body_template: text?`
- `timeout_seconds: int`
- `integration_id: UUID?` (generic compatibility link)
- `subscription_id: UUID?` (generic compatibility link)
- `created_at: timestamptz`
- `updated_at: timestamptz`

### `NotificationWebhookDelivery`

- `id: UUID` (PK)
- `webhook_id: UUID` (FK notification_webhooks)
- `user_id: UUID` (FK users)
- `event_type_snapshot: string(64)`
- `item_id: UUID?` (FK items, `SET NULL`)
- `feed_id: UUID?` (FK feeds, `SET NULL`)
- `delivery_kind: string(16)` (`live|retry`)
- `delivery_state: string(16)` (`pending|sending|succeeded|failed`)
- `integration_delivery_id: UUID?` (generic compatibility link)
- durable claim, retry, attempt, source-delivery, scope-key, and idempotency fields
- `success: bool`
- `status_code: int?`
- `duration_ms: int?`
- `timeout_seconds: int`
- `rendered_url: text`
- `rendered_method: string(16)`
- `rendered_headers_json: JSON [{key,value}]`
- `rendered_query_params_json: JSON [{key,value}]`
- `rendered_body: text?`
- `response_body_preview: text?`
- `error: text?`
- `item_title_snapshot: text?`
- `feed_name_snapshot: string(255)?`
- `attempted_at: timestamptz`

### `AISettings`

- `id: UUID` (PK)
- `provider_type: string(32)` (`openai_compatible`)
- `base_url: text?`
- `model: string(255)?`
- `temperature: float`
- `max_completion_tokens: int`
- `request_timeout_seconds: int`
- `request_max_retries: int`
- `summary_enabled: bool`
- `relevance_enabled: bool`
- `daily_brief_enabled: bool`
- `auto_enrich_new_items: bool`
- `daily_brief_window_hours: int`
- `daily_brief_max_items: int`
- `daily_brief_history_limit: int`
- `daily_brief_schedule_hour_utc: int`
- `daily_brief_schedule_minute_utc: int`
- company profile fields and prompt template/instruction fields

### `AIProviderConfiguration`

Table: `ai_provider_configurations` (migration `0095`).

- `id: UUID` (PK; stable across edits)
- `name: string(120)`; `normalized_name: string(360)` (unique, case-folded)
- `provider_type: string(32)` (`openai_compatible`)
- `base_url: text`; `model: string(255)`
- `temperature: float`; `max_completion_tokens: int`
- `request_timeout_seconds: int`; `request_max_retries: int`
- `enabled: bool`
- `api_key_encrypted: text?` (independent encrypted credential; never returned)
- `version: int` (at least one; optimistic write and queued-work baseline)
- `created_at: timestamptz`; `updated_at: timestamptz`

### `AIProviderRouting`

Table: `ai_provider_routing`, with exactly one permitted `singleton_key` value, `1`.

- `singleton_key: int` (PK); `version: int` (at least one)
- `default_provider_id: UUID?`
- `item_enrichment_provider_id: UUID?`
- `daily_brief_provider_id: UUID?`
- `report_provider_id: UUID?`

All four selections reference `AIProviderConfiguration.id` with delete restricted.
A null feature selection inherits the default; a null default uses legacy AI
settings. Provider creation alone does not change routing.

### `AIProviderRetiredID`

Table: `ai_provider_retired_ids`.

- `id: UUID` (PK; permanently retired provider identifier)
- `retired_at: timestamptz`

Deletion writes this row atomically with removing the provider. It retains no
credential or configuration and prevents old queued work from resolving a reused
identifier to a different endpoint, independently of task-history retention.

### `AIDailyBrief`

- `id: UUID` (PK)
- `brief_date: date`
- `status: string(32)`
- `window_start: timestamptz`
- `window_end: timestamptz`
- `title: text?`
- `brief_text: text?`
- `key_points_json: JSON string[]`
- `recommended_actions_json: JSON string[]`
- `top_item_ids_json: JSON string[]`
- provider/model/token/latency accounting fields
- `generated_at: timestamptz?`
- `error: text?`

### `AITaskRun`

- `id: UUID` (PK)
- `task_type: string(32)` (`item_enrichment|daily_brief|report|connection_test|reprocess`)
- `trigger_source: string(16)` (`auto|manual|scheduled`)
- `status: string(16)` (`queued|running|ready|error|skipped`)
- `reason: string(64)?`
- `celery_task_id: string(255)?`
- `worker_name: string(255)?`
- `actor_user_id: UUID?`
- `item_id: UUID?`
- `daily_brief_id: UUID?`
- `parent_run_id: UUID?`
- progress counters, token accounting, prompt/response sizing, metadata, timestamps

New AI work records `metadata_json.provider_selection` with provider ID, version
and model, without a credential. Children inherit their parent's selection.
Tasks predating this field continue through legacy settings. A named selection
that changes before I/O fails explicitly rather than switching destinations.

### `TaggingSettings`

- `id: UUID` (PK)
- `enabled_categories_json: JSON string[]`
- `min_auto_tag_confidence: float`
- `secondary_tag_limit: int`
- `created_at: timestamptz`
- `updated_at: timestamptz`

### `TaggingRule`

- `id: UUID` (PK)
- `name: string(255)`
- `tag_name: string(64)`
- `enabled: bool`
- `match_type: string(16)` (`contains|regex`)
- `pattern: text`
- `case_sensitive: bool`
- `applies_to_json: JSON string[]`
- `required_categories_json: JSON string[]`
- `feed_scope: string(16)` (`all|selected`)
- `feed_ids_json: JSON string[]`
- `min_classification_confidence: float?`
- `created_at: timestamptz`
- `updated_at: timestamptz`

### Reporting Models

- `ReportTemplate`: built-in/private/shared prompt, topic, section, and default-filter configuration
- `ReportSchedule`: weekly/monthly IANA-zone cadence, source window, catch-up policy, template, filters, and delivery policy
- `Report`: immutable generation request, company/global context snapshot, period, status/stage, coverage, model usage, error, and delivery policy
- `ReportSourceItem`: ranked source metadata, tags, IOCs, bounded evidence text, citation key, inclusion state, and exclusion reason
- `ReportSection`: ordered persisted section body, key points, citations, status, and error
- `AITaskRun.report_id`: generation operation linkage used by AI activity and provider history

Report schedules use idempotent generation keys. Reports retain source, prompt, and company/global context snapshots so retries do not depend on later item or template changes. Provider credentials, model selection, and context guardrails are revalidated from current AI settings when work executes.

The library projects `ReportListItem` fields, with bounded errors, and uses the
`(created_at, id)` index for descending keyset navigation. A GIN index on
`to_tsvector('simple'::regconfig, title)` supports title words and phrases.
`ReportLibraryPage` adds opaque current/next positions and a creation cutoff;
it carries no authorization grant or long-lived database snapshot.

### Background Export Models

- `ExportJob` belongs to a human or service-account principal. Its unique
  `(principal_type, principal_id, idempotency_key)` identifies an accepted
  request, with a canonical request hash rejecting mismatched retries.
- Request filters/options, the accepting credential/permission snapshot, and
  selected source lineage are encrypted with the application data key.
  Large request/source columns are deferred until needed. Status, progress,
  attempts, dispatch/backoff timestamps, lease token/expiry, retention expiry,
  and reserved bytes support durable repair and bounded admission.
- `ExportJobChunk` has a `(job_id, position)` primary key and cascading job
  foreign key. Each row stores an encrypted artifact chunk of at most 256 KiB
  decoded bytes, with a separate database ciphertext-size constraint. Partial
  chunks are never exposed as a ready artifact.
- Principal IDs intentionally span two owner tables; maintenance deletes jobs
  whose corresponding principal was removed. There is no public cross-owner
  lookup. Current credentials, handling policy, and source visibility are
  checked before generation, publication, status details, and download.

Migration `0087_async_exports` creates both tables. See [background exports](background-exports.md)
for the state machine, reservation accounting, cleanup, and credential expiry.

### Data Lifecycle Models

- `LifecyclePolicy` has one row per code-owned target key. It stores enablement,
  retention days, daily/weekly UTC schedule, per-run record cap, validated target
  options, optimistic revision, next/last run evidence, a configuration-only
  timestamp, and a durable update-actor label snapshot.
- `LifecyclePreview` is a short-lived aggregate calculation bound to a target,
  policy revision, canonical draft fingerprint, cutoff, requester, eligible and
  protected counts, protected reasons, optional byte estimate, and expiry. Its
  evidence is immutable except for one-time consumption and deletion-driven live
  requester nulling.
- `LifecycleRun` snapshots the complete policy and cutoff and persists manual or
  scheduled trigger, idempotency, one-active-run exclusion, lease/heartbeat,
  cancellation, monotonic aggregate counters, byte count, backlog, sanitized
  failure, and immutable terminal timestamps and evidence.
- `LifecycleScanCursor` stores one `(last_timestamp, last_id)` anchor per internal
  dataset. Both anchor fields are set or cleared together. Cursor changes commit
  with their deletion batch and survive run and policy changes; reaching the end
  resets the cursor so later runs revisit earlier protected records. Migration
  `0090_lifecycle_scan_cursors` adds the table.

Target keys are constrained in both application schemas and PostgreSQL; clients
cannot supply a database table or query. Scheduled target/tick and manual
actor/target/idempotency uniqueness prevent duplicate execution records.

## API Schemas (`backend/app/schemas`)

### Auth Schemas

- `LoginRequest`: `email`, `password`
- `RegisterRequest`: `email`, `password(8..256)`
- `ChangePasswordRequest`: `current_password`, `new_password(8..256)`
- `TokenResponse`: `token_type`, `csrf_token`
- `RegistrationSettingsResponse`: `allow_self_registration`, `ai_enabled`
- `UserResponse`: `id`, `email`, `role`, `is_active`, `is_approved`, `approved_at`, `created_at`

### Feed Schemas

- `FeedCreate`, `FeedUpdate` with mode-dependent validation for `fetch_interval_seconds` and `schedule_cron`
- `FeedMetadataRequest/Response`
- `FeedImportEntry`, `FeedImportRequest`, `FeedImportResponse`
- `FeedExportResponse`
- `FeedResponse`

### Item Schemas

- `ItemListEntry`, `ItemListResponse`
- `ArticleResponse`
- `ItemStateResponse`
- `ItemClassificationResponse`
- `ItemGraphNodeResponse`, `ItemGraphEdgeResponse`, `ItemGraphResponse`
- `ItemDetailResponse`
- Mutation payloads: `ReadUpdateRequest`, `StarUpdateRequest`, `NoteUpdateRequest`, `ItemTagsUpdateRequest`

### Alerts Schemas

- `AlertInterestCreate`, `AlertInterestUpdate`, `AlertInterestResponse`
- `AlertInterestPreviewRequest`
- `AlertMatchReference`, `AlertMatchEntry`, `AlertMatchListResponse`
- occurrence detail, list, activity, lifecycle, snooze, and bulk-mutation schemas
- bounded backfill preview and apply schemas
- administrator evaluation detail, list, activity, replay, and metric schemas

### Investigation Schemas

- `InvestigationCreate`, `InvestigationUpdate`, `InvestigationVersionRequest`
- `InvestigationSummaryResponse`, `InvestigationDetailResponse`,
  `InvestigationListResponse`
- member add, update, candidate, and response schemas
- evidence add, response, and paginated-list schemas
- note create, update, response, and paginated-list schemas
- activity item and paginated activity schemas

### Other Schemas

- `TagCreate`, `TagResponse`
- Notifications:
  - `NotificationWebhookField`
  - `NotificationTemplateVariable`
  - `NotificationWebhookWrite`, `NotificationWebhookResponse`
  - `NotificationWebhookTestRequest`, `NotificationWebhookTestResponse`
  - `NotificationWebhookDeliveryResponse`, `NotificationWebhookDeliveryListResponse`
- Reporting:
  - `ReportCapabilitiesResponse`, `ReportPreviewRequest`, `ReportPreviewResponse`
  - `ReportTemplateCreate`, `ReportTemplateUpdate`, `ReportTemplateResponse`
  - `ReportCreateRequest`, `ReportListItem`, `ReportDetailResponse`, `ReportQueueResponse`
  - `ReportScheduleCreate`, `ReportScheduleUpdate`, `ReportScheduleResponse`
- Tagging:
  - `TaggingSettingsUpdate`, `TaggingSettingsResponse`, `TaggingSettingsBundleResponse`
  - `TaggingRuleWrite`, `TaggingRuleResponse`
  - `TaggingRulePreviewRequest`, `TaggingRulePreviewItem`, `TaggingRulePreviewResponse`
  - `TaggingReapplyRequest`, `TaggingReapplyResponse`
- `SavedViewCreate`, `SavedViewUpdate`, `SavedViewResponse`
  - `query_json` is a typed saved-view payload with `schema_version`, `version`, `rss_filters`, `alert_filters`, `windows`, and `ui`
- `ApiTokenCreateRequest`, `ApiTokenCreateResponse`, `ApiTokenResponse`
  - `ApiTokenCreateRequest` also accepts `current_password` for cookie-session step-up when creating durable API tokens from the browser
- `UserCreateRequest`, `UserUpdateRequest`, `UserAdminResponse`
- `AuditLogResponse`, `AuditLogListResponse`
- `AuditLogExportResponse`
- Stats family (`TotalsSummary`, `ActivitySummary`, `DerivedSummary`, `StatusPoint`, `DailyVolumePoint`, `FeedStats`, `DomainPoint`, and time-series schemas)
  - Includes activity heatmap contracts: `ActivityHeatmapDayRow`, `ActivityHeatmapResponse`
  - Includes signal radar contracts: `SignalRadarAxisPoint`, `SignalRadarResponse`
- Access governance:
  - IAM permission, effective-access, role, group, membership, and assignment
    schemas
  - service-account, temporary-elevation, action-approval, and access-review
    schemas
  - data-policy state, handling-label mutation, preflight blocker, route-manifest
    evidence, and mode-transition schemas
- Data lifecycle:
  - policy draft/update and fixed target catalog responses
  - expiring aggregate preview request/response
  - manual run, cancellation, run detail, and paginated run-history contracts

## Indicator Evidence and Automation Storage

Migrations `0107_intel_assessments` and `0108_webhook_automation` add these
contracts while preserving existing IoC identities and notification templates:

| Storage | Purpose |
| --- | --- |
| `iocs.value_digest` | Generated UTF-8 SHA-256 uniqueness key so full URL values fit PostgreSQL indexes; full normalized and raw values remain stored. |
| `item_iocs.evidence_json` | Up to three original passages per article/indicator, with source offsets and normalization provenance; `occurrences` retains the total count. |
| `item_intel_states` | Current source/extraction fingerprints, captured handling label, semantic indicator hash and extraction revision. |
| `team_intel_states` | Per-team, per-item semantic revision for targeted assessment change events. |
| `indicator_assessments`, `indicator_assessment_history` | Team verdicts, reasons, expiry, reviewed source/extraction revisions, captured handling label and versioned history. |
| `indicator_suppressions`, `indicator_suppression_history` | Exact canonical indicator exclusions for one team, manager-controlled versions, active/expiry state and history. |
| `webhook_credential_profiles` | Owner-scoped encrypted secrets, separate `auth_changed_at` and `signing_changed_at` dates, public configuration flags and optimistic revision. Unknown dates remain null across adoption. See [credential review](../pages/runtime-metrics.md). |
| `notification_webhooks` additions | `payload_mode` defaults to `template`; nullable `conditions_json` and `credential_profile_id` preserve legacy defaults. |

The generated digest uses the migration-owned `threatlens_indicator_digest`
SQL function. Normal runtime inserts compute it without administrative
privileges. The existing IoC upsert constraint name remains stable for older
callers. A downgrade refuses incompatible long URLs or configured automation
rather than discarding data or weakening subscription conditions.

Assessment history follows its parent item/team; current article-body retention
does not erase derived evidence. Current access checks retain captured source
labels after feed relabeling. Credential profiles participate in encrypted-data
inventory, including previous-key and unreadable-key diagnostics. See
[team indicator review](../pages/teams.md) and
[automation contracts](../pages/intelligence-automation.md) for lifecycle rules.

## Team AI, Distribution and Delegated MCP State

Migrations 0116–0122 extend the durable automation and AI state without changing
existing personal credential formats or default provider selection:

| Storage | Purpose and lifecycle |
|---|---|
| `notification_webhooks.team_id`, `automation_executions.team_id` | Optional retained team ownership. Team deletion is restricted while history/obligations remain; user removal preserves team-owned rows. Personal deletion keeps its previous behavior. |
| `automation_receiver_credentials` | Destination/team-bound token hashes, issuer, expiry, revocation and last use. Plaintext is issued once. Receiver controls remain distinct from ordinary evidence access. |
| `automation_executions.archived_at` | Hides eligible cold receipts from ordinary lists while preserving action identity, callbacks, evidence and findings. |
| `ai_article_continuations` | Idempotent acceptance, exact progress revision, added section/token allowance, task identity and encrypted accepting authority. |
| `ai_qualifications` | Saved provider revision, selected synthetic feature probes, conservative token reservations, durable results and encrypted accepting authority. Uses the existing task/receipt lifecycle. |
| `team_ai_governance` | Approved provider choices, selected override, handling constraints, team allocation and optimistic policy revision. |
| Shared AI quota state | Minute request/token windows and team-attributed reservations extend the existing account-group and hourly budget contracts. |
| `team_hunt_claims` additions | Priority, review deadline, optimistic review version and deduplicated reminder/acknowledgement state. Investigation execution remains separate. |
| `team_hunt_views` | Named, versioned team filters for the hunt queue. |
| `publication_consumers` | Team registrations, captured authority, token hash, idempotency digest, expiry/revocation/retirement, replay generation and reconciliation position. |
| `publication_subscriptions`, `publication_changes` | Unique consumer/publication membership, monotonic revisions and sequence numbers, stable change IDs and acknowledgements. Subscribed publications cannot disappear through ordinary retention. |
| `mcp_oauth_clients`, `mcp_oauth_codes` | Explicit client/callback registrations and single-use code hashes bound to user, PKCE, resource, scopes, handling ceiling and expiry. |
| `mcp_delegations` | MCP resource and handling ceiling attached to a short-lived `api_tokens` row. The `tlmcp_` family is rejected by ordinary API authentication. Terminal grants use an indexed, bounded cleanup; audit identities remain. |

Continuation, qualification and consumer authorization snapshots participate in
secret-key inventory and rotation. Code/token values are not stored in plaintext.
Downgrades refuse to discard retained integration obligations, accepted AI work,
governance, hunt review state, consumer ledgers or usable delegated grants. See the
[expansion assessment](../reviews/2026-09-27-team-ai-automation-expansion.md) and
linked feature guides for limits, recovery procedures and archival prerequisites.

## Frontend Type Mirrors (`web/src/types/api.ts`)

The frontend mirrors backend contracts for all major payloads:

- Auth and users: `User`, `TokenResponse`, `UserCreateRequest`, `UserUpdateRequest`
- Tokens: `ApiToken`, `ApiTokenCreateResponse`
- Audit: `AuditLog`, `AuditLogListResponse`
- Saved views: `SavedView`
- Stats: `StatsOverviewResponse`, `StatsFeedTimeSeriesResponse`, `StatsActivityHeatmapResponse`, `StatsSignalRadarResponse` and nested types
- Feeds/import-export metadata: `Feed`, `FeedMetadataResponse`, `FeedImportEntry`, `FeedExportResponse`, `FeedImportResponse`
- Items/detail/graph: `ItemListEntry`, `ItemListResponse`, `ItemDetail`, `ItemGraphResponse`
- Data lifecycle: policy, target, preview, run, and paginated run-history mirrors
- Tags: `Tag`
- Alerts: `AlertInterest`, `AlertMatchReference`, `AlertMatchEntry`, `AlertMatchListResponse`
- Notifications: `NotificationTemplateVariable`, `NotificationWebhook`, `NotificationWebhookWriteRequest`, `NotificationWebhookTestResponse`, `NotificationWebhookDelivery`, `NotificationWebhookDeliveryListResponse`
- Indicator evidence, reviews and suppressions: `web/src/types/indicators.ts`.
- Webhook condition trees, credential metadata and previews: `web/src/types/webhookAutomation.ts`.
- Tagging: `TaggingSettings`, `TaggingRule`, `TaggingSettingsBundleResponse`, `TaggingRuleWriteRequest`, `TaggingRulePreviewResponse`, `TaggingReapplyResponse`
- Reporting: `ReportCapabilities`, `ReportPreview`, `ReportTemplate`, `ReportListItem`, `ReportDetail`, `ReportSchedule`, `ReportQueueResponse`
- Governance: IAM roles/groups, data-policy state and preflight evidence,
  service-account/access-review/elevation summaries, and action-approval queues


## Bounded research state

Migration `0126_ai_research` adds personal research and administrator-controlled
connector stores:

Migration `0127_research_deadlines` adds a partial `(deadline_at, id)` index for
queued/running research maintenance; it leaves retained history unchanged.

| Model | State and lifecycle |
| --- | --- |
| `ResearchSession` | Personal owner/title, structural revision and hashed idempotency intent. Owner deletion cascades; history is paged and terminal sessions can be deleted. |
| `ResearchRun` | Composite session/owner boundary, unique retained AI task, accepted request hash, status/revision, encrypted authority/payload/source snapshots, cumulative reservations/calls and absolute deadline. Referenced AI tasks resist history pruning until research history is removed. |
| `ResearchStep` | Unique run/round, request fingerprint, encrypted planner completion/tool result, state/error and elapsed time. Known completions commit with their provider receipts; stopped runs do not replay uncertain operations. |
| `ResearchConnector` | Exact endpoint/protocol, encrypted origin-bound credential, outbound label allowlist, separate returned-evidence label, enablement and configuration revision. The storage fallback result label is quarantine; the admin API requires an explicit active label. |
| `ResearchConnectorTool` | Bounded normalized definition/input schema and digest, discovery configuration revision, explicit approval/approver/time and monotonic approval revision. Grants bind all these revisions and the result label. |

Native run/step question, answer and tool bodies require versioned ciphertext;
executable steps additionally require an object payload. Terminal cleanup preserves
unreadable original bytes. Operational model
exchange history is retained separately under AI access policy; see the research
guide for administrator visibility. Ordinary AI operations redact sealed
report-command credentials. Label floors include selected external results
before planning. Post-restore quarantine stops native runs/steps, disables
connections, removes their credentials and revokes approvals. See
[Research](../pages/research.md) and [ADR 0009](../architecture/0009-ai-research-and-mcp-commands.md).

Migration `0128_item_navigation` adds
`ix_items_published_navigation (published_at DESC NULLS LAST, first_seen_at DESC, id DESC)`
for deterministic publication keyset reads. It changes no retained rows or public
legacy page fields. Apply it with stopped writers and index-build disk/I/O
headroom; downgrade removes only this index. The additive article-library cursor
and bounded statistics response contracts are described in
[article navigation](../pages/item-navigation.md) and the generated API reference.
