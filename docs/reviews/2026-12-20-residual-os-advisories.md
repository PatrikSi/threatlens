# Independent residual OS advisory review — 2026-12-20

This bounded read-only review found no new release-blocking application defect. It does not establish that the remaining OS advisories are unexploitable or that the release is production ready. No risk acceptance, waiver or vulnerability-policy change was made.

## Exact subjects and inputs

Application image source: `c55c28d1f5f890d8d90086907b932dcf890789e7`. Source checkout for the small probe follow-up: `2aeb8e7e43c1cd8b1e69936573c799514c7535b4`.

- Backend `threatlens-backend:maintenance-c55c28d1`, local Docker ImageID `sha256:8cf192891be0011670ea7bf5b2020043eaaddce356496862d84e29acfe358ff8`, linux/amd64, Debian 13.8: 202 OS package/advisory matches, including 51 HIGH, 72 MEDIUM, 68 LOW, 11 UNKNOWN; zero CRITICAL, zero fixable HIGH/CRITICAL blockers, zero Python-package findings in this scan.
- Web `threatlens-web:maintenance-c55c28d1`, local Docker ImageID `sha256:e63a0684dc0744905cb673ba4cc3184bb4cd1939aa36299d98691b522ed29d50`, linux/amd64, Alpine 3.24.4: zero findings in this scan.
- These are local image configuration IDs, not registry platform-manifest digests. The six input scan/SPDX/inventory hashes and fifteen reviewed source hashes are in `review-manifest.json`. No hosted or ARM64 result is asserted.

## Residual HIGH families

The 51 HIGH package/advisory matches represent 15 unique CVEs across seven Debian source families. The official Debian trackers were fetched directly on 2026-12-20 and preserved with source hashes in `official-tracker-snapshot.json` plus individual HTML files. All installed trixie versions remain marked vulnerable. Scanner HIGH and Debian's minor/no-dsa/postponed dispositions are different assessments; neither establishes actual application exploitability.

| Source family | Scanner HIGH matches / unique CVEs | Official stable status and exact-image/source observations |
|---|---:|---|
| util-linux2.41.5-0+deb13u1 |36/4|CVE-2026-76642, 78408, 78409, 78410: trixie vulnerable/no-dsa(minor); unstable fixes 2.42.3-1 or2.42.4-1. mount/umount are present with SUID 4755; nsenter present 755. Checked-in Compose drops all capabilities, enables no-new-privileges and uses a read-only root. No app invocation of these utilities found. Those controls reduce privileged-tool exposure only when enforced; the packages remain affected. [Debian tracker](https://security-tracker.debian.org/tracker/CVE-2026-76642).|
| dpkg1.22.22 |1/1|CVE-2026-91094: trixie vulnerable/no-dsa(minor); unstable fixed 1.23.12. Described source-package unpacking component dpkg-source is absent; dpkg/dpkg-deb remain installed. No application package-unpacking subprocess found. Retain the package finding. [Debian tracker](https://security-tracker.debian.org/tracker/CVE-2026-91094).|
| acl/libacl1 2.3.2-2+b1 |1/1|CVE-2026-54369: trixie vulnerable/no-dsa; Debian plans a point-release fix because the correction adds ABI. Unstable fixed 2.4.0-1. setfacl/getfacl absent, native library present; no direct application ACL call found. Transitive native callers were not exhaustively audited. [Debian tracker](https://security-tracker.debian.org/tracker/CVE-2026-54369).|
| ncurses6.5+20250216-2 |4/1|CVE-2025-69720: trixie vulnerable/no-dsa(minor); unstable fixed 6.6+20251231-1. Affected infocmp CLI is present; no application invocation found. This is not an absent-component finding. [Debian tracker](https://security-tracker.debian.org/tracker/CVE-2025-69720).|
| sqlite3/libsqlite3-0 3.46.1-7+deb13u2 |6/6|CVE-2026-119373, 119374, 119379, 119586, 154739, 154740: trixie vulnerable/no-dsa(minor). First three fixed in unstable 3.54.1-1; 119586 fixed 3.55.0-1; 154739/154740 still unfixed in unstable. sqlite3 CLI is absent, but Python SQLite 3.46.1 is present with FTS5 and SESSION enabled. No direct application SQLite calls found; Compose uses PostgreSQL, but the SQLAlchemy URL is configurable. Do not claim these library paths unreachable. [Debian tracker](https://security-tracker.debian.org/tracker/CVE-2026-119373), [remaining-unfixed example](https://security-tracker.debian.org/tracker/CVE-2026-154739).|
| systemd/libsystemd0+libudev1 257.13-1~deb13u1 |2/1|CVE-2026-16742: trixie vulnerable/no-dsa(minor); unstable fixed 261.2-1. Advisory describes systemd-homed; executable and package are absent, while the two libraries remain. App images run the API/Celery/Beat, not systemd-homed. Retain the source-package matches without a blanket exception. [Debian tracker](https://security-tracker.debian.org/tracker/CVE-2026-16742).|
| perl/perl-base 5.40.1-6+deb13u1 |1/1|CVE-2026-9538: trixie vulnerable/postponed while upstream regressions are sorted; unstable fixed 5.42.3-1. Described Archive:: Tar module cannot be imported in this exact image; Perl itself remains present. No application invocation found. Retain the package match. [Debian tracker](https://security-tracker.debian.org/tracker/CVE-2026-9538).|

The util-linux 78409 tracker has an upstream-version note that needs exact backport/source analysis before treating any version discrepancy as a false positive; the vendor's current affected status is preserved.

## Actual checks and limits

The disposable exact-image inspection used no network, a read-only filesystem, 128 MiB memory, 0.5 CPU, 64 PID limit, dropped capabilities and no-new-privileges. Image-default user was UID100/GID101; probe process reported CapEff=0 and NoNewPrivs=1. It only inspected tool/module presence and ran harmless in-memory SQLite compile-option metadata. This demonstrates that probe configuration and source isolation contract, not production runtime enforcement. No malformed database/archive, exploit, application traffic or external service was used.

For 2aeb8e7e, actual image UserCreateRequest schema checks confirmed all three analyst/viewer/admin synthetic example.test identities fail and example.com equivalents pass. The users-create route stores the synthetic identity and audit record without sending email. Random identifiers/passwords, numeric-loopback-only transport and cleanup remain intact. `python3 -m unittest discover -s tests/operations -p test_security_proxy.py -v`: 5 passed.

The c55c28d1 asset-probe CI wiring calls the real bounded loopback HTTP probe after authenticated-proxy verification, keeps failures gating and retains per-platform artifacts. Required output directory is created by the prior probe. Source review found no material wiring issue. Smoke jobs currently use the ubuntu-latest preinstalled Node runtime; explicitly selecting the same Node 22 as frontend gates would improve reproducibility. No hosted execution was performed in this review.

## Follow-up and release-ledger recommendation

The exception policy is empty: no existing disposition owner, expiry or risk acceptance is recorded. Do not invent such acceptance. Record the repository maintainer as the operational monitoring owner only after the parent adopts that assignment; the vendor fix owner is Debian's relevant source-package/security maintenance process.

Recommended next recheck: 2026-12-21 before promotion, and whenever a stable package/base-image input changes. Existing recurring assurance is scheduled Monday 05:41 UTC for published image subjects; that future run does not attest this unpublished local ImageID. Preserve all 202 residual matches. Rebuild and re-scan against supported Debian stable updates when published; do not mix unstable ABI packages merely to clear the scanner. No evidence here justifies a package-wide not-affected/false-positive exception.

The honest ledger statement is: current fixable HIGH/CRITICAL policy passes on the qualified native local subjects; 51 unfixed HIGH matches remain, with the above runtime constraints and explicit reachability uncertainty. Capacity corrections and the parent's remaining final gates still determine release readiness.

## Monitoring assignment

Operational monitoring owner: ThreatLens repository maintainers. Adopted as an
engineering follow-up assignment on December 20, 2026; this is not risk
acceptance or an exception disposition. Next recheck: **December 21, 2026 and
before promotion**, then the existing weekly published-subject scan. Debian's
relevant source-package maintainers own upstream stable fixes. Keep the
exception policy empty unless a separately reviewed exact disposition is
supported; all 202 raw matches remain visible. Rebuild and re-scan when supported
stable fixes appear. The unpublished local subjects above need their own final
source/image qualification; the scheduled scan of published main cannot replace it.

Private independent report SHA256 before tag-spacing/monitoring annotations:
`a03ce0c0cccd5ab9c0828a6e7f8f7a62e45067b9d5cb0d082cbea477dcbfd5d1`.
Its 15-file source review manifest aggregate is
`5b443f0df36b4296543cfeab05f2e261783dcc70c0bcd1d8f37fe49a077dcdc7`.
