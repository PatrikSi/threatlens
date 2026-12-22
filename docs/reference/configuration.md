# Configuration and Deployment

## Runtime Topology

`docker-compose.yml` defines these services:

- `db`: PostgreSQL 16 (`5432`)
- `redis`: Redis 7 (`6379`)
- `migrate`: one-shot Alembic schema upgrade using the migration database role
- `api`: FastAPI (internal only on `8000`)
- `worker`: Celery worker for ingestion and processing queues
- `worker-ai`: isolated Celery worker for AI enrichment, daily briefs, and report generation; it consumes `ai`, the legacy `ai-reports-v2` queue, and the editorial-capable `ai-reports-v3` queue
- `worker-exports`: isolated Celery worker for background export generation; it consumes only `exports-v1`, with one execution slot by default
- `worker-maintenance`: isolated Celery worker for scheduler heartbeats, outbox recovery, fixed housekeeping, and policy-driven lifecycle tasks; it consumes both `maintenance` and the versioned `lifecycle-v1` queue
- `worker-notifications`: isolated Celery worker for integration event routing and outbound deliveries
- `beat`: Celery beat scheduler
- `web`: Nginx serving Vite build (`3000`) and reverse proxying only `/api/v1/*` plus `/api/openapi.json` to `api`

## Published HTTP Paths

- Browser/API base through the bundled web proxy: `/api/v1`
- OpenAPI schema through the bundled web proxy: `/api/openapi.json`
- Internal backend service versioned base: `/v1`
- Compatibility aliases on the backend service root are intentionally outside the published contract, excluded from the OpenAPI schema, and not exposed through the bundled web proxy

## Backend Settings (`backend/app/core/config.py`)

`Settings` is loaded from process environment first, then `.env` (via `pydantic-settings`), with these code defaults. The shipped `.env.example` deliberately overrides some of them with more production-oriented values for the default compose stack.

| Variable | Default | Purpose |
|---|---:|---|
| `APP_ENV` (`app_env`) | `development` | Environment mode, drives production validation rules. |
| `DATABASE_URL` (`database_url`) | `postgresql+psycopg://postgres:postgres@db:5432/threatlens` | SQLAlchemy database URL. This code default is development-only; production rejects the default `postgres:postgres` credential pair. The bundled Compose stack and generated env use the limited runtime role (`threatlens_runtime` by default) for application services. |
| `REDIS_URL` (`redis_url`) | `redis://redis:6379/0` | Celery broker/result backend and worker coordination. This code default is development-only; production requires a password-bearing Redis URL. |
| `POSTGRES_PASSWORD` (`postgres_password`) | _(empty)_ | Recovery administrator password for the bundled database service; never forwarded to runtime services. Explicit runtime DATABASE_URL credentials are validated separately. |
| `REDIS_PASSWORD` (`redis_password`) | _(empty)_ | Redis service password used by the bundled compose stack. Production requires an explicit non-default value. |
| `JWT_SECRET` (`jwt_secret`) | _(empty)_ | JWT signing key. In non-production, missing or placeholder values fall back to a deterministic development-only secret derived from the local runtime settings; production requires an explicit strong value. |
| `APP_DATA_ENCRYPTION_KEY` (`app_data_encryption_key`) | _(empty)_ | Dedicated secret used for encrypting stored webhook/request secrets and previews at rest. Keep distinct from `JWT_SECRET`. In non-production, missing or placeholder values fall back to a deterministic development-only key derived from the local runtime settings unless `REQUIRE_EXPLICIT_DATA_ENCRYPTION_KEY=true`; production requires an explicit strong value. |
| `APP_DATA_ENCRYPTION_PREVIOUS_KEYS` (`app_data_encryption_previous_keys`) | _(empty)_ | Optional comma-separated decryption fallback keys for data-encryption rotation and legacy ciphertext migration. Preserve these with backups until all old ciphertext has been rotated. Local TOTP secrets rotate after successful use; users must regenerate unused recovery codes before retiring the corresponding fallback key. |
| `REQUIRE_EXPLICIT_DATA_ENCRYPTION_KEY` (`require_explicit_data_encryption_key`) | `false` | Forces `APP_DATA_ENCRYPTION_KEY` to be explicitly set even outside production. Use this for any deployment with durable volumes, backups, or long-lived test data. |
| `JWT_ALGORITHM` (`jwt_algorithm`) | `HS256` | JWT signature algorithm. |
| `JWT_EXPIRES_MINUTES` (`jwt_expires_minutes`) | `1440` | Access token TTL in minutes. |
| `ALLOW_LEGACY_UNSCOPED_TOKENS` (`allow_legacy_unscoped_tokens`) | `false` | Whether API tokens with empty scope lists are accepted. |
| `MCP_ENABLED` (`mcp_enabled`) | `false` | Enables the optional MCP endpoint for saved reads and separately gated report commands at `/api/v1/mcp` through the web proxy. Requires explicitly scoped local bearer credentials; see [MCP setup](../pages/mcp.md). |
| `MCP_OAUTH_ENABLED` (`mcp_oauth_enabled`) | `false` | Enable pre-registered public OAuth clients, explicit browser consent and short-lived MCP-only access tokens. Requires a public HTTPS application origin in `PUBLIC_APP_URL`. |
| `MCP_REPORT_COMMANDS_ENABLED` (`mcp_report_commands_enabled`) | `false` | Human-only reviewed draft commands; also requires MCP and literal `write:mcp` plus report permissions. No automatic publication or delivery. |
| `RESEARCH_ENABLED` (`research_enabled`) | `false` | Enables explicit bounded native research using the report-provider route and AI queue. Saved history remains readable with current source permissions. See [Research](../pages/research.md). |
| `RESEARCH_EXTERNAL_MCP_ENABLED` (`research_external_mcp_enabled`) | `false` | Enables separately approved outbound read tools. Each run opts in; input ceilings and returned-evidence handling labels apply. |
| `MCP_ALLOWED_ORIGINS` (`mcp_allowed_origins`) | empty | Comma-separated exact HTTP(S) Origin allowlist for MCP browser clients, separate from `CORS_ORIGINS`. Empty rejects all requests carrying Origin. |
| `MCP_REQUEST_MAX_BYTES` (`mcp_request_max_bytes`) | `16384` | Maximum MCP request-body bytes; range 1,024–65,536. |
| `MCP_RESPONSE_MAX_BYTES` (`mcp_response_max_bytes`) | `65536` | Maximum complete MCP JSON-response bytes; range 16,384–65,536, including text and structured-content copies. |
| `MCP_REQUEST_TIMEOUT_SECONDS` (`mcp_request_timeout_seconds`) | `15` | MCP SQL/output/transfer deadline; range 1–30 seconds. Initial database checkout and cleanup may overrun it under ordinary database timeouts; see [MCP operating limits](../pages/mcp.md#protocol-and-operating-limits). |
| `MCP_RATE_LIMIT_PER_MINUTE` (`mcp_rate_limit_per_minute`) | `60` | Redis-backed MCP request allowance per authenticated principal; source-IP allowance is five times this value. Range 1–10,000. |
| `MCP_MAX_CONCURRENT_REQUESTS` (`mcp_max_concurrent_requests`) | `4` | Configured MCP request cap per API process; range 1–64. Effective admission is the smaller of this value and half of `DATABASE_POOL_SIZE + DATABASE_MAX_OVERFLOW`, rounded down. Enabling MCP requires pool capacity of at least two. |
| `ALLOW_SELF_REGISTRATION` (`allow_self_registration`) | `false` | Enables/disables `/auth/register`. |
| `DEFAULT_API_TOKEN_EXPIRY_DAYS` (`default_api_token_expiry_days`) | `90` | Default token lifetime if not supplied. |
| `AI_ENABLED` (`ai_enabled`) | `false` | Enables AI routes, nav visibility, enrichment, and daily-brief features. |
| `AI_API_KEY` (`ai_api_key`) | _(empty)_ | Optional bearer key for the legacy AI settings, sent only to the HTTPS origin configured by `AI_API_KEY_BASE_URL`. Existing legacy endpoints with another origin continue without this key. Named providers use their own encrypted keys and never inherit this value. See [provider setup](../pages/ai.md#set-up-named-providers). |
| `AI_API_KEY_BASE_URL` (`ai_api_key_base_url`) | `https://api.openai.com` | Destination binding for the legacy `AI_API_KEY`: the endpoint must match its HTTPS scheme, host, and effective port (omitted port means 443). URL paths do not restrict credential use. For Gemini, set this to `https://generativelanguage.googleapis.com` and enter the compatible API base and model separately in AI settings. |
| `AI_RESPONSE_MAX_BYTES` (`ai_response_max_bytes`) | `2000000` | Cap on encoded and decoded provider response bytes, including errors; 1,024–16,000,000. See [outbound budgets](outbound-request-budgets.md). |
| `PUBLIC_APP_URL` (`public_app_url`) | _(empty)_ | Optional public browser URL, without credentials/query/fragment, used to make report integration links absolute. |
| `AUTH_PASSKEYS_ENABLED` (`auth_passkeys_enabled`) | `false` | Enable local [passkey sign-in](../pages/authentication.md) with an HTTPS origin and secure cookies. |
| `AI_REDACTION_PATTERNS_JSON` (`ai_redaction_patterns_json`) | _(empty)_ | [Regular expressions](../pages/ai-redaction.md) to mask content before provider submission. |
| `OUTBOUND_CONNECTOR_ORIGINS_JSON` (`outbound_connector_origins_json`) | _(empty)_ | [Exact allowed origins by connector](outbound-request-budgets.md) for outbound traffic. |
| `EXPOSE_API_DOCS_IN_PRODUCTION` (`expose_api_docs_in_production`) | `false` | Keeps `/docs` and `/redoc` disabled by default in production. |
| `EXPOSE_OPENAPI_SCHEMA_IN_PRODUCTION` (`expose_openapi_schema_in_production`) | `true` | Keeps the machine-readable OpenAPI contract available at `/openapi.json` by default. Set to `false` if the schema is distributed only as a checked-in artifact. |
| `ADMIN_EMAIL` (`admin_email`) | `admin@example.com` | Seed admin identity. When seeding runs, the login email schema validates and normalizes it before database access; invalid or special-use domains fail with an actionable error. |
| `ADMIN_PASSWORD` (`admin_password`) | `admin123` | Seed admin password; 1–256 characters with no carriage returns or line feeds. Seeding validates both login fields before opening a database session. |
| `FETCH_USER_AGENT` (`fetch_user_agent`) | `ThreatLensBot/1.0 (+https://localhost)` | User-Agent for feed/article HTTP requests. |
| `FEED_CONNECT_TIMEOUT_SECONDS` (`feed_connect_timeout_seconds`) | `5` | Feed HTTP connect timeout. |
| `FEED_READ_TIMEOUT_SECONDS` (`feed_read_timeout_seconds`) | `15` | Feed HTTP read timeout. |
| `FEED_TOTAL_TIMEOUT_SECONDS` (`feed_total_timeout_seconds`) | `60` | Total feed HTTP deadline across DNS, connection, headers, redirects, and body; greater than zero and at most 300 seconds. |
| `FEED_MAX_BYTES` (`feed_max_bytes`) | `2000000` | Max feed response size before rejection. |
| `ARTICLE_CONNECT_TIMEOUT_SECONDS` (`article_connect_timeout_seconds`) | `5` | Article HTTP connect timeout. |
| `ARTICLE_READ_TIMEOUT_SECONDS` (`article_read_timeout_seconds`) | `20` | Article HTTP read timeout. |
| `ARTICLE_TOTAL_TIMEOUT_SECONDS` (`article_total_timeout_seconds`) | `90` | Total article HTTP deadline including fallback attempts and domain-slot waits; greater than zero and at most 300 seconds. |
| `ARTICLE_MAX_BYTES` (`article_max_bytes`) | `4000000` | Max article response size before rejection. |
| `ALLOW_PRIVATE_NETWORK_FETCH` (`allow_private_network_fetch`) | `false` | Allows feed and article fetches to private-network or internal-only hosts when explicitly enabled. |
| `ALLOW_PRIVATE_NETWORK_AI` (`allow_private_network_ai`) | `false` | Allows AI requests to private-network or internal-only hosts when explicitly enabled. Publicly routable AI endpoints must still use `https`. |
| `ALLOW_PRIVATE_NETWORK_WEBHOOKS` (`allow_private_network_webhooks`) | `false` | Separately allows notification webhook deliveries to private-network or internal-only hosts when explicitly enabled. |
| `ALLOW_PRIVATE_NETWORK_OIDC` (`allow_private_network_oidc`) | `false` | Allows OIDC discovery, token, JWKS, and UserInfo requests to private-network or internal-only identity providers. Public endpoints must use `https`; enable this only for explicitly trusted internal IdPs. |
| `ALLOW_INSECURE_HTTP_OIDC` (`allow_insecure_http_oidc`) | `false` | Allows publicly routable OIDC endpoints and the configured ThreatLens callback origin to use plaintext `http`. Private/internal OIDC endpoints still require `ALLOW_PRIVATE_NETWORK_OIDC=true`. Keep disabled outside isolated development environments. |
| `OUTBOUND_MAX_REDIRECTS` (`outbound_max_redirects`) | `5` | Redirect hop cap for outbound fetches. |
| `PER_DOMAIN_CONCURRENCY` (`per_domain_concurrency`) | `2` | Redis-coordinated per-domain cap shared by feed fetches, metadata probes, redirects, and article fetches. |
| `AUTH_LOGIN_MAX_ATTEMPTS` (`auth_login_max_attempts`) | `8` | Failed login attempts allowed in window before temporary lockout. |
| `AUTH_LOGIN_IP_MAX_ATTEMPTS` (`auth_login_ip_max_attempts`) | `50` | Failed login attempts allowed per client IP in the same window. Must be at least `AUTH_LOGIN_MAX_ATTEMPTS`. |
| `AUTH_LOGIN_WINDOW_SECONDS` (`auth_login_window_seconds`) | `300` | Sliding window for failed login attempt counting. |
| `AUTH_LOGIN_LOCKOUT_SECONDS` (`auth_login_lockout_seconds`) | `900` | Login lockout duration after threshold breaches. |
| `AUTH_SESSION_ABSOLUTE_TTL_SECONDS` (`auth_session_absolute_ttl_seconds`) | `86400` | Maximum lifetime of an opaque browser session, regardless of activity. |
| `AUTH_SESSION_IDLE_TTL_SECONDS` (`auth_session_idle_ttl_seconds`) | `43200` | Maximum inactivity period for an opaque browser session. Must not exceed the absolute lifetime. |
| `AUTH_SESSION_ACTIVITY_UPDATE_SECONDS` (`auth_session_activity_update_seconds`) | `300` | Minimum interval between best-effort session activity writes. Must not exceed the idle lifetime. |
| `AUTH_SESSION_RETENTION_DAYS` (`auth_session_retention_days`) | `30` | Bootstrap retention for the inactive-session lifecycle policy. |
| `AUTH_MAX_ACTIVE_SESSIONS_PER_USER` (`auth_max_active_sessions_per_user`) | `100` | Maximum concurrently active opaque browser sessions for one account. Creating another session revokes the oldest excess sessions; inactive history is retained separately. |
| `AUTH_MFA_CHALLENGE_COOKIE_NAME` (`auth_mfa_challenge_cookie_name`) | `threatlens_mfa_challenge` | HttpOnly cookie containing the short-lived local MFA login challenge. Use a name distinct from the auth, CSRF, and OIDC transaction cookies. |
| `AUTH_MFA_CHALLENGE_TTL_SECONDS` (`auth_mfa_challenge_ttl_seconds`) | `300` | Lifetime of a local MFA login challenge. |
| `AUTH_MFA_CHALLENGE_MAX_ATTEMPTS` (`auth_mfa_challenge_max_attempts`) | `6` | Maximum invalid MFA submissions accepted by one login challenge before it is invalidated. |
| `AUTH_MFA_PENDING_ENROLLMENT_TTL_SECONDS` (`auth_mfa_pending_enrollment_ttl_seconds`) | `900` | Lifetime of an unconfirmed TOTP enrollment. Expired enrollments must be restarted. |
| `AUTH_TOTP_ISSUER` (`auth_totp_issuer`) | `ThreatLens` | Issuer label displayed by authenticator applications. Changing it does not invalidate existing secrets but changes newly generated provisioning URIs. |
| `AUTH_RECENT_AUTH_SECONDS` (`auth_recent_auth_seconds`) | `600` | Maximum age accepted for sensitive recent-authentication checks. OIDC account linking and OIDC provider control-plane changes require a signed or locally verified proof within this window; ordinary OIDC sign-in remains compatible with providers that omit `auth_time`. |
| `AUTH_OIDC_ADMIN_MFA_ACR_VALUES` (`auth_oidc_admin_mfa_acr_values`) | empty | Optional comma-separated allow-list of signed OIDC `acr` values accepted for administrator MFA recovery. Empty means no additional ACR constraint; it does not waive AMR verification. Example: `urn:company:loa:2,urn:company:loa:3`. |
| `AUTH_OIDC_ADMIN_MFA_AMR_VALUES` (`auth_oidc_admin_mfa_amr_values`) | `mfa` | Comma-separated allow-list of signed OIDC `amr` values accepted as external MFA. At least one configured value must occur in the ID token. An empty list fails closed and disables OIDC-backed administrator MFA recovery. Example: `mfa,otp,hwk`. |
| `REDIS_CONNECT_TIMEOUT_SECONDS` (`redis_connect_timeout_seconds`) | `2.0` | Connection timeout for Redis-backed coordination and rate-limit operations. |
| `REDIS_SOCKET_TIMEOUT_SECONDS` (`redis_socket_timeout_seconds`) | `2.0` | Socket operation timeout for Redis-backed coordination and rate-limit operations. |
| `DATABASE_CONNECT_TIMEOUT_SECONDS` (`database_connect_timeout_seconds`) | `5` | PostgreSQL connection establishment timeout. |
| `DATABASE_STATEMENT_TIMEOUT_MS` (`database_statement_timeout_ms`) | `30000` | PostgreSQL statement timeout applied to application connections. |
| `DATABASE_POOL_TIMEOUT_SECONDS` (`database_pool_timeout_seconds`) | `10` | Maximum wait for an available pooled database connection. |
| `DATABASE_POOL_SIZE` (`database_pool_size`) | `2` | Maximum persistent main-pool connections per process; Compose API overrides to 8 and export workers to 4. Limited AI calls additionally use one dedicated admission connection per executing process; include it in the [connection inventory](../pages/runtime-budgets.md#database-connection-inventory). |
| `DATABASE_MAX_OVERFLOW` (`database_max_overflow`) | `0` | Extra connections beyond the pool; Compose API permits 2. Never set unlimited overflow. |
| `DATABASE_LOCK_TIMEOUT_MS` (`database_lock_timeout_ms`) | `5000` | Maximum wait for each database lock acquisition; does not expire already-held authorization fences. |
| `DATABASE_OPERATION_TIMEOUT_SECONDS` (`database_operation_timeout_seconds`) | `30` | Shared SQL deadline for bounded repair and lifecycle operations. External transfers retain their own deadlines. |
| `PROCESSING_DISPATCH_MAX_IN_FLIGHT` (`processing_dispatch_max_in_flight`) | `200` | Global admission ceiling for unfinished processing publications. |
| `PROCESSING_DISPATCH_BATCH_SIZE` (`processing_dispatch_batch_size`) | `50` | Maximum repair publications admitted per dispatch sweep. |
| `PROCESSING_DISPATCH_PER_FEED` (`processing_dispatch_per_feed`) | `5` | Per-feed admission allowance for fair processing repair. |
| `PROCESSING_CLAIM_LEASE_SECONDS` (`processing_claim_lease_seconds`) | `300` | Lease duration for processing ownership and crash recovery. |
| `PROCESSING_MAX_ATTEMPTS` (`processing_max_attempts`) | `5` | Maximum automatic attempts before operator attention is required. |
| `PROCESSING_RECOVERY_MAX_ITEMS` (`processing_recovery_max_items`) | `100` | Maximum explicitly selected item stages in a recovery request. |
| `PROCESSING_RECOVERY_MAX_RETAINED` (`processing_recovery_max_retained`) | `1000` | Admission ceiling for retained recovery runs, including active and terminal runs. |
| `PROCESSING_RECOVERY_RETENTION_SECONDS` (`processing_recovery_retention_seconds`) | `604800` | Lifetime of terminal recovery run details and idempotency receipts; cleanup is bounded per sweep. |
| `CLASSIFICATION_FRESHNESS_SECONDS` (`classification_freshness_seconds`) | `600` | Queue-age objective for the current classification source version. |
| `TAGGING_FRESHNESS_SECONDS` (`tagging_freshness_seconds`) | `900` | Queue-age objective for incomplete automatic tagging. |
| `EXPORT_FRESHNESS_SECONDS` (`export_freshness_seconds`) | `600` | Queue-age objective for accepted export jobs waiting to start. |
| `API_TOKEN_LAST_USED_UPDATE_INTERVAL_SECONDS` (`api_token_last_used_update_interval_seconds`) | `300` | Minimum interval between `last_used_at` writes per API token. |
| `OIDC_TRANSACTION_COOKIE_NAME` (`oidc_transaction_cookie_name`) | `threatlens_oidc_transaction` | HttpOnly cookie used for the short-lived OIDC state, nonce, and PKCE transaction. |
| `OIDC_TRANSACTION_TTL_SECONDS` (`oidc_transaction_ttl_seconds`) | `600` | Maximum age of an OIDC sign-in, account-link, or explicit reauthentication transaction. Transactions are fenced to the provider configuration revision and, for account-bound flows, the exact opaque session and account security generation. |
| `OIDC_ACCESS_GRANT_TTL_SECONDS` (`oidc_access_grant_ttl_seconds`) | `86400` | Lease lifetime for custom role and group assignments materialized from OIDC claims. Active, eligible users renew leases during sign-in; expired leases are ignored by authorization even before cleanup. Reducing the value also shortens existing leases at the next synchronization. |
| `OIDC_CALLBACK_PATH` (`oidc_callback_path`) | `/api/v1/auth/oidc/callback` | Public callback path appended to the configured ThreatLens origin. Use `/v1/auth/oidc/callback` only when exposing the API directly without the bundled web proxy. |
| `OIDC_METADATA_CACHE_SECONDS` (`oidc_metadata_cache_seconds`) | `300` | In-process cache lifetime for validated provider discovery metadata. |
| `OIDC_CONNECT_TIMEOUT_SECONDS` (`oidc_connect_timeout_seconds`) | `5` | Connect timeout for discovery, token, JWKS, and UserInfo requests. |
| `OIDC_READ_TIMEOUT_SECONDS` (`oidc_read_timeout_seconds`) | `10` | Read/write timeout for OIDC provider requests. |
| `OIDC_TOTAL_TIMEOUT_SECONDS` (`oidc_total_timeout_seconds`) | `30` | Total deadline for each discovery, token, JWKS, or UserInfo HTTP exchange including DNS and redirects; greater than zero and at most 300 seconds. |
| `OIDC_MAX_RESPONSE_BYTES` (`oidc_max_response_bytes`) | `1000000` | Maximum accepted response size for each OIDC provider endpoint. |
| `CORS_ORIGINS` (`cors_origins`) | `http://localhost:3000,http://127.0.0.1:3000` | Allowed browser origins. Supports CSV parsing. |
| `TRUSTED_PROXY_CIDRS` (`trusted_proxy_cidrs`) | _(empty)_ | Trusted proxy CIDRs permitted to append `X-Forwarded-For`. Leave empty unless the API is behind a reverse proxy whose container or network CIDR you explicitly control; broad Docker bridge or private-network ranges let sibling containers spoof client IPs. |
| `TRUSTED_PROXY_HOSTS` (`trusted_proxy_hosts`) | _(empty)_ | Exact trusted proxy hostnames resolved at startup into client-address networks. The bundled compose stack sets this to `web`; prefer CIDRs when addresses are stable. |
| `ALLOWED_HOSTS` (`allowed_hosts`) | `api,localhost,127.0.0.1,::1` | Backend Host header allowlist enforced by FastAPI. Add public hostnames when exposing the API service directly or behind a proxy that preserves the public Host header. |
| `AUTH_COOKIE_NAME` (`auth_cookie_name`) | `threatlens_session` | HttpOnly auth cookie name for browser sessions. |
| `AUTH_COOKIE_DOMAIN` (`auth_cookie_domain`) | _(empty)_ | Optional cookie domain override for browser session and CSRF cookies. |
| `AUTH_COOKIE_PATH` (`auth_cookie_path`) | `/` | Cookie path applied to browser session and CSRF cookies. |
| `AUTH_COOKIE_SECURE` (`auth_cookie_secure`) | `false` | Require HTTPS for session cookie. Must be `true` in production. |
| `AUTH_COOKIE_SAMESITE` (`auth_cookie_samesite`) | `lax` | SameSite mode for auth and CSRF cookies. |
| `AUTH_CSRF_COOKIE_NAME` (`auth_csrf_cookie_name`) | `threatlens_csrf` | CSRF cookie name. |
| `AUTH_CSRF_HEADER_NAME` (`auth_csrf_header_name`) | `x-csrf-token` | Header name expected on mutating requests. |
| `AUTH_REQUIRE_CSRF` (`auth_require_csrf`) | `true` | Enables CSRF verification for cookie-authenticated mutating requests. |
| `PROBE_FEED_METADATA_ON_CREATE` (`probe_feed_metadata_on_create`) | `false` | Optional synchronous metadata probing during feed create. |
| `PROBE_FEED_METADATA_ON_IMPORT` (`probe_feed_metadata_on_import`) | `false` | Optional synchronous metadata probing during feed import. |
| `MAX_METADATA_BACKFILL_TASKS_PER_REQUEST` (`max_metadata_backfill_tasks_per_request`) | `100` | Cap for metadata backfill tasks queued per request. |
| `DISPATCH_DUE_FEEDS_BATCH_SIZE` (`dispatch_due_feeds_batch_size`) | `500` | Max due feeds queued each beat cycle. |
| `DISPATCH_FEED_CLAIM_SECONDS` (`dispatch_feed_claim_seconds`) | `900` | How long a due-feed dispatch claim is held before another dispatcher may reclaim it. |
| `DISPATCH_ITEMS_MISSING_ARTICLES_BATCH_SIZE` (`dispatch_items_missing_articles_batch_size`) | `200` | Max repairable article-fetch items queued each beat cycle. |
| `DISPATCH_ITEMS_MISSING_ARTICLES_AFTER_SECONDS` (`dispatch_items_missing_articles_after_seconds`) | `300` | Grace period before missing or retryable article fetches are eligible for repair dispatch. |
| `DISPATCH_UNCLASSIFIED_ITEMS_BATCH_SIZE` (`dispatch_unclassified_items_batch_size`) | `200` | Max unclassified items queued each beat cycle. |
| `DISPATCH_ITEMS_MISSING_IOCS_BATCH_SIZE` (`dispatch_items_missing_iocs_batch_size`) | `200` | Max IOC-backfill items queued each beat cycle. |
| `DISPATCH_ITEMS_MISSING_AI_ENRICHMENT_BATCH_SIZE` (`dispatch_items_missing_ai_enrichment_batch_size`) | `200` | Max recent AI enrichment repair items queued each beat cycle. |
| `DISPATCH_ITEMS_FAILED_AI_ENRICHMENT_AFTER_SECONDS` (`dispatch_items_failed_ai_enrichment_after_seconds`) | `3600` | Grace period before failed AI enrichment rows become eligible for automatic retry. |
| `AI_AUTO_ENRICH_NEW_ITEM_MAX_AGE_HOURS` (`ai_auto_enrich_new_item_max_age_hours`) | `24` | Automatic AI enrichment only queues items whose feed `published_at` and local `first_seen_at` are both inside this window; use manual AI reprocess for older backfills. |
| `AI_DAILY_BRIEF_SOURCE_AUDIT_LIMIT` (`ai_daily_brief_source_audit_limit`) | `500` | Max daily-brief candidate source rows loaded, prompted, and stored for source audit trails before applying the smaller brief item cap. |
| `DISPATCH_FEED_METADATA_SCAN_LIMIT` (`dispatch_feed_metadata_scan_limit`) | `250` | Feed scan cap for metadata backfill beat cycle. |
| `DISPATCH_FEED_METADATA_QUEUE_LIMIT` (`dispatch_feed_metadata_queue_limit`) | `50` | Queue cap for metadata backfill beat cycle. |
| `DISPATCH_AI_REPROCESS_BATCH_SIZE` (`dispatch_ai_reprocess_batch_size`) | `100` | Max AI reprocess items queued in one batch. |
| `CELERY_VISIBILITY_TIMEOUT_SECONDS` (`celery_visibility_timeout_seconds`) | `3600` | Redis broker visibility timeout for unacknowledged tasks. Keep this above the longest expected AI report execution to avoid duplicate queue load; stable task IDs and renewable generation fencing make a redelivery wait safely when a run exceeds it. |
| `REPORT_GENERATION_LEASE_SECONDS` (`report_generation_lease_seconds`) | `600` | Renewable database ownership lease for one report generation worker. Must be at least 360 seconds. |
| `REPORT_LEGACY_WORKER_GRACE_SECONDS` (`report_legacy_worker_grace_seconds`) | `86400` | Grace period for an unfenced report worker from an older release during a rolling upgrade. Must be at least the Celery visibility timeout; after expiry, abandoned legacy work can be reconciled safely. |
| `REPORT_TASK_INFRASTRUCTURE_MAX_RETRIES` (`report_task_infrastructure_max_retries`) | `5` | Number of bounded worker-infrastructure retries allowed outside generation-ownership waits before the report is terminalized for operator review. |
| `REPORT_TASK_INFRASTRUCTURE_RETRY_BACKOFF_SECONDS` (`report_task_infrastructure_retry_backoff_seconds`) | `30` | Initial exponential retry delay for report worker startup, ownership verification, and durable settlement failures. |
| `REPORT_TASK_INFRASTRUCTURE_RETRY_MAX_BACKOFF_SECONDS` (`report_task_infrastructure_retry_max_backoff_seconds`) | `900` | Maximum delay between bounded report worker infrastructure retries. |
| `REPORT_SCHEDULE_MAX_ATTEMPTS` (`report_schedule_max_attempts`) | `5` | Consecutive planning attempts before a transient failure is recorded as exhausted and the schedule advances. Invalid configuration failures use a smaller capped retry count before quarantine. |
| `REPORT_SCHEDULE_RETRY_BACKOFF_SECONDS` (`report_schedule_retry_backoff_seconds`) | `60` | Initial exponential delay after a report schedule planning failure. |
| `REPORT_SCHEDULE_RETRY_MAX_BACKOFF_SECONDS` (`report_schedule_retry_max_backoff_seconds`) | `3600` | Maximum report schedule planning retry delay. |
| `REPORT_DISPATCH_BATCH_SIZE` (`report_dispatch_batch_size`) | `100` | Maximum durable queued report tasks recovered in one dispatch sweep. |
| `REPORT_DISPATCH_MAX_ATTEMPTS` (`report_dispatch_max_attempts`) | `10` | Cap for the persisted consecutive publication-attempt counter used to calculate retry backoff. An unknown broker outcome remains queued and retryable rather than being terminalized. |
| `REPORT_DISPATCH_CLAIM_SECONDS` (`report_dispatch_claim_seconds`) | `60` | Time allowed for one dispatcher to publish and record a report task before another dispatcher may reclaim the attempt. |
| `REPORT_DISPATCH_START_GRACE_SECONDS` (`report_dispatch_start_grace_seconds`) | `3600` | Time a confirmed report publication may remain queued without a worker start before it is safely republished with the same task identity. Increase this above expected AI queue latency on heavily constrained deployments. |
| `REPORT_DISPATCH_RETRY_BACKOFF_SECONDS` (`report_dispatch_retry_backoff_seconds`) | `15` | Initial exponential delay after report queue publication fails. |
| `REPORT_DISPATCH_RETRY_MAX_BACKOFF_SECONDS` (`report_dispatch_retry_max_backoff_seconds`) | `900` | Maximum report queue publication retry delay. |
| `ALERT_MATCHES_KEYWORD_CAP` (`alert_matches_keyword_cap`) | `512` | Upper bound on distinct keywords considered in alert matching. |
| `STATS_TOP_DOMAINS_LIMIT` (`stats_top_domains_limit`) | `10` | Number of top domains returned in stats overview. |
| `RUN_MIGRATIONS_ON_STARTUP` (`run_migrations_on_startup`) | `false` | Legacy startup migration switch; false in bundled Compose, which uses the separate migration role and one-shot `migrate` service. |
| `SEED_ADMIN_ON_STARTUP` (`seed_admin_on_startup`) | `false` | Controls automatic admin seeding in `start-api.sh`; the default compose passes this through to the API container and keeps it disabled on worker/beat. |
| `SEED_ADMIN_FORCE_ROLE` (`seed_admin_force_role`) | `false` | Forces existing admin email user role to `admin` during seeding. |
| `SEED_ADMIN_REACTIVATE_EXISTING` (`seed_admin_reactivate_existing`) | `false` | Reactivates existing admin email user during seeding. |
| `SEED_ADMIN_RESET_PASSWORD_ON_STARTUP` (`seed_admin_reset_password_on_startup`) | `false` | Resets existing admin email user password to `ADMIN_PASSWORD` during seeding. Leave disabled except for an intentional one-time reset. |
| `LOG_LEVEL` (`log_level`) | `INFO` | Shared API, worker, and Beat threshold: `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL`. Invalid values fail startup. |
| `LOG_LEVEL_OVERRIDES` (`log_level_overrides`) | empty | Optional comma-separated `logger.name=LEVEL` overrides for focused diagnostics without raising every dependency to `DEBUG`. Invalid entries fail startup. |
| `LOG_FORMAT` (`log_format`) | `text` | `text` for human-readable console logs or newline-delimited `json` for log collectors. |
| `LOG_DETAIL` (`log_detail`) | `standard` | `verbose` adds safe request-start diagnostics and debug lifecycle events when `LOG_LEVEL=DEBUG`; bodies and credentials remain excluded. |
| `LOG_INCLUDE_CLIENT_IP` (`log_include_client_ip`) | `false` | Include the direct client address in request logs. This may be personal data. |
| `LOG_SLOW_REQUEST_MS` (`log_slow_request_ms`) | `1000` | Promote successful requests at or above this duration to warning logs. |
| `LOG_MAX_EVENT_CHARS` (`log_max_event_chars`) | `20000` | Per-message and exception text bound before diagnostic output is truncated. |
| `LOG_SQL` (`log_sql`) | `false` | Emit SQLAlchemy statements at `INFO`; bound parameter values are always hidden. |
| `HEALTH_WORKER_PING_TIMEOUT_SECONDS` (`health_worker_ping_timeout_seconds`) | `1.0` | Timeout for Celery worker ping checks on `/health/worker`, greater than 0 and at most 60 seconds. The six concurrent Operations topology probes cap their effective timeout at 8 seconds. |
| `OPERATIONS_HEALTH_HISTORY_RETENTION_DAYS` (`operations_health_history_retention_days`) | `30` | Bootstrap retention for the five-minute System health sample lifecycle policy. Must be between 1 and 3650 days. |
| `BEAT_HEARTBEAT_KEY` (`beat_heartbeat_key`) | `threatlens:beat:heartbeat` | Redis key where the Beat-to-worker heartbeat task writes timestamps. |
| `BEAT_SCHEDULER_HEARTBEAT_KEY` (`beat_scheduler_heartbeat_key`) | `threatlens:beat:scheduler-heartbeat` | Redis key updated directly after each successful Celery Beat scheduler tick. |
| `BEAT_HEARTBEAT_TTL_SECONDS` (`beat_heartbeat_ttl_seconds`) | `360` | Redis TTL for scheduler and Beat-to-worker heartbeat keys, and the minimum retention for queue-execution evidence. It must exceed the stale window. Queue evidence is retained for at least three stale windows so a stopped consumer remains distinguishable from a never-observed consumer. A legacy value equal to the stale window is accepted and normalized to stale window plus interval during upgrade. |
| `BEAT_HEARTBEAT_STALE_AFTER_SECONDS` (`beat_heartbeat_stale_after_seconds`) | `180` | Max allowed age for scheduler, round-trip, and queue execution evidence. It must cover at least two heartbeat intervals. |
| `BEAT_HEARTBEAT_INTERVAL_SECONDS` (`beat_heartbeat_interval_seconds`) | `60` | Beat interval for heartbeat and per-queue canary emission. |
| `BEAT_WATCHDOG_STARTUP_GRACE_SECONDS` (`beat_watchdog_startup_grace_seconds`) | `240` | Grace period after Beat starts before a missing or stale heartbeat forces a restart. |
| `BEAT_WATCHDOG_CHECK_INTERVAL_SECONDS` (`beat_watchdog_check_interval_seconds`) | `15` | Interval between watchdog heartbeat checks. |
| `BEAT_WATCHDOG_TERMINATE_TIMEOUT_SECONDS` (`beat_watchdog_terminate_timeout_seconds`) | `10` | Time allowed for Beat to stop before the watchdog force-kills it. |
| `NOTIFICATION_DELIVERY_ENQUEUE_BATCH_SIZE` (`notification_delivery_enqueue_batch_size`) | `100` | Delivery batch size when queueing webhook deliveries. |
| `NOTIFICATION_DELIVERY_RECOVERY_BATCH_SIZE` (`notification_delivery_recovery_batch_size`) | `100` | Delivery batch size when retrying stale webhook deliveries. |
| `NOTIFICATION_DELIVERY_SENDING_STALE_AFTER_SECONDS` (`notification_delivery_sending_stale_after_seconds`) | `120` | Age after which in-flight webhook sends are treated as stale. |
| `NOTIFICATION_DELIVERY_QUEUE_DEGRADED_AFTER_SECONDS` (`notification_delivery_queue_degraded_after_seconds`) | `300` | Age after which queued webhook deliveries are surfaced as degraded. |
| `NOTIFICATION_DELIVERY_RETRY_MAX_ATTEMPTS` (`notification_delivery_retry_max_attempts`) | `3` | Maximum automatic retry attempts for legacy notification webhook deliveries. |
| `NOTIFICATION_DELIVERY_RETRY_BACKOFF_SECONDS` (`notification_delivery_retry_backoff_seconds`) | `30` | Initial retry delay for legacy notification webhook deliveries. |
| `INTEGRATION_EVENT_ROUTING_BATCH_SIZE` (`integration_event_routing_batch_size`) | `200` | Maximum outbox events recovered per routing sweep. |
| `INTEGRATION_EVENT_ROUTING_STALE_AFTER_SECONDS` (`integration_event_routing_stale_after_seconds`) | `120` | Age after which an in-progress outbox routing claim can be recovered. |
| `INTEGRATION_EVENT_ROUTING_MAX_ATTEMPTS` (`integration_event_routing_max_attempts`) | `10` | Maximum routing attempts before an integration event moves to dead-letter state. |
| `INTEGRATION_EVENT_ROUTING_BACKOFF_SECONDS` (`integration_event_routing_backoff_seconds`) | `10` | Initial exponential delay after integration event routing fails. |
| `INTEGRATION_DELIVERY_RECOVERY_BATCH_SIZE` (`integration_delivery_recovery_batch_size`) | `200` | Maximum generic deliveries recovered per sweep. |
| `INTEGRATION_DELIVERY_RETRY_MAX_ATTEMPTS` (`integration_delivery_retry_max_attempts`) | `5` | Maximum attempts for generic connector deliveries. |
| `INTEGRATION_DELIVERY_RETRY_BACKOFF_SECONDS` (`integration_delivery_retry_backoff_seconds`) | `30` | Initial exponential retry delay. |
| `INTEGRATION_DELIVERY_RETRY_MAX_BACKOFF_SECONDS` (`integration_delivery_retry_max_backoff_seconds`) | `3600` | Retry delay ceiling. |
| `INTEGRATION_DELIVERY_CONCURRENCY_DEFER_SECONDS` (`integration_delivery_concurrency_defer_seconds`) | `5` | Delay before retrying a delivery deferred by an instance concurrency limit. |
| `INTEGRATION_DELIVERY_CIRCUIT_FAILURE_THRESHOLD` (`integration_delivery_circuit_failure_threshold`) | `5` | Consecutive retryable failures before opening an instance circuit. |
| `INTEGRATION_DELIVERY_CIRCUIT_OPEN_SECONDS` (`integration_delivery_circuit_open_seconds`) | `300` | Open-circuit cooldown before a half-open probe. |
| `INTEGRATION_DELIVERY_METRICS_DELAY_SECONDS` (`integration_delivery_metrics_delay_seconds`) | `60` | Minimum terminal-delivery age before metrics aggregation can consume it. |
| `INTEGRATION_DELIVERY_MAINTENANCE_BATCH_SIZE` (`integration_delivery_maintenance_batch_size`) | `1000` | Maximum delivery or event records processed per maintenance batch. |
| `INTEGRATION_DELIVERY_RETENTION_DAYS` (`integration_delivery_retention_days`) | `90` | Bootstrap retention for the terminal delivery-history lifecycle policy; aggregation still precedes deletion. |
| `INTEGRATION_EVENT_RETENTION_DAYS` (`integration_event_retention_days`) | `30` | Bootstrap retention for the routed/dead integration-event lifecycle policy. |
| `INTEGRATION_METRICS_RETENTION_DAYS` (`integration_metrics_retention_days`) | `730` | Bootstrap retention for the hourly integration-metrics lifecycle policy. |
| `AUDIT_LOG_RETENTION_DAYS` (`audit_log_retention_days`) | `730` | Bootstrap retention for the audit-log lifecycle policy, including event-time actor and resource identity snapshots. |
| `ACTION_APPROVAL_RETENTION_DAYS` (`action_approval_retention_days`) | `730` | Bootstrap retention for terminal action approvals and their receipts. Referenced AI runs and unresolved provider-attempt operations remain pinned. |
| `AI_TASK_HISTORY_RETENTION_DAYS` (`ai_task_history_retention_days`) | `180` | Bootstrap retention for the terminal AI task-history lifecycle policy. |
| `AI_USAGE_RETENTION_DAYS` (`ai_usage_retention_days`) | `730` | Bootstrap retention for the AI usage-history lifecycle policy. |
| `TAG_FEEDBACK_RETENTION_DAYS` (`tag_feedback_retention_days`) | `730` | Bootstrap retention for the tag-feedback lifecycle policy. |
| `INTEGRATION_RUN_RETENTION_DAYS` (`integration_run_retention_days`) | `180` | Bootstrap retention for the terminal integration-run lifecycle policy. |
| `EXPORT_MAX_ITEMS` (`export_max_items`) | `10000` | Maximum articles in a non-PDF article export. |
| `EXPORT_PDF_MAX_ITEMS` (`export_pdf_max_items`) | `500` | Maximum articles in a readable PDF bundle. Must not exceed `EXPORT_MAX_ITEMS`. |
| `EXPORT_PREVIEW_LIMIT` (`export_preview_limit`) | `25` | Maximum representative rows returned by article export preview. Must not exceed `EXPORT_MAX_ITEMS`. |
| `EXPORT_MAX_UNCOMPRESSED_BYTES` (`export_max_uncompressed_bytes`) | `250000000` | Maximum generated bytes accounted before compression and maximum final artifact size. |
| `EXPORT_LOCK_TTL_SECONDS` (`export_lock_ttl_seconds`) | `900` | Redis-backed per-user export lock lifetime and abandoned-lock recovery interval. Active exports renew the lock every third of this interval. |
| `EXPORT_JOB_TIMEOUT_SECONDS` (`export_job_timeout_seconds`) | `3600` | Background generation deadline per attempt; the worker hard limit adds 60 seconds for shutdown. |
| `EXPORT_TRANSFER_TIMEOUT_SECONDS` (`export_transfer_timeout_seconds`) | `300` | Absolute response-streaming lifetime for prepared synchronous/background exports, including client backpressure. Expiry terminates the transfer and releases its authorization fences and scratch file. |
| `EXPORT_DOWNLOAD_PREPARATION_TIMEOUT_SECONDS` (`export_download_preparation_timeout_seconds`) | `30` | Shared deadline for preparing a stored export download, including SQL, decryption, temporary writes, audit, and final authorization checks. A preparation timeout leaves the ready artifact available for retry. |
| `EXPORT_DOWNLOAD_SCRATCH_HEADROOM_BYTES` (`export_download_scratch_headroom_bytes`) | `67108864` | Free temporary-storage bytes reserved for other API work. Downloads allocate their full anonymous-file storage before decryption; insufficient space returns a retryable capacity error. API processes sharing storage must use the same `TMPDIR`. |
| `EXPORT_JOB_LEASE_SECONDS` (`export_job_lease_seconds`) | `120` | Renewable durable claim lease; expired claims are repaired by maintenance. |
| `EXPORT_JOB_RETENTION_SECONDS` (`export_job_retention_seconds`) | `86400` | Time from acceptance to expiry, including queue wait. |
| `EXPORT_JOB_MAX_ATTEMPTS` (`export_job_max_attempts`) | `3` | Maximum interrupted/retryable generation attempts. |
| `EXPORT_JOB_MAX_ACTIVE_PER_PRINCIPAL` (`export_job_max_active_per_principal`) | `2` | Maximum queued/running jobs for each human or service account. |
| `EXPORT_JOB_MAX_RETAINED` (`export_job_max_retained`) | `1000` | Global job admission cap, including terminal tombstones. |
| `EXPORT_JOB_MAX_RESERVED_BYTES` (`export_job_max_reserved_bytes`) | `4000000000` | Global conservative reservation for encrypted artifacts and bounded metadata; see [background exports](background-exports.md). |

Retention environment values seed the complete fixed lifecycle catalog atomically
on its first access after upgrade. After the catalog marker is written, change
live retention, schedule, safeguards, and record caps in **Settings > Data
lifecycle**. Restarting with different environment values does not overwrite the
catalog, and missing or partial rows fail closed instead of being recreated.

## Production Validation Rules

Invalid settings block startup; validation messages identify failed fields and
rules without printing the supplied settings dictionary.

When `APP_ENV` is `production` or `prod`:

- `JWT_SECRET` must not be `change-me` and must be at least 32 chars.
- `APP_DATA_ENCRYPTION_KEY` must be set and be at least 32 chars.
- `ADMIN_PASSWORD` must not remain `admin123`.
- `DATABASE_URL` must not use the default `postgres:postgres` credentials.
- `POSTGRES_PASSWORD` must be set to a non-default value.
- `REDIS_URL` must include a non-default password.
- `REDIS_PASSWORD` must be set to a non-default value.
- `AUTH_COOKIE_SECURE` must be `true`.
- `/docs` and `/redoc` are hidden by default unless `EXPOSE_API_DOCS_IN_PRODUCTION=true`.
- `/openapi.json` remains available by default so the machine-readable API contract is published. Set `EXPOSE_OPENAPI_SCHEMA_IN_PRODUCTION=false` to serve the contract only from the checked-in `docs/reference/openapi.json` artifact.

Outside production:

- `REQUIRE_EXPLICIT_DATA_ENCRYPTION_KEY=true` still forces `APP_DATA_ENCRYPTION_KEY` to be explicitly set before startup.

## Compose Notes

- `docker-compose.yml` can read a real `.env` file or pasteable YAML environment mappings generated by `./bootstrap.sh --print-compose-env`.
- For a new local installation, `./bootstrap.sh` generates `.env` with the complete setting inventory and comments from `.env.example`, fresh random secrets, HTTP-friendly local settings, and one-time admin seeding enabled. It requires Bash and either OpenSSL or Python 3. Generated defaults use `APP_ENV=development`, `AUTH_COOKIE_SECURE=false`, `SEED_ADMIN_ON_STARTUP=true`, and `AI_ENABLED=false`; review these before an internet-facing deployment. Bootstrap generates configuration only; run `docker compose pull` and `docker compose up -d --wait` to start the stack, then log in at `http://localhost:3000` with the printed credentials.
- An optional output filename is supported: `./bootstrap.sh threatlens.env`. Use `docker compose --env-file threatlens.env` for every subsequent Compose command. Bootstrap escapes literal dollar signs, quotes and backslashes in custom credentials; preserve the generated escaping and keep the file private.
- For a new Portainer installation, run `./bootstrap.sh --print-compose-env` from the matching repository checkout, then replace the `x-db-environment`, `x-redis-environment`, `x-migration-environment`, and `x-backend-environment` blocks at the top of the compose file with the generated YAML mappings before deploying. This mode requires Python 3 and Docker Compose v2, but no running Docker daemon. It derives mappings from the canonical Compose configuration, keeping optional settings and defaults aligned. The legacy `--print-portainer-env` alias remains supported. Treat the output as secret and preserve its escaping.
- The database service embeds role provisioning and writes it into an initialization tmpfs before calling the stock PostgreSQL entrypoint. A pasted stack needs no host copy of the provisioning script. Automatic provisioning runs only for an empty database volume; changing environment values does not provision roles or rotate credentials in an existing volume. Contributors update `scripts/database/provision-roles.sh`, run `python3 scripts/database/sync-compose-init.py`, and verify with `python3 scripts/database/sync-compose-init.py --check`.
- Keep deployed database credentials and encryption keys when upgrading. Bootstrap refuses to overwrite an existing output file by default; `--force` explicitly replaces all generated secrets and is not an upgrade procedure. Existing database volumes require the [explicit database role cutover](../pages/database-privileges.md#existing-installations-explicit-offline-cutover) when upgrading from a single database role.
- If `docker compose stop` or `down` reports `POSTGRES_RUNTIME_PASSWORD must be set`, Compose has failed configuration interpolation before executing the command. Add `POSTGRES_RUNTIME_USER`, `POSTGRES_RUNTIME_PASSWORD`, `POSTGRES_MIGRATION_USER`, and `POSTGRES_MIGRATION_PASSWORD` through the [existing-installation cutover](../pages/database-privileges.md#existing-installations-explicit-offline-cutover) while the original database container remains available. Keep its initialized `POSTGRES_USER`, `POSTGRES_PASSWORD`, and `POSTGRES_DB`; do not regenerate the whole `.env` or drop volumes to clear this error. Changing environment variables alone does not create roles in an existing volume. Use the same Compose project and environment options throughout, including both Compose files for source builds.

- The default ThreatLens application images point at GitHub Container Registry:
  - `ghcr.io/patriksi/threatlens-backend:${THREATLENS_IMAGE_TAG:-latest}` for `migrate`, `api`, `worker`, `worker-ai`, `worker-exports`, `worker-maintenance`, `worker-notifications`, and `beat`
  - `ghcr.io/patriksi/threatlens-web:${THREATLENS_IMAGE_TAG:-latest}` for `web`
- The default compose file pulls fresh ThreatLens application images during `docker compose up`. Source builds require the explicit override: `docker compose -f docker-compose.yml -f docker-compose.build.yml up -d --build`.
- Both custom Dockerfiles live under `docker/`, retaining `backend/` and `web/` as their build contexts and using the `.dockerignore` in each context. `./docker/build.sh` builds both images without a runtime `.env`; pass `backend` or `web` to build individually. See [Development Image Builds](../../docker/README.md).
- The source-build override uses `threatlens-backend:${THREATLENS_DEV_IMAGE_TAG:-dev}` for every backend service and `threatlens-web:${THREATLENS_DEV_IMAGE_TAG:-dev}` for the frontend. `THREATLENS_IMAGE_TAG` selects published images only. Export `THREATLENS_DEV_IMAGE_TAG` when using a custom tag with the helper and Compose together; the helper reads exported variables, while Compose also reads `.env`.
- `THREATLENS_IMAGE_TAG` defaults to `latest`, which tracks the newest default published image. Use a published `sha-<commit>` tag with the matching repository checkout for a pinned deployment; first confirm that commit's **Publish container images** workflow succeeded.
- `POSTGRES_PASSWORD`, `POSTGRES_RUNTIME_PASSWORD`, `POSTGRES_MIGRATION_PASSWORD`, `REDIS_PASSWORD`, `JWT_SECRET`, `APP_DATA_ENCRYPTION_KEY`, and `ADMIN_PASSWORD` are required by Compose interpolation unless the generated YAML mappings supply their values directly. `DATABASE_URL`, `MIGRATION_DATABASE_URL`, and `REDIS_URL` are optional connection overrides; Compose derives their defaults from the corresponding role and service settings. Runtime and migration role names default to `threatlens_runtime` and `threatlens_migration`.
- The one-shot `migrate` service runs `alembic upgrade head` with the migration role. The API starts only after it succeeds and uses limited runtime credentials, with `RUN_MIGRATIONS_ON_STARTUP=false`. Check the migration service's exit status if API startup is blocked.
- On first boot, either set `SEED_ADMIN_ON_STARTUP=true` for the API service or run `docker compose exec api python -m app.scripts.seed_admin` after migrations, then keep `SEED_ADMIN_ON_STARTUP=false` and `SEED_ADMIN_RESET_PASSWORD_ON_STARTUP=false` for steady state.
- All workers and `beat` depend on healthy `api`, plus healthy DB/Redis, so they start only after the migration service succeeds and the API is ready.
- `beat` runs as a dedicated scheduler service so periodic jobs do not multiply with worker replicas.
- `worker` consumes `default`, `ingest`, and `processing`; `worker-ai` consumes `ai`, `ai-reports-v2`, and `ai-reports-v3`; `worker-maintenance` consumes `maintenance` and `lifecycle-v1`; `worker-notifications` consumes only `notifications`. The versioned queues keep new report and lifecycle task contracts away from workers that predate them. Both maintenance queues are required by readiness and Operations queue-execution checks.
- `worker-exports` consumes only `exports-v1`; readiness and Operations check its consumer and execution canary. Generation cannot occupy the ordinary worker's slots. A busy export worker can delay its canary; Operations also shows its active/reserved work.
- Compose concurrency defaults to `4` ordinary, `1` AI, `1` export, `1` maintenance, and `4` notification slots. Override with `WORKER_CONCURRENCY`, `AI_WORKER_CONCURRENCY`, `EXPORT_WORKER_CONCURRENCY`, `MAINTENANCE_WORKER_CONCURRENCY`, and `NOTIFICATION_WORKER_CONCURRENCY`. Keep AI/export concurrency at `1` on a memory-constrained host until capacity is measured. A separate process pool reserves task slots, not dedicated host CPU, memory, or database capacity.
- The API is not published on a host port by default; use the web service at `http://localhost:3000/api/v1/*` or place the stack behind your own reverse proxy.
- The published OpenAPI schema is exposed through the web proxy at `http://localhost:3000/api/openapi.json`.
- The same compose injects secure defaults for `APP_ENV`, `AUTH_COOKIE_SECURE`, `AUTH_REQUIRE_CSRF`, and `REQUIRE_EXPLICIT_DATA_ENCRYPTION_KEY=true`. It intentionally lets Docker allocate project-scoped networks so multiple stacks do not collide. Set `TRUSTED_PROXY_CIDRS` only when you need the API to trust `X-Forwarded-For` from exact reverse-proxy hops you control.
- `docker-compose.build.yml` forwards exported `THREATLENS_BUILD_VERSION`, `BUILD_DATE`, and `VCS_REF` values into every locally built ThreatLens image as OCI label args. Export them before running the source-build override if you want local image metadata to capture the app version, checked-out revision, and build time; otherwise the version falls back to the checked-in compose default and the provenance labels fall back to `unknown`. The build override deliberately ignores a host or `.env` `APP_VERSION` value so stale runtime metadata cannot silently stamp a new image.
- `docker/build.sh` fills the version, build date, and revision automatically from `VERSION`, the current UTC time, and the checked-out Git commit; the same exported build variables override these defaults.
- `WEB_VITE_API_BASE_URL` from `.env` is passed to the web image as `VITE_API_BASE_URL` and defaults to `/api/v1`. For non-proxied deployments, set it to a full versioned API origin such as `https://api.example.com/v1`.

## Kubernetes environment export

`scripts/export_kubernetes_secret.py` resolves an existing environment file
against the matching Compose configuration and writes one service's environment
as a JSON `Secret` with `type: Opaque` and `stringData`. It preserves existing
credentials, includes optional settings and defaults, and does not contact a
cluster. Python 3 and Docker Compose v2 are required; a Docker daemon is not.

Use the generated full `.env` as an editable inventory for a new installation.
For an existing deployment, retain its credentials and encryption keys. Before
exporting, configure:

- `DATABASE_URL`, `MIGRATION_DATABASE_URL` and `REDIS_URL` for the cluster's actual
  services and credentials. URL-encode reserved characters in URL credentials.
  Empty overrides resolve to the bundled `db` and `redis` service names.
- `APP_ENV=production`, `AUTH_COOKIE_SECURE=true`, `PUBLIC_APP_URL`, `CORS_ORIGINS`
  and `ALLOWED_HOSTS` for the intended HTTPS entrypoint. Keep internal hosts when
  the web proxy uses them.
- `TRUSTED_PROXY_HOSTS` and `TRUSTED_PROXY_CIDRS` for the proxy addresses that
  actually connect to the API. A Kubernetes Service name commonly resolves to a
  Service IP while the peer is a Pod IP; the Compose default `web` is not
  automatically the correct trust boundary in a cluster.
- `AI_ENABLED=true` when AI is wanted, plus any global AI limits or the optional
  legacy `AI_API_KEY` and `AI_API_KEY_BASE_URL`. Named providers, keys, models,
  feature routes and model capabilities remain application settings stored in
  PostgreSQL. API and AI workers need consistent global AI settings. Internal
  provider endpoints also require the explicit `ALLOW_PRIVATE_NETWORK_AI`
  setting when appropriate for the deployment.

Export separate Secrets for separate processes:

```bash
umask 077
python3 scripts/export_kubernetes_secret.py \
  --env-file .env --service api --name threatlens-api --namespace threatlens \
  > threatlens-api-secret.json
python3 scripts/export_kubernetes_secret.py \
  --env-file .env --service worker-ai --name threatlens-ai --namespace threatlens \
  > threatlens-ai-secret.json
python3 scripts/export_kubernetes_secret.py \
  --env-file .env --service migrate --name threatlens-migrate --namespace threatlens \
  > threatlens-migrate-secret.json
```

The other service names are `worker`, `worker-exports`, `worker-maintenance`,
`worker-notifications`, `beat`, `db`, `redis` and `web`. `--compose-file` selects
an alternative Compose file; its default is this checkout's `docker-compose.yml`.
Omit `--namespace` only when the consuming tooling intentionally supplies the
namespace. With the supplied Compose file, runtime exports use runtime database
credentials, the migration export uses the migration URL, and the `db` export
contains administrative credentials. Do not share the database Secret with
application containers.

The output contains plaintext secrets. Store it privately and keep it out of
source control and build artifacts. After reviewing it, an operator can apply
it using `kubectl apply -f threatlens-api-secret.json` in the intended cluster.
Use ordinary apply for these manifests: Kubernetes documents limitations with
`stringData` and server-side apply. See [Kubernetes Secret configuration](https://kubernetes.io/docs/concepts/configuration/secret/#working-with-secrets).

Reference the API Secret from the API container in a Pod in the same namespace:

```yaml
envFrom:
  - secretRef:
      name: threatlens-api
```

Use the corresponding AI and migration Secret names for those containers.
`envFrom` supplies all Secret keys as environment variables. Restart or roll out
consuming Pods after changing their environment Secret; running process
environments do not update automatically. See [Kubernetes Secret environment variables](https://kubernetes.io/docs/tasks/inject-data-application/distribute-credentials-secure/#configure-all-key-value-pairs-in-a-secret-as-container-environment-variables).

Exporting resolves Compose interpolation and removes its literal-dollar escaping
once, preserving the original credential text for Kubernetes. Importing the raw
`.env` with `kubectl create secret generic ... --from-env-file=.env` would miss
derived connection URLs and service-specific overrides and can retain Compose
quoting or escaping. For example, `API_DATABASE_POOL_SIZE` becomes
`DATABASE_POOL_SIZE` only for the API;
the export worker has a different allocation. Deployment settings such as CPU
limits and worker concurrency arguments are not container environment variables
and are not included in the Secret.

This helper supplies configuration for independently managed Kubernetes
workloads. It does not supply a Helm chart, workload manifests or a tested
cluster deployment. Operators must provide database role provisioning, a
successful migration Job before API startup, administrator seeding, the separate
worker commands and queues, one active Beat scheduler, Services, ingress,
persistent storage, writable temporary paths, resource budgets and health probes.
The bundled web configuration targets `api:8000` and contains a Docker-specific
DNS resolver; use a matching API Service and review the Nginx configuration for
cluster DNS, or provide an adapted proxy configuration. Exported environment
values alone do not replace the Compose database initialization entrypoint or
its migration dependencies. See [database privileges](../pages/database-privileges.md)
and the worker queue details above.

## Lifecycle Queue Cutover

The release that introduces database-backed lifecycle policies has a strict
quiescence boundary. It is not safe to run an older Beat or a worker consuming
`maintenance` after the new lifecycle catalog has been bootstrapped: the older
binary can still publish or execute its environment-driven destructive history
tasks without consulting the database policies. The `lifecycle-v1` queue blocks
older workers from consuming new lifecycle runs, but it cannot stop an older
worker from executing a legacy message from `maintenance`.

For the default Compose deployment, take a verified database backup and then use
this order:

1. Pull or build the complete target release for every application service.
2. Stop old publishers first, then warm-stop the old maintenance consumer:

   ```bash
   docker compose stop beat api
   docker compose stop -t 300 worker-maintenance
   docker compose stop worker worker-ai worker-exports worker-notifications
   ```

   Stop any custom or replicated worker that consumes `maintenance` as well.
   Warm shutdown lets active work settle; an interrupted or queued legacy message
   is safe to redeliver only to the upgraded compatibility task, which performs
   fixed policy-independent housekeeping without the retired retention deletions.

3. Confirm that no old API, Beat, or worker process remains, then start the new API
   and its dependencies. Compose runs the one-shot migration service first, so
   migrations finish before any upgraded worker can execute lifecycle tasks:

   ```bash
   docker compose ps api beat worker worker-ai worker-exports worker-maintenance worker-notifications
   docker compose up -d --wait api
   ```

4. Start the upgraded workers and verify that `worker-maintenance` is healthy. Its
   active queue inventory must include both `maintenance` and `lifecycle-v1`:

   ```bash
   docker compose up -d --wait worker worker-ai worker-exports worker-maintenance worker-notifications
   docker compose exec worker-maintenance sh -lc 'celery -A app.tasks.celery_app.celery_app inspect active_queues -d "maintenance@$HOSTNAME"'
   ```

5. Start the upgraded scheduler last. Its first lifecycle dispatch performs the
   one-time catalog bootstrap through the upgraded worker. Verify System health
   and inspect **Settings > Data lifecycle** before changing policy defaults:

   ```bash
   docker compose up -d --wait beat
   docker compose ps
   ```

Do not purge the Redis `maintenance` queue during this procedure because it also
contains durable wake-ups for non-destructive workflows. The upgraded release
retains safe handlers for legacy task names so queued messages can drain without
performing the retired retention deletions. After catalog bootstrap, do not start
an older API, Beat, or maintenance consumer against that database. A rollback
across this boundary requires the documented database restore procedure while all
application processes remain stopped.

## Diagnostic Logging

The default is compact human-readable output. For a temporary high-detail troubleshooting session, set:

```dotenv
LOG_LEVEL=DEBUG
LOG_DETAIL=verbose
LOG_FORMAT=text
```

Use `LOG_FORMAT=json` when shipping logs to Loki, ELK, Splunk, or another structured collector. Request and task identifiers are emitted as first-class fields in JSON and as `key=value` context in text logs. Verbose mode records API request starts and Celery task starts/completions, including duration, state, queue, argument count, and keyword names without recording argument values.

For focused subsystem diagnostics, keep the global threshold at `INFO` and override only selected loggers:

```dotenv
LOG_LEVEL=INFO
LOG_DETAIL=verbose
LOG_LEVEL_OVERRIDES=app.services.oidc_client=DEBUG,app.tasks.integration_tasks=DEBUG
```

Verbose mode does not log request or response bodies, cookies, authorization or CSRF headers, passwords, API keys, SMTP credentials, OIDC tokens, or client secrets. Common credential patterns in exception messages are redacted, SQL parameter values remain hidden, and oversized events are truncated. `LOG_INCLUDE_CLIENT_IP` and `LOG_SQL` are separate opt-ins because they have privacy and volume implications.

Apply logging changes by recreating the backend processes:

```bash
docker compose up -d --force-recreate api worker worker-ai worker-exports worker-maintenance worker-notifications beat
docker compose logs -f api worker worker-ai worker-exports worker-maintenance worker-notifications beat
```

## Frontend Runtime Values (`web/src/api/client.ts`)

| Key | Value | Purpose |
|---|---|---|
| `DEFAULT_API_BASE_URL` | Dev: `http(s)://<host>:8000/v1`; Prod: `/api/v1` | API base URL fallback. |
| `API_BASE_URL` | `VITE_API_BASE_URL` or fallback | Effective API base URL. |
| `REQUEST_TIMEOUT_MS` | `VITE_API_TIMEOUT_MS` or `15000` | Fetch timeout in milliseconds. |
| `CSRF_COOKIE_NAME` | `VITE_CSRF_COOKIE_NAME` or `threatlens_csrf` | CSRF cookie key used by frontend fetch wrapper. |
| `CSRF_HEADER_NAME` | `VITE_CSRF_HEADER_NAME` or `x-csrf-token` | CSRF header sent on mutating requests. |

## Trust and Egress Notes

- Feed and article fetches, AI provider calls, notification webhooks, and OIDC provider calls are separate outbound trust boundaries with separate deny-by-default private-network controls (`ALLOW_PRIVATE_NETWORK_FETCH`, `ALLOW_PRIVATE_NETWORK_AI`, `ALLOW_PRIVATE_NETWORK_WEBHOOKS`, `ALLOW_PRIVATE_NETWORK_OIDC`).
- OIDC requires HTTPS by default. `ALLOW_INSECURE_HTTP_OIDC=true` is a separate development-only transport opt-in and does not grant access to private hosts. For backward compatibility, `ALLOW_PRIVATE_NETWORK_OIDC=true` continues to permit HTTP only when the target is private; setting both flags makes the two risks explicit. When the ThreatLens callback itself uses HTTP, `AUTH_COOKIE_SECURE=false` is also required and production mode remains intentionally unsuitable for that deployment.
- Notification webhook targets are validated on create, update, test, retry, and delivery. Public webhook targets must use `https`; private-network or internal-only webhook targets require `ALLOW_PRIVATE_NETWORK_WEBHOOKS=true`.
- `TRUSTED_PROXY_CIDRS` only controls whether ThreatLens trusts proxy-supplied client IP headers. It does not widen outbound safety checks, and every trusted proxy hop that can append `X-Forwarded-For` should be included.
- `APP_DATA_ENCRYPTION_KEY` protects feed URLs, stored webhook templates, reusable webhook authentication/signing credentials, saved delivery snapshots, and the OIDC client secret at rest; keep it distinct from `JWT_SECRET` and back it up with any `APP_DATA_ENCRYPTION_PREVIOUS_KEYS`. Credential profiles participate in startup and operations encrypted-data inventory, including disabled profiles. Retain the old application key until existing profile secrets have been replaced under the new key; reading or delivering with a profile does not automatically rewrite its ciphertext.
- Admin-only encrypted data inventory is available at `/health/encrypted-data` and includes both a current scan and the most recent startup scan summary for unreadable encrypted rows.

## Theme Storage

`web/src/components/ThemeContext.tsx`:

- Storage key: `threatlens.theme`
- Light mode value: `light`
- Dark mode value: `dark`
- Legacy stored values beginning with `dark-` or `theme-dark` are normalized to `dark` on load.
- The static `/theme-init.js` bootstrap applies `theme-light` or `theme-dark` before the React bundle loads so persisted dark mode does not flash through the light palette.

## Web Proxy Behavior (`web/nginx/default.conf.template`)

- `/api/v1/*` is reverse proxied to `http://api:8000/v1/*`.
- `/api/openapi.json` proxies the live OpenAPI schema from the backend service root.
- Other `/api/*` paths return `404` in the bundled web image.
- All other paths fall back to `/index.html` for SPA routing.
- `/`, `/index.html`, and SPA fallback responses use `Cache-Control: no-store` so browser sessions pick up newly deployed bundles after container updates.
- `/theme-init.js` uses `Cache-Control: no-cache, max-age=0, must-revalidate` because it is a stable URL outside the hashed asset pipeline.
- `/assets/*` uses `Cache-Control: public, max-age=31536000, immutable`; Vite emits hashed filenames, so changed assets receive new URLs.
- The web app CSP and `X-Frame-Options: DENY` header are applied only to SPA/static responses, not proxied API responses.
- `THREATLENS_CSP_CONNECT_SRC` defaults to `'self'` in the web container image.
- `THREATLENS_CSP_FRAME_SRC` defaults to `'self'` so dashboard original-article previews can embed the backend-fetched preview endpoint.
- For non-proxied deployments, override `THREATLENS_CSP_CONNECT_SRC` to include the external API origin used by `VITE_API_BASE_URL`.
- The article preview endpoint fetches source HTML server-side, strips active content, and serves it with a dedicated sandboxing CSP. Publisher-side `X-Frame-Options` or `frame-ancestors` policies do not apply to that ThreatLens-hosted snapshot.

## Celery Scheduling (`backend/app/tasks/celery_app.py`)

Beat schedules:

- `dispatch-due-feeds`: every `60.0` seconds
- `dispatch-unclassified-items`: every `300.0` seconds
- `dispatch-items-missing-iocs`: every `300.0` seconds
- `dispatch-feed-metadata-backfill`: every `600.0` seconds
- `dispatch-daily-digest-notifications`: every `300.0` seconds as an idempotent AI Daily Brief notification reconciler
- `dispatch-pending-integration-events`: every `10.0` seconds
- `dispatch-pending-integration-deliveries`: every `10.0` seconds
- `maintain-integration-delivery-history`: every `3600.0` seconds
- `dispatch-daily-ai-brief-generation`: every UTC minute boundary; the task checks the configured UTC hour and minute
- `dispatch-due-report-schedules`: every UTC minute; due times and report windows are evaluated in each schedule's IANA time zone
- `record-beat-heartbeat`: every `BEAT_HEARTBEAT_INTERVAL_SECONDS`

The Beat container runs the scheduler under a watchdog. After the startup grace period, a missing, malformed, future-dated, or stale direct scheduler heartbeat causes the watchdog to stop Beat and exit non-zero so the Compose restart policy can recover it. `/health/beat` also checks the queued Beat-to-worker heartbeat separately, allowing operators to distinguish a stalled scheduler from a delayed maintenance worker.
