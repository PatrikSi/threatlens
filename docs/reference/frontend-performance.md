# Frontend loading and transfer qualification

The production bundle smoke test enforces compressed JavaScript/CSS budgets in
`web/scripts/bundle-budgets.json`. Baseline values come from the frozen
`7c89d076` source and its exact `npm ci` graph, built with Node 22.24.0 on
December 20, 2026. Limits provide approximately ten percent JavaScript headroom.
They cover the entry and **all** lazy JavaScript chunks, so splitting cannot
hide aggregate growth. The five original font binaries also have byte/hash
budgets. Compression uses gzip level 5, matching the web proxy.
Budget changes require reviewing actual asset sizes and application behavior.

```bash
cd web
npm run build
npm run test:dist
npm run test:bundle-budgets
```

Vite emits precompressed sidecars for eligible public assets, avoiding repeated
compression CPU at request time. The gate checks their exact decoded content.
The build is required before smoke testing; historical `dist/` output does not
qualify newer source. The smoke imports the actual native bundle and renders
the login form in addition to checking bytes. The separate Node tests include
aggregate lazy-chunk growth and entry-path containment failures.

## Browser loading measurements

`npm run test:performance` runs existing Playwright tooling against a freshly
built production bundle and a loopback-only read-only HTTP fixture. It measures
cold and warm document navigation for login, dashboard, the maximum 12-panel
dashboard, reporting library/detail, research library/detail and statistics.
Every mutation and unknown API fails. Content is synthetic; it cannot start a
provider, connector or worker operation.

The fixture serves assets with real HTTP caching instead of intercepting browser
requests: Playwright request routing disables browser HTTP cache and would
invalidate a warm-cache claim. Public asset gzip is an explicit test setting.
Service workers are blocked. API data is never cached. The fixture binds only
`127.0.0.1`, requires its own health marker and refuses reuse of an existing
server.

```bash
# Baseline and candidate use the same browser, runtime and resource ceilings.
THREATLENS_PERFORMANCE_DIST=/path/to/baseline/dist \
THREATLENS_PERFORMANCE_COMPRESSION=false \
THREATLENS_PERFORMANCE_SAMPLES=5 \
THREATLENS_PERFORMANCE_OUTPUT=/path/to/baseline.json \
npm run test:performance -- browser/loading.performance.ts

THREATLENS_PERFORMANCE_COMPRESSION=true \
THREATLENS_PERFORMANCE_SAMPLES=5 \
THREATLENS_PERFORMANCE_OUTPUT=/path/to/candidate.json \
npm run test:performance -- browser/loading.performance.ts

node scripts/compare_loading_measurements.mjs \
  /path/to/baseline.json /path/to/candidate.json /path/to/comparison.json
```

Use the same measurement harness and synthetic fixtures for both revisions.
Archive their hashes, built asset hashes and complete commands. In an isolated
container, record immutable image identity and cap CPU, memory, processes and
shared memory; the test also records cgroup CPU/memory/PID ceilings. Tests must
not target an existing application. The configurable fixture port defaults to
4174. `PLAYWRIGHT_CHROMIUM_EXECUTABLE` supports an explicitly qualified browser
binary; record that version rather than implying it matches the package default.

Artifacts contain readiness timings, resource waterfalls and transferred/encoded
bytes, observed LCP/CLS, long tasks and native event-duration observations for
the authenticated theme-toggle smoke interaction. These observations do not
qualify overall INP across real analyst workflows. The readiness timer includes automation
overhead. Warm reloads use a fresh document in the same browser context, retaining
HTTP asset cache; they are distinct from in-app React Query cache measurements.
The comparison rejects changed browser/runtime/resource ceilings, incomplete or
duplicate samples and different scenario sets. It flags median/p95 readiness and native LCP changes exceeding
20 percent plus 150 ms for review, long-task tails exceeding 20 percent plus
100 ms, and observed CLS above 0.1. Missing toolchain/resource/native observations
cannot silently qualify as equal zeros; explicitly unavailable LCP stays null
and requires review. Both cache states need complete unique sample indices. Small sample sizes do not establish an SLA,
field Web Vitals or backend capacity, and the artifact explicitly records
`production_qualified: false`.

Use the existing [capacity tooling](capacity-baseline.md) for database, queue,
worker, corpus-size and concurrent-reader qualification. This browser fixture
does not substitute for those workloads or a real-server browser test.

## Independent measurement review

The original p95-only comparison reported zero flags. Reprocessing the same
unchanged 80+80 navigation samples with median/native summaries exposes seven
scenario/cache review flags. Four readiness medians increase 418–484 ms, while
native median LCP changes only 0–8 ms and those windows contain no recorded long
tasks. The pinned automation uses progressively slower expectation polling;
that supports polling overhead as an inference. The exact target-visible time
was not instrumented, so no general readiness improvement is claimed.

The 12-panel cold worst-sample long-task total increases 519→777 ms and maximum
136→271 ms, while its median total falls 412→344 ms and the warm tail improves.
Existing samples include navigation followed by two theme-toggle smoke clicks
without task start times. They cannot attribute this outlier to initial rendering
or establish a stable regression from five samples. Empty task arrays mean no
recorded events; the original harness did not record supported entry types.
The fixed comparison browser produced actual task events in both revisions.

Research-detail observed CLS was about 0.3365 in both revisions. A bounded
native source trace established two product shifts: delayed back navigation and
saved findings inserted above the visible question form. The fix renders the
static back link immediately and reveals the initial form after the saved run
settles, retaining its exact DOM/draft through later refetches. Independent
four-navigation verification records CLS 0.0400–0.04016, below the 0.1 synthetic
budget. The remaining shift is the footer moving as content loads. This is a
fixed-viewport lab regression, not field/device-class qualification.

CI's Chromium job builds actual production assets and runs this bounded check:

```bash
THREATLENS_PERFORMANCE_COMPRESSION=true \
  npm run test:performance -- browser/research-layout.performance.ts
```

Native layout-shift support is required; unavailable observations cannot become
zero-valued passes. For baseline/candidate byte comparisons, select only
`browser/loading.performance.ts` so an older baseline can be measured without
being required to pass the newer layout regression. The original captured
baseline and reviewed post-processing output remain separately hash-bound;
post-version candidate assets require their own comparison.

## Final 2.3.0 image evidence

The final native web image from `7c85d552` has index SHA256
`417754538f73ffb852f2a5d4880757178f4d266a80d5669670a1f3961633fe89`.
It differs from the host build's `270fe4b5…` index. Keep these subjects separate:
the Docker build sets version build arguments explicitly. The exported actual
image assets received their own 80-navigation pass under the original frozen
baseline harness/browser/cgroup limits. The
[baked comparison](../reviews/evidence/2026-12-20-maintenance-assessment/frontend-loading-baked-2.3.0-comparison.json)
records 61.35–64.08% lower cold transfer and 93.78–99.65% lower warm transfer.
Six automation-readiness median flags remain; there are no native LCP, CLS or
long-task review flags in that run. Five observations per group do not establish
stable latency tails.

A separate common-harness diagnostic measured the exact same readiness elements
with browser DOM/CSS visibility inspection and animation-frame callbacks, while
retaining the original expectation wait. All 450 navigations verified identical
native/Playwright target elements. A clean repeat replaced the potentially
CPU-contaminated report/research baseline groups. Across eight clean
baseline-to-baked groups, target-visible median deltas were −0.402 to +8.785ms;
the roughly 450ms automation increase was not reproduced as target-visible delay.
Same-browser timestamps directly show hundreds of milliseconds of assertion wait
after the matching target is visible, including in the unchanged baseline.
This supports a polling-sensitive interpretation, without erasing any original
flag or claiming universal loading improvement. Visibility inspection adds
overhead and does not prove actual presentation, hit testing, full interaction
readiness or field/SLA behavior. See the
[method and preserved limitations](../reviews/evidence/2026-12-20-maintenance-assessment/frontend-native-readiness-method.md)
and [summary](../reviews/evidence/2026-12-20-maintenance-assessment/frontend-native-readiness-summary.json).

## Actual nginx transport checks

Public fingerprinted assets enable gzip at level 5 with a 1,024-byte threshold,
`Vary: Accept-Encoding` and one-year immutable caching for successful, partial
and not-modified responses (200/206/304). Missing or failed assets use `no-store`
so an early missing chunk cannot poison the browser cache for a year.
The unchanged font binaries now enter Vite's fingerprinted asset pipeline,
allowing the same safe caching and precompression instead of inheriting HTML's
`no-store` policy under fixed `/fonts/` names. Embedded notices and names remain
intact, and the web compliance README reproduces their copyright notices.
Compression is globally
off for other routes. Authenticated/proxied responses and nginx-generated errors
have one authoritative `Cache-Control: no-store`; upstream cache headers are
hidden. HTML remains `no-store`; `theme-init.js` retains explicit revalidation.

Run the transport probe against a disposable actual web/API image pair:

```bash
node web/scripts/verify_asset_transport.mjs \
  http://127.0.0.1:PORT/ /path/to/transport.json
```

It compares identity/gzip wire bytes, verifies exact decoded content, checks
immutable/Vary behavior, font URL/content preservation, missing-asset recovery
and uncompressed HTML/API responses, and checks single
cache/request-ID headers on API success, redirect, 404 and nginx-generated 413.
The upload control declares a large content length without sending a large body.
The normal API control requires HTTP 200; an unavailable proxy cannot masquerade
as a passing application. A separately controlled negative case may set
`THREATLENS_ASSET_PROBE_API_STATUS=502`, `504` or `unavailable` (502/504), and
`THREATLENS_ASSET_PROBE_API_PATH` for an explicitly configured synthetic peer.
Record the actual status. A mount-based configuration probe qualifies that
configuration and asset set; release acceptance still needs the rebuilt exact
image pair and the existing publication smoke gates.
