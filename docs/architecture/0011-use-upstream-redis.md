# ADR 0011: Consume the official Redis image directly

Status: approved for implementation by the release owner on 2026-12-21;
runtime and release qualification are tracked separately.

This supersedes the Redis packaging portion of [ADR 0010](0010-maintained-infrastructure-images.md).
PostgreSQL remains on its existing 16.16 Trixie base with the same gosu rebuild.

## Context

ThreatLens needs Redis as a separate broker and persistence dependency. Publishing
our own Redis image was a maintenance choice to update Alpine packages and carry
a safer startup wrapper. It was not required by the application architecture.
Redis 7.4.12's RSALv2/SSPLv1 alternatives also made that new public binary
redistribution a distinct release prerequisite.

The official Redis 7.4.12 Bookworm index
`sha256:19f8c410eb398a34e767a57c9fd37cb9fb6e8c7b34439db8e8b856d861c10669`
has current AMD64 and ARM64 subjects with no fixable scanner findings. The current
Alpine subjects retain 13 fixable HIGH matches. Complete raw findings remain
visible; the Bookworm image is not represented as vulnerability-free.

## Decision

Use the official digest-pinned Redis image directly. Keep ThreatLens's startup
configuration in Compose, generated from the canonical shell wrapper. Paste-only
Compose deployments must not require a repository bind mount or a helper that
exists only in the retired derivative image.

Publish backend, web and PostgreSQL images. The release and recovery cohort must
still bind all four runtime dependencies, including Redis's upstream index and
both platform subjects. Scan Redis's actual vendor subjects and retain their
complete JSON/SPDX evidence. Do not copy Redis into our registry, change its
vendor identity, or issue ThreatLens build attestations for it.

The wrapper requires a nonempty credential, writes an escaped mode-0600 tmpfs
configuration, then enters the stock Redis entrypoint with `redis-server` as its
first argument. Preserve its privilege drop, read-only filesystem, bounded tmpfs,
resource limits, AOF state and authenticated health checks. Keep credentials out
of server arguments and diagnostic evidence.

## Qualification and reversal

Bookworm changes libc and Redis's group from Alpine GID 1000 to GID 999. Equal
server version does not prove equal binary hashes or persistence compatibility.
Keep immutable per-variant identities and test actual Alpine-to-Bookworm AOF and
queued-work retention, restart, permission adoption and rollback on each native
architecture. PostgreSQL still requires its original exact-binary and real
backup/restore checks. Do not disable Redis's ARM startup protection.

Keep the previous Compose configuration and all four immutable image references.
Quiesce writers and preserve broker state before migration. Never delete retained
volumes to clear a permissions or startup failure. Isolated same-patch fixtures
qualify their recorded subjects; they do not prove every production deployment.

## Distribution scope

ThreatLens no longer publishes a Redis binary image. This removes that Redis
redistribution decision from our GHCR release gate; it does not remove Redis's
own use/service terms. PostgreSQL, gosu, Go and OS package notice/source-delivery
requirements still need evidence for the actual published artifacts. Narrow the
source lock and review record to that scope without inventing approvals or legal
clearance. Preserve historical four-family results with their original subjects.

## Evidence

The December 21 upstream assessment retains the exact vendor manifests, recipe
and entrypoint hashes, and both architectures' complete scan/SPDX artifacts.
Actual implementation, independent final reviews and hosted qualification are
recorded in the [publication check](../reviews/2026-12-21-publication-check.md).
