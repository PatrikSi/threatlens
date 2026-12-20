# Native readiness diagnostic

This private diagnostic addresses the five automation-readiness median flags in the original host-built 2.3.0 comparison. It does not modify application or repository source.

The exact four affected readiness targets are matched with browser DOM/CSS visibility inspection from MutationObserver and animation-frame callbacks. Two consecutive visible-frame callbacks are recorded. Each navigation verifies that this native target is the same DOM element returned by its original Playwright getByRole readiness locator. Original expectation polling and two subsequent animation frames are retained alongside these native timestamps. The same read-only synthetic HTTP fixtures, immutable browser image, Node runtime, viewport and observed 2 CPU / 2 GiB / 512 PID caps are used throughout.

All 450 diagnostic navigations passed. Runs comprise 120 original baseline navigations, 120 host-candidate navigations, 120 separately exported baked-candidate navigations and a 90-navigation clean baseline repeat of the three views touched by a possible external CPU overlap. The original later statistics baseline was outside that overlap. The repeat differs only by removing statistics from the scenario list; its observer and readiness logic are byte-identical. All four run manifests record empty owned-container cleanup inventories.

The original baseline is preserved. An unintended external one-CPU probe may have overlapped it between 2026-12-20T22:45:02.530895126Z and 22:46:19Z. Exact times and duration were not captured; the approximately 15-second duration was only an operator estimate. Report/research comparisons use the later clean baseline repeat. Root and backend paused heavy jobs for the paired runs and repeat. The first private r1 harness failed before navigation because one fixture import was missing; its failed startup log and empty cleanup manifest remain retained separately.

The final host and baked builds remain separate subjects. Index hashes are recorded in the raw artifacts and asset inventories. Baked bytes came from the owner's final-four-image-7c85d552/web-static-export directory. This is a declared exported-byte input, not a fresh independent registry-provenance qualification.

Native timing is a diagnostic visibility proxy, not proof of actual presentation, hit testing, full interaction readiness, field Web Vitals or a production latency SLA. Observer DOM/layout inspection adds overhead. Per-navigation same-browser visibility-to-assertion gaps avoid Node/browser clock alignment when diagnosing polling delay. Fifteen observations per group do not establish stable population tails; the nearest-rank p95 is their maximum.

The original five flags and all earlier measurements are unchanged. The diagnostic reproduces hundreds of milliseconds of automation wait after the matching target is visible, while the uncontended baseline-to-baked target-visible medians differ by less than 10 ms across the eight observed scenario/cache groups. This supports a disposition of polling-sensitive readiness observations, not a claim that every possible loading delay has been excluded.


Post-review geometry check: all450 recorded stable targets have both positive
width and height (minimum113×28px). First-to-second visible callback intervals
have median14.2ms, p95 16.8ms and range1.3–17.1ms. The observer predicate permits
positive width OR height, while original Playwright visibility requires both.
Only stable-callback rectangles were recorded, so first-callback dimensions are
not independently established. Keep this explicit instrumentation limitation;
it does not erase the observed same-browser expectation gaps or establish actual
paint/interaction readiness. The original diagnostic summary remains unchanged.
