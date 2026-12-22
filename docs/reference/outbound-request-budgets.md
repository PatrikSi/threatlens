# Outbound request budgets

AI, feed, and article HTTP requests use one monotonic budget across DNS, TCP
connection attempts, TLS, sending, response headers, redirects, and the response
body. Feed requests default to 60 seconds (`FEED_TOTAL_TIMEOUT_SECONDS`), article
requests to 90 seconds (`ARTICLE_TOTAL_TIMEOUT_SECONDS`). Both settings accept a
positive number up to 300 seconds. Article fallback URLs share the same budget.
The configured AI provider `request_timeout_seconds` is also its total budget.
Existing connect/read settings remain shorter limits for individual operations.

Each OIDC discovery, token, JWKS, and UserInfo exchange has a 30-second total
deadline (`OIDC_TOTAL_TIMEOUT_SECONDS`, positive and at most 300). A webhook's
configured timeout covers its complete redirect chain and response preview.
If a webhook's final success status is already observed, a preview timeout does
not turn delivery into a retry; a timeout before final headers preserves the
existing ambiguous-attempt protection.

The synchronous pinned transport recomputes the remaining timeout before every
socket read, including partial response headers. Socket writes use `sendall` so
partial sends cannot restart the timeout. The original hostname remains the TLS
server name; the socket connects only to a vetted IP. Each redirect is validated
again. By default, only global unicast IPs are allowed, including when obtained
from DNS; shared address space such as `100.64.0.0/10` requires the corresponding
explicit private-network opt-in.

Domain-slot acquisition checks the same budget while waiting and releases any
acquired slot when it expires. Redis coordination operations and cleanup retain
their separately configured socket timeouts; a blocking Redis operation can add
that bounded interval to elapsed wall time. Local scheduling and cleanup are not
real-time operations, so the HTTP deadline is not a promise of millisecond-exact
worker completion.

The operating-system DNS resolver cannot be canceled safely. Only DNS resolution
may finish after its caller times out; a maximum of eight daemon resolver threads
per process can remain in flight, with no unbounded submission queue. Saturated
resolution capacity fails within the caller's remaining budget. No HTTP request
runs in a detached thread. Provider policy and task locks remain held until the
synchronous provider call has stopped, then normal error settlement releases them.

AI responses have a decoded and encoded byte cap of 2,000,000 bytes by default
(`AI_RESPONSE_MAX_BYTES`, allowed range 1,024–16,000,000). Feed and article requests
use their existing byte caps for both encoded and decoded bodies. This applies
before JSON parsing and includes HTTP error responses. The client advertises
identity, gzip and zlib-wrapped deflate; unsupported or stacked encodings,
truncated compressed streams and trailing compressed data are rejected. Decoding
uses bounded output allocations, so a small gzip body cannot expand into an
unbounded temporary HTTPX buffer. Socket reads still have the transport's bounded
chunk allocation in addition to the configured body budget.

OIDC responses use the same bounded decoder with `OIDC_MAX_RESPONSE_BYTES`.
Webhook diagnostics retain at most a 4,000-byte decoded prefix, stopping the
stream once that prefix is complete. Preview decoding errors do not replace an
already observed final HTTP status or make an ambiguous delivery safe to retry.

A provider timeout after entering the HTTP path is ambiguous and non-retryable.
Its durable attempt receipt prevents replay after worker redelivery. An oversized
provider response is a received, non-retryable failure with its HTTP status and no
retained oversized diagnostics. Normal bounded provider error responses retain
the existing status-based retry policy. Raising a byte or time limit does not make
an ambiguous provider attempt safe to repeat.

## Restrict connector destinations

Set `OUTBOUND_CONNECTOR_ORIGINS_JSON` to restrict the origins each connector
can reach. A blank variable leaves the existing destination controls in effect.
An object enables an allowlist. An empty object `{}` blocks all four families.
An omitted family or empty array blocks that family. Use the same setting on
the API and every worker. For example, in the Compose environment file use

```dotenv
OUTBOUND_CONNECTOR_ORIGINS_JSON='{"ai":["https://model.example"],"research_mcp":["https://tools.example:8443"],"webhook":["https://notify.example"],"smtp":["starttls://mail.example:587","smtps://mail.example:465"]}'
```

- List exact origins without a trailing slash, path, query, fragment, wildcard,
  username or password. Use ASCII DNS names without a trailing dot, IPv4
  addresses or bracketed IPv6 addresses. HTTP and HTTPS default to ports 80
  and 443. A grant covers every path at the origin. An approved hostname can
  be resolved again, so control DNS and restrict egress at the network layer
  too. Assign dedicated origins to sensitive endpoints.
- Each family has a separate grant. The AI and webhook families allow HTTP only
  with their existing explicit private network settings and a private target.
  External MCP still requires public HTTPS, administrator approval, data access
  checks and a run-specific grant. SMTP requires an explicit port and matching
  transport. Use `starttls` for STARTTLS, `smtps` for implicit TLS. A plaintext
  SMTP connection cannot be approved. A trusted private mail host is supported.
- Invalid configuration prevents startup. Use at most 65,536 characters, 128
  entries per family and 512 characters per origin. Unknown or duplicate keys
  are rejected. Keep secrets in the existing credential settings.
- The policy covers AI requests including probes and retries, outbound research
  MCP discovery and calls, webhook tests and deliveries including redirects,
  and SMTP tests and notifications. It leaves feed and article ingestion, OIDC,
  inbound MCP and separately deployed receivers under their own controls.
  [AI prompt redaction](../pages/ai-redaction.md) is configured independently.

Even without the allowlist, these connectors reject link-local, multicast,
unspecified and reserved socket targets. Existing private-network settings can
still allow loopback. HTTP connector clients ignore peer-set cookies and do
not use environment proxy routing. Explicitly configured credentials retain
their existing origin checks. Webhook redirects stay on the original origin
even if another origin is approved.

Before enabling a policy, inventory every configured endpoint and SMTP mode.
Drain in-flight operations, apply the setting and recreate all processes
together. Old processes retain their startup settings. Verify each approved
connector with the existing administrator tests and synthetic data before
resuming scheduled work. Policy changes require no database migration.

For a blocked AI request check `destination_denied` and `not_sent` in usage.
Blocked external MCP tools disappear from capabilities, and discovery reports
`research_destination_denied`. Webhook and SMTP checks identify the destination
policy in their validation error. Check the family, scheme, host, port and
private network settings. If necessary restore the last approved configuration
and recreate the processes. Keep existing uncertain delivery receipts for
reconciliation before attempting any repeat delivery.

# Classification recovery after source persistence

Each item retains a required and completed classification revision. Feed title or
summary changes and stored article-text changes advance the requirement in the
same transaction as the source write. SQL performs the increment, so a writer
that loaded an older item cannot overwrite a newer revision. The classifier
acknowledges the revision while holding the existing Item processing lock, in the
same commit as classification and durable alert-evaluation intent. Skipped work
and failed broker publication never acknowledge a revision.

The periodic unclassified-item dispatcher repairs both missing classification
rows and pending revisions. Each candidate branch and publication pass use
`DISPATCH_UNCLASSIFIED_ITEMS_BATCH_SIZE`; duplicate candidates are removed.
Successful duplicate classifier deliveries remain idempotent by source hash and
rules version. Repeated broker failures leave the durable requirement available
for the next repair pass.

Migration `0086_classification_versions` compares existing classification hashes
with the current title, summary and article text in PostgreSQL, without returning
article bodies to Python. Already-current results are acknowledged; stale or
missing results remain pending. Classifications retained after an explicit
lifecycle content purge are preserved. The one-time reconciliation scans retained
source content and should be included in the maintenance window for a large
catalog. Stop ingestion and classification workers for the migration and replace
them together: older worker code cannot advance the new source revision fields.
