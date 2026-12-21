# ADR 0010: Maintain PostgreSQL and Redis packaging with the application release

Status: Redis packaging is superseded by [ADR 0011](0011-use-upstream-redis.md)
on 2026-12-21. The original implementation and qualification below are historical.
PostgreSQL packaging remains applicable; external publication and source-delivery
obligations remain separate engineering prerequisites.

Date: 2026-12-20. Requirements: maintenance plan A4, B3 and D4.

## Context and constraints

The application previously published backend and web images while Compose pulled
stock PostgreSQL and Redis images. Fresh official PostgreSQL 16.16/Trixie and
Redis 7.4.12/Alpine 3.22 images still contained fixable HIGH findings: PostgreSQL's
gosu helper was built with an older Go runtime; Redis's stable OS packages had
updates. Updating only application images could not resolve these findings.
The Redis shell-first Compose command also bypassed the stock entrypoint's
privilege drop and left its server and persistence files owned by root.

Existing database volumes, collation behavior, broker persistence, server versions
and application state owners must remain compatible. This decision adds no
service, tenant boundary, application data store or public API. The exact upstream
subjects, archive hashes, source coordinates and license alternatives are recorded
in [sources.lock.json](../../docker/infrastructure/sources.lock.json).

## Options

1. Keep stock images and accept or defer fixable findings. This retains the least
   packaging work but leaves the security gate unresolved and Redis running as
   root under the current integration.
2. Maintain narrow layers on the exact official images. Rebuild unchanged gosu
   1.20 source using Go 1.27.5 and upgrade Redis's stable Alpine packages. Preserve
   server binaries, distributions and stock startup/storage contracts. This adds
   two image families and the associated release and license maintenance burden.
3. Switch database distribution, server major, or broker implementation. This
   introduces collation, persisted-state, protocol and migration questions beyond
   the observed packaging defects and has substantially greater rollback risk.

## Decision and rationale

Use option 2. PostgreSQL owns relational state and Redis owns broker persistence
as before. Their thin Dockerfiles share the application version and source
revision with backend and web. The release pipeline must build, qualify, scan,
retain SPDX inventories, attest and promote all four families for both supported
architectures. No release may silently use an unqualified infrastructure image.

The Redis command wrapper creates a private mode-0600 configuration on tmpfs,
encodes password bytes safely, and re-enters the unchanged stock entrypoint with
`redis-server` as its first argument. The entrypoint adopts existing persistence
ownership and drops to the upstream Redis account. Passwords are absent from the
maintained server's command line. Credential environment variables remain within
the existing Docker/operator trust boundary; this is not a secret-vault migration.

## Invariants and failure semantics

Server binary hashes must equal the pinned upstream binary hashes. Stock
entrypoint, default command, volume, working directory and stop-signal contracts
remain unchanged. PostgreSQL initialization must occur once per fresh volume;
image transitions must retain records and permit a real dump/restore. Redis must
deny unauthenticated access, preserve AOF records and queued work across restart
and rollback, and run without root identity or effective capabilities after
initialization. Missing/empty Redis credentials fail startup.

Image scans retain unfixed and all-severity findings. Fixable HIGH/CRITICAL
findings block release; absence of a stable vendor fix is not a blanket exception
or a claim that the affected library is unreachable. Promotion of four registry
aliases cannot be atomic: immutable subjects are verified first, previous aliases
are recorded, and failed promotion attempts restore verifiable previous subjects
where available. A missing prior alias is reported as an incomplete bootstrap
rollback; removing a shared manifest to delete one alias is prohibited.

## Adoption and reversal

Preserve all four previous immutable subjects and deployment configuration.
Stop writers, back up PostgreSQL and broker state, and follow the documented
[PostgreSQL minor-upgrade assessment](../reference/postgresql-minor-upgrades.md)
before applying application migration `0128_item_navigation`. The packaging layer
does not repair historical corruption or remove vendor-specific REINDEX/extension
assessment obligations. Same-patch stock → maintained → stock transitions are
tested on owned data; a database downgrade or arbitrary retained deployment is
not thereby qualified. Never delete retained volumes to make an upgrade pass.

## Validation

The local AMD64 r2 images passed eight actual isolated transition/restore cases
with identical server binaries and verified empty owned-resource cleanup.
The test reproduces root-owned Redis AOF files before adopting them under the
maintained service account. Negative tests cover subject validation, identity,
credential-safe diagnostics and failed/unverifiable cleanup. Exact source and
legal artifact verifiers additionally inspect the actual image filesystem.
Final release subjects require fresh qualification; see the
[implementation ledger](../reviews/2026-12-20-maintenance-implementation.md).

Both architecture lanes must execute the real images. Hosted ARM64 under QEMU
must be described as emulated execution; local AMD64 tests cannot establish ARM64
or hosted registry/attestation success. Capacity measurements from the earlier
2.2.0/PostgreSQL 16.14 fixture remain historical and do not size this packaging.

## Consequences and open questions

Release owners now maintain four families, pinned build inputs, stable OS updates,
exact source/license bundles and recurring advisory scans. Both Redis RSALv2 and
SSPLv1 texts are retained; this work selects neither a commercial agreement nor
legal clearance. Redis and OS/dependency redistribution/source obligations remain
explicitly pending for the actual delivery model before external publication.
Private local engineering has not published these images. Revisit this decision
if the official images clear the same gates without maintained layers, upstream
changes its server/entrypoint contracts, or the delivery model requires a separate
license decision. The release owner owns those follow-ups.
