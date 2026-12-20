# Retained-corpus HTTP capacity review

Status: verified in the declared local scope. All candidate cases passed; the
longer 100k baseline hit its connection deadline twice at 20 readers. The 10k
latency comparison passes, while 100k comparisons retain their sample/failure
limitations and explicit resource-pressure warnings.

Final independent outcome/evidence review passed at `8afa088e`. Source, comparator and
process-family cleanup reviews passed; initial outcome checks found no mismatch
in raw hashes, counts, cleanup, source identities or recomputed comparisons.

## Question and measured boundary

This work qualifies a bounded local experiment at 10,000 and 100,000 retained
articles, with 1, 5 and 20 paced concurrent readers and overlapping background
work. These are synthetic scenarios, not supported product limits. The frozen
baseline is `7c89d076`; candidate application source and runtime dependencies
are fingerprinted independently in every result.

These are historical source snapshots with `VERSION=2.2.0` and the cached
PostgreSQL 16.14 image. The final candidate repeat uses detached source commit
`7221c501`, matching the same backend snapshot hash as earlier candidate runs.
Later 2.3 version metadata and PostgreSQL 16.16 qualification are separate gates;
these results do not assert performance of the final versioned application image.

The existing disposable topology qualifier supplies real nginx ingress,
cookie/CSRF authentication, PostgreSQL, Redis, separate prefork processing/export
workers and maintenance/notification/AI consumers. It snapshots backend source
and migrations rather than treating a dependency-inventory image as candidate
application source. The nginx inventory image supplies its executable and static
files. This experiment does not qualify the final application image or browser.

| Work | Bound and evidence |
| --- | --- |
| Item navigation | 25 items per request; baseline offset API, candidate cursor API with response/continuation validation |
| Overview statistics | Bounded overview request with `feed_limit=100` |
| Export library | Authenticated durable export-job list |
| Processing | 40 new 21 KiB evidence articles per phase, spread over eight feeds; actual credential-bound recovery admission |
| Ingestion | 12 new controlled RSS records per phase, normalized/upserted by production services, then actual HTTP article-work admission |
| Exports | Two disjoint 20-item full-text JSONL artifacts per phase, verified for exact source IDs and complete text |
| Controlled AI | One connection-test producer paced at two seconds, with positive task/receipt/usage reconciliation |

The retained corpus has 20 disabled feeds, with three times a peer's population
in the first feed. Retained articles start with current classification and
completed empty IOC state. Bodies are repetitive 2 KiB synthetic text and do not
model arbitrary document storage/compression. Handling policy is enforced with
one synthetic administrator and unrestricted feed labels.

Readers use a closed-loop 150 ms pause after each request. Slower responses
therefore reduce the offered request rate. This does not find an open-loop
saturation point. Original phases last 30 seconds; the final 100k repeats use
60-second phases. Fewer than 30 samples on any path makes its tail comparison
inconclusive.

## Final profile and acceptance

Both revisions and both corpora use one host CPU affinity for API/workers/client,
a PostgreSQL quota of one CPU, and Redis/nginx quotas of 0.25 CPU each: a bounded
2.5-CPU lab profile. PostgreSQL is capped at 1 GiB and Redis/nginx at 128 MiB each,
with swap disabled. The API/worker RSS guard is 4 GiB, giving a nominal 5.25 GiB
guard-plus-container envelope. Driver/observer RSS is outside that guard; host
process RSS is sampled rather than enforced by a shared cgroup.

Warm-up and final settlement have 300-second ceilings, accommodating ordinary
60-second/120-second durable retry backoffs. Production repair grace and retry
delays are unchanged. The production dispatcher is explicitly awakened every
five seconds. This is a declared measurement profile, not default deployment
freshness. Native feed polling/coordinator admission is qualified separately.

Every accepted export must be ready and preserve complete disjoint source text.
All evidence classification/IOC work and new ingestion must finish, modeled
queues and unacknowledged work must drain, worker canaries must be fresh, and
positive controlled provider calls must have matching task/receipt/usage rows.
HTTP errors, producer errors, container OOMs, independent-monitor incidents and
failed cleanup fail the experiment. A 60-second HTTP p95 argument is a safety
ceiling, not a usability objective or production SLA.

The comparator rejects missing or malformed source/harness/image hashes,
resource settings, corpus, product navigation, raw request summaries,
background completion, receipt, full-text export, OOM, monitor or cleanup
evidence. Equality between two missing fields does not establish compatibility.
Different baseline/candidate navigation contracts are retained explicitly.

## Diagnostic trials retained

Earlier failures were used to correct the measurement without weakening its
completion or receipt gates:

- The first fixture published legacy classification/IOC/article tasks while the
  production durable dispatcher also discovered work. Ingestion source hashes
  were identical across both revisions. The corrected fixture uses one durable
  admission path and keeps archive rows current/completed.
- A missing AI consumer and an inherited fixed-port nginx healthcheck were
  fixture/topology failures, corrected before subsequent trials.
- A 60-second warm-up/settlement ceiling cut off ordinary first-retry backoffs.
  The retained diagnostic records `busy`, attempt 1 and its due retry. Those
  trials remain failures under their original 60-second profile.
- The outer fixture's OpenAPI route masked the mounted product schema. Both
  completed v2 10k cases therefore used the legacy offset API. Their results
  cannot be labeled cursor measurements. A native mounted-ASGI regression now
  reproduces that boundary, and final trials assert the expected capability.
- At 100k, the v2 baseline saturated its PostgreSQL 0.5-CPU quota. Docker samples
  showed roughly 49–52% of one CPU while the API's 3+1 connection pool timed out
  at ten seconds. The observation endpoint returned HTTP 500 and authentication
  lookups also timed out. Cleanup passed. This is a real observed resource limit;
  the final profile raises PostgreSQL uniformly for both revisions, without
  increasing pools/deadlines or hiding failures. Final failure artifacts retain
  partial HTTP attempts and samples if observation itself is saturated.

The successful legacy-offset v2 10k observations were:

| Readers | Baseline HTTP attempts / p95 | Candidate HTTP attempts / p95 |
| --- | ---: | ---: |
| 1 | 132 / 129 ms | 132 / 136 ms |
| 5 | 413 / 380 ms | 399 / 431 ms |
| 20 | 441 / 1,929 ms | 449 / 2,146 ms |

All 1,966 attempts returned HTTP 200. These are single shared-host observations
of the old pagination workflow, not evidence for the cursor improvement.

## Final results

The independently reviewed v3 cursor smoke passed 46/46 HTTP requests, including
14 actual cursor continuations. The complete 10k pair passed:

| Readers | Baseline attempts / HTTP p95 | Candidate attempts / HTTP p95 |
| --- | ---: | ---: |
| 1 | 138 / 124 ms | 143 / 117 ms |
| 5 | 621 / 159 ms | 653 / 153 ms |
| 20 | 937 / 972 ms | 950 / 935 ms |

All 3,442 requests returned HTTP 200. Every path has at least 30 samples; the
strict comparison is compatible and has no p50/p95 regression over its
provisional 20% guard. Baseline uses offset pagination; candidate uses validated
cursor requests. This is one shared-host comparison, not proof of a stable
population improvement.

Both cases completed all 36 ingested articles, three processing bursts and six
full-text exports. Baseline provider calls/receipts/usage reconcile at 38/38/38;
candidate at 39/39/39. Maximum observed attempt count is two, with backlog
recovery varying between rounds rather than establishing a throughput gain.
Peak sampled API/worker RSS was 2,699/2,730 MiB; PostgreSQL cgroup peaks were
409/415 MiB. Container OOM counts and independent incidents were zero, and exact
cleanup left no owned process roles or containers.

The original 100k 30-second phases also completed all background and HTTP gates:

| Readers | Baseline attempts / HTTP p95 | Candidate attempts / HTTP p95 |
| --- | ---: | ---: |
| 1 | 72 / 549 ms | 95 / 450 ms |
| 5 | 117 / 2,350 ms | 194 / 1,542 ms |
| 20 | 129 / 8,088 ms | 226 / 4,661 ms |

All 833 requests returned HTTP 200. The baseline has only 24 samples per path at
one reader, so the complete comparison remains inconclusive. Both references
were then repeated uniformly at 60 seconds per phase, without changing any of
the seven measured harness inputs, runtime limits or completion gates:

| Readers | Baseline attempts / all-attempt HTTP p95 | Candidate attempts / HTTP p95 |
| --- | ---: | ---: |
| 1 | 148 / 639 ms | 197 / 417 ms |
| 5 | 245 / 2,142 ms | 357 / 1,742 ms |
| 20 | 279 / 7,922 ms; **two HTTP 503s** | 391 / 5,284 ms; all HTTP 200 |

The baseline's statistics/export-library requests reached approximately ten
seconds before returning HTTP 503; it is a failed qualification, even though its
background work and cleanup completed. The strict comparator rejects a clean
paired-latency claim rather than treating those errors as successful requests.
The candidate passed all 945 attempts, with at least 65 samples on every path,
36 ready ingested articles, 196 completed classification/IOC stages each, six
verified full-text exports and 63/63/63 provider task/receipt/usage rows. Maximum
attempt count was two. Its backlog recovery by phase was 111/110/113 seconds;
peak sampled API/worker RSS was 2,744 MiB. This is a successful candidate stress
case with slow tails, not a low-latency guarantee at 20 readers.

PostgreSQL pressure remains visible in both 100k profiles:

| Profile | Baseline peak above configured cap / max-boundary events | Candidate peak above configured cap / max-boundary events |
| --- | ---: | ---: |
| 30 seconds | 327,680 bytes / 3,995 | 180,224 bytes / 2,691 |
| 60 seconds | 352,256 bytes / 3,428 | 315,392 bytes / 3,125 |

Independent inspection confirmed the actual configured 1 GiB caps, with zero
OOMs. Linux permits transient charge peaks above `memory.max`; the comparator
therefore verifies inspected limits and retains exact peak excess and boundary
events as warnings. It does not impose a tolerance or erase pressure. The
original rejected comparison is retained. See the pinned
[Linux cgroup v2 memory interface](https://docs.kernel.org/6.8/admin-guide/cgroup-v2.html#memory-interface-files)
documentation, accessed December 20, 2026.

Raw results retain request samples, status/error counts, per-path latency, queue
depth/unacknowledged work, durable stage/attempt/retry/lease observations, DB
activity and lock-query age, RSS, cgroup peaks/OOMs and exact cleanup outcomes.

An out-of-band observer records CPU deltas for owned host API/Celery/Beat/driver
roles using PID plus creation boot ticks, and owned-label Docker CPU, network,
block-I/O and memory counters. First CPU intervals and short-lived processes
between samples are excluded. This is utilization sampling, not a flamegraph.
Docker cannot attribute nginx host-network traffic; PostgreSQL/Redis bridge
counters and decoded HTTP response-body totals are reported without claiming
isolated ingress-wire bytes.

All six full-size cases have utilization coverage beginning before API listening.
The three profiler segments contain 271 timestamped samples and no observation
errors. At 100k, PostgreSQL's sampled CPU p95 was approximately one CPU. Together
with reclaim-boundary events and slow statistics reads, this makes database
work the first probable bottleneck; it does not isolate CPU from reclaim costs.
Whole-case utilization includes
migrations, seeding, warm-up, load and settlement; it is not isolated per-request
CPU attribution. At one reader in the final candidate, item-page p95 was 54 ms
and statistics p95 562 ms, making statistics a measured next optimization target.

Machine-readable evidence is in
[the summary](evidence/2026-12-20-maintenance-assessment/retained-http/summary.json),
[the successful 10k comparison](evidence/2026-12-20-maintenance-assessment/retained-http/10000-v3-comparison.json),
[the inconclusive 100k 30-second comparison](evidence/2026-12-20-maintenance-assessment/retained-http/100000-v3-comparison.json)
and [the rejected 100k 60-second comparison](evidence/2026-12-20-maintenance-assessment/retained-http/100000-v3-60s-comparison.json).
The directory includes seven original run artifacts, source-review hashes,
profiler source/aggregates, command ledgers and the earlier diagnostic-trial index.
Private raw logs/profiler observations remain under the owned maintenance state
directory with SHA256 references. All owned process/container cleanup checks pass.

## Limits and next step

Controlled provider calls execute synchronously in a qualification API thread
through production AI services. They qualify provider admission/persistence
contention, not Celery AI throughput. The experiment excludes real provider
behavior/cost, report production, lifecycle work, multiple API pools, long soaks,
broker crash recovery, varied policy/tenant distributions, realistic document
sizes and final-image/platform qualification. Other release gates cover their
separate stated boundaries.

Before promising a deployment capacity, repeat on the final runtime and intended
resources, with representative document/policy distributions and a longer
arrival-controlled workload. Investigate statistics query costs and database
pressure before adding result caching; any cache must retain current principal
and policy authority. Actual latency, throughput, retries and resource pressure
must determine the deployment budget; a passing test count or artifact hash does
not establish a production capacity or service-level promise.
