"""Compare the existing qualifier's retained HTTP measurement contract."""
from __future__ import annotations

import math
import re
import statistics

CONTRACT = "retained-http-mixed-v3"
DISPATCH = "canonical-credential-bound-recovery-API; production dispatcher wake every 5 seconds; normal repair grace"
HARNESS_FILES = {"qualify_local_topology.py", "qualification_fixture.py", "qualification_retained_fixture.py",
    "qualification_workload.py", "qualification_runtime.py", "web/browser/server/fixture_server.py",
    "backend/tests/capacity/workload_support.py"}
ROLES = {"postgres", "redis", "nginx"}
QUEUES = {"default", "ingest", "processing", "exports-v1", "ai", "maintenance", "notifications"}
PATHS = ("items", "statistics", "exports")
MEMORY_REFERENCE = "https://docs.kernel.org/6.8/admin-guide/cgroup-v2.html#memory-interface-files"


def _number(value, *, positive: bool = False) -> float:
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0 or (positive and value == 0):
        raise ValueError("Capacity observations require finite nonnegative numbers")
    return float(value)


def _finite(value, *, positive=False) -> bool:
    try:
        _number(value, positive=positive)
    except ValueError:
        return False
    return True


def _integer(value, minimum=0) -> bool:
    return type(value) is int and value >= minimum


def _mapping(value) -> dict:
    return value if isinstance(value, dict) else {}


def _rows(value) -> list:
    return value if isinstance(value, list) else []


def _hash(value, *, image=False) -> bool:
    return isinstance(value, str) and re.fullmatch(("sha256:" if image else "") + "[a-f0-9]{64}", value) is not None


def _checks(checks: dict[str, bool], prefix: str) -> list[str]:
    return [f"{prefix}:{name}" for name, valid in checks.items() if not valid]


def _limits(run: dict) -> list[str]:
    limits = _mapping(run.get("limits"))
    phases = limits.get("reader_phases")
    valid_phases = (isinstance(phases, list) and bool(phases) and len(phases) <= 3
        and all(type(value) is int and value in (1, 5, 20) for value in phases) and len(set(phases)) == len(phases))
    affinity = run.get("cpu_affinity")
    valid_affinity = isinstance(affinity, list) and len(affinity) == 1 and _integer(affinity[0])
    initial = run.get("initial_host_cpu_affinity")
    checks = {"reader_phases": valid_phases, "cpu_affinity": valid_affinity,
        "platform": isinstance(run.get("platform"), str) and bool(run["platform"].strip()),
        "initial_host_cpu_affinity": isinstance(initial, list) and bool(initial) and all(_integer(value) for value in initial)
            and len(set(initial)) == len(initial) and valid_affinity and affinity[0] in initial,
        "duration_seconds": _integer(limits.get("duration_seconds"), 10) and limits["duration_seconds"] <= 3600,
        "retained_items": type(limits.get("retained_items")) is int and limits["retained_items"] in (100, 10000, 100000),
        "article_bytes": _integer(limits.get("article_bytes"), 256) and limits["article_bytes"] <= 8192,
        "concurrency": valid_phases and type(limits.get("concurrency")) is int and limits["concurrency"] == max(phases),
        "per_phase_duration_seconds": "duration_seconds" in limits and limits.get("per_phase_duration_seconds") == limits["duration_seconds"],
        "warmup_settlement_ceiling_seconds": type(limits.get("warmup_settlement_ceiling_seconds")) is int and limits["warmup_settlement_ceiling_seconds"] == 300,
        "explicit_dispatch_interval_seconds": type(limits.get("explicit_dispatch_interval_seconds")) is int and limits["explicit_dispatch_interval_seconds"] == 5,
        "host_cpu_count": type(limits.get("host_cpu_count")) is int and limits["host_cpu_count"] == 1,
        "container_cpu_total": _finite(limits.get("container_cpu_total"), positive=True) and limits["container_cpu_total"] == 1.5,
        "latency_p95_ms": _integer(limits.get("latency_p95_ms"), 1) and limits["latency_p95_ms"] <= 60000}
    memory_keys = ("process_rss_bytes", "postgres_memory_bytes", "redis_memory_bytes", "nginx_memory_bytes")
    checks.update({key: _integer(limits.get(key), 1) for key in memory_keys})
    checks["aggregate_memory_ceiling_bytes"] = all(checks[key] for key in memory_keys) and (
        limits.get("aggregate_memory_ceiling_bytes") == sum(limits[key] for key in memory_keys))
    return _checks(checks, "limits")


def _identity(run: dict) -> list[str]:
    harness, images = _mapping(run.get("harness_sha256")), _mapping(run.get("container_image_ids"))
    cleanup = _mapping(run.get("cleanup"))
    checks = {"schema_version": type(run.get("schema_version")) is int and run["schema_version"] == 1,
        "measurement_contract": run.get("measurement_contract") == CONTRACT,
        "kind": run.get("kind") == "local_topology_qualification", "status": run.get("status") == "passed",
        "scope": run.get("scope") == "disposable_local_only", "production_qualified": run.get("production_qualified") is False,
        "source_revision": isinstance(run.get("source_revision"), str) and re.fullmatch("[a-f0-9]{40}", run["source_revision"]) is not None,
        "source_dirty": type(run.get("source_dirty")) is bool,
        "source_binding": isinstance(run.get("source_binding"), str) and bool(run["source_binding"].strip()),
        "harness_sha256": HARNESS_FILES <= harness.keys() and all(isinstance(key, str) and _hash(value) for key, value in harness.items()),
        "container_image_ids": ROLES <= images.keys() and all(isinstance(key, str) and _hash(value, image=True) for key, value in images.items()),
        "runtime_packages": bool(_mapping(run.get("runtime_packages"))) and all(isinstance(key, str) and bool(key)
            and isinstance(value, str) and bool(value) for key, value in _mapping(run.get("runtime_packages")).items()),
        "cleanup": cleanup.get("status") == "passed" and cleanup.get("remaining_container_ids") == []
            and cleanup.get("remaining_process_roles") == [] and cleanup.get("errors") == [],
        "cleanup_label": isinstance(cleanup.get("exact_label"), str) and re.fullmatch("threatlens[.]qualification[.]run=[a-f0-9]{32}", cleanup["exact_label"]) is not None}
    for key in ("backend_source_snapshot_sha256", "nginx_source_sha256", "nginx_main_source_sha256"):
        checks[key] = _hash(run.get(key))
    return _checks(checks, "identity")


def _infrastructure(run: dict) -> list[str]:
    errors = []
    limits, memory = _mapping(run.get("limits")), _mapping(run.get("container_memory"))
    monitor = _mapping(run.get("independent_host_monitor"))
    errors += _checks({"fleet_available": monitor.get("fleet_available") is True,
        "active_incidents": monitor.get("active_incidents") == {},
        "fleet_roles": ROLES <= _mapping(monitor.get("fleet")).keys()}, "monitor")
    for role in ROLES:
        row = _mapping(memory.get(role))
        events = _mapping(row.get("events"))
        fleet = _mapping(_mapping(monitor.get("fleet")).get(role))
        current, peak = row.get("current_bytes"), row.get("peak_bytes")
        valid = _integer(current) and _integer(peak) and current <= peak
        errors += _checks({"memory": valid and _integer(limits.get(f"{role}_memory_bytes"), 1)
            and type(fleet.get("memory_limit_bytes")) is int
            and fleet["memory_limit_bytes"] == limits[f"{role}_memory_bytes"],
            "max_boundary_events": _integer(events.get("max")),
            "oom": type(events.get("oom")) is int and events["oom"] == 0
                and type(events.get("oom_kill")) is int and events["oom_kill"] == 0}, f"container:{role}")
        errors += _checks({"running": _integer(fleet.get("running"), 1),
            "oom_instances": type(fleet.get("oom_instances")) is int and fleet["oom_instances"] == 0}, f"monitor:{role}")
    return errors


def _memory_observations(run: dict) -> dict:
    limits, memory = _mapping(run.get("limits")), _mapping(run.get("container_memory"))
    fleet = _mapping(_mapping(run.get("independent_host_monitor")).get("fleet"))
    observed = {}
    for role in sorted(ROLES):
        row, events = _mapping(memory.get(role)), _mapping(_mapping(memory.get(role)).get("events"))
        configured, peak, boundary = limits.get(f"{role}_memory_bytes"), row.get("peak_bytes"), events.get("max")
        if not all(_integer(value) for value in (configured, peak, boundary)):
            observed[role] = {"status": "unavailable"}
            continue
        overage = max(0, peak - configured)
        observed[role] = {"configured_limit_bytes": configured,
            "independently_observed_limit_bytes": _mapping(fleet.get(role)).get("memory_limit_bytes"),
            "current_bytes": row.get("current_bytes"), "peak_bytes": peak,
            "peak_over_configured_bytes": overage, "max_boundary_events": boundary,
            "pressure_observed": overage > 0 or boundary > 0}
    return observed


def _summary(summary: dict, rows: list[dict]) -> bool:
    if not rows or any(not _finite(row.get("elapsed_ms"), positive=True) or row.get("status") != 200 for row in rows):
        return False
    values = sorted(row["elapsed_ms"] for row in rows)
    p50, p95 = round(statistics.median(values), 3), round(values[math.ceil(len(values) * .95) - 1], 3)
    return (type(summary.get("attempts")) is int and summary["attempts"] == len(rows)
        and all(_finite(summary.get(key), positive=True) for key in ("p50_ms", "p95_ms", "successful_p95_ms"))
        and summary.get("status_counts") == {"200": len(rows)}
        and type(_mapping(summary.get("status_counts")).get("200")) is int
        and summary.get("p50_ms") == p50 and summary.get("p95_ms") == p95
        and summary.get("successful_p95_ms") == p95
        and summary.get("sample_qualification") == ("at_least_30_samples" if len(rows) >= 30 else "small_sample_inconclusive"))


def _background(background: dict, *, phase: int, provider_total: int) -> list[str]:
    expected_ingest = 12 * (phase + 1)
    queues = _mapping(background.get("queue_lengths"))
    checks = {"ingestion": background.get("ingested_items") == background.get("ingestion_ready") == expected_ingest,
        "processing_pending": type(background.get("processing_pending")) is int and background["processing_pending"] == 0,
        "processing_oldest_age_ms": _finite(background.get("processing_oldest_age_ms")) and background["processing_oldest_age_ms"] == 0,
        "queues": QUEUES <= queues.keys() and all(type(value) is int and value == 0 for value in queues.values()),
        "unacked": type(background.get("unacked")) is int and background["unacked"] == 0,
        "unfinished_work_sample": background.get("unfinished_work_sample") == [],
        "provider_receipts": provider_total > 0 and all(type(background.get(key)) is int and background[key] == provider_total
            for key in ("ai_runs", "ai_ready", "ai_receipts", "ai_usage"))}
    states = background.get("processing_work_by_state")
    valid_states = (isinstance(states, list) and bool(states) and all(isinstance(row, dict)
        and row.get("stage") in ("article", "classification", "ioc", "tagging") and row.get("status") == "succeeded"
        and _integer(row.get("count"), 1) and _integer(row.get("attempts"), 1) for row in states))
    checks["processing_work_by_state"] = valid_states
    if valid_states:
        counts = {stage: sum(row["count"] for row in states if row["stage"] == stage) for stage in ("article", "classification", "ioc")}
        checks["completed_work"] = counts == {"article": expected_ingest,
            "classification": 40 * (phase + 2) + expected_ingest, "ioc": 40 * (phase + 2) + expected_ingest}
    return _checks(checks, "background")


def _phase(row: dict, *, index: int, limits: dict, provider_total: int, navigation: str) -> tuple[list[str], int]:
    readers = row.get("readers")
    valid_readers = type(readers) is int and readers in (1, 5, 20)
    requests = row.get("requests")
    valid_requests = valid_readers and isinstance(requests, list) and bool(requests) and all(isinstance(request, dict)
        and request.get("kind") in PATHS and _integer(request.get("reader")) and request["reader"] < readers
        and _integer(request.get("bytes")) and type(request.get("cursor_continuation")) is bool for request in requests)
    provider = row.get("controlled_provider_calls")
    valid_provider = isinstance(provider, list) and bool(provider) and all(isinstance(call, dict)
        and call.get("success") is True and _finite(call.get("elapsed_ms"), positive=True) for call in provider)
    checks = {"readers": valid_readers, "duration_seconds": _finite(row.get("duration_seconds"), positive=True)
            and _finite(limits.get("per_phase_duration_seconds"), positive=True)
            and row["duration_seconds"] >= limits.get("per_phase_duration_seconds", math.inf),
        "arrival_model": row.get("arrival_model") == "paced_closed_loop_150ms",
        "http_errors": row.get("http_errors") == [], "producer_errors": row.get("producer_errors") == [],
        "requests": valid_requests, "provider_calls": valid_provider,
        "processing_items": row.get("processing_items") == 40,
        "backlog_recovery_ms": _finite(row.get("backlog_recovery_ms"), positive=True),
        "recovered_under_read_load": type(row.get("recovered_under_read_load")) is bool}
    if valid_requests:
        routes = {"items": "/api/v1/items/library" if navigation == "cursor" else "/api/v1/items",
            "statistics": "/api/v1/stats/overview", "exports": "/api/v1/exports/jobs"}
        checks["product_routes"] = all(request.get("route") == routes[request["kind"]] for request in requests)
        checks["cursor_navigation"] = (any(request["cursor_continuation"] for request in requests if request["kind"] == "items")
            if navigation == "cursor" else not any(request["cursor_continuation"] for request in requests))
        checks["http_summary"] = _summary(_mapping(row.get("http")), requests)
        for kind in PATHS:
            checks[f"path:{kind}"] = _summary(_mapping(_mapping(row.get("by_path")).get(kind)), [r for r in requests if r["kind"] == kind])
    samples = row.get("samples")
    valid_samples = isinstance(samples, list) and bool(samples) and all(isinstance(sample, dict)
        and bool(_mapping(sample.get("process_rss_bytes_by_role")))
        and all(_integer(value) for value in sample["process_rss_bytes_by_role"].values()) for sample in samples)
    checks["samples"] = valid_samples
    checks["memory_peak_bytes"] = (valid_samples and _integer(row.get("memory_peak_bytes"), 1)
        and _integer(limits.get("process_rss_bytes"), 1) and row["memory_peak_bytes"] <= limits["process_rss_bytes"]
        and row["memory_peak_bytes"] == max(sum(sample["process_rss_bytes_by_role"].values()) for sample in samples))
    if valid_provider:
        provider_total += len(provider)
    errors = _checks(checks, f"phase:{index}")
    errors += [f"phase:{index}:{error}" for error in _background(_mapping(row.get("final_background")), phase=index, provider_total=provider_total)]
    return errors, provider_total


def _workload(run: dict) -> list[str]:
    measured, limits = _mapping(run.get("measurements")), _mapping(run.get("limits"))
    corpus = _mapping(measured.get("corpus"))
    phases = measured.get("reader_phases")
    valid_phases = isinstance(phases, list) and bool(phases) and all(isinstance(row, dict) for row in phases)
    checks = {"measurement_contract": measured.get("measurement_contract") == CONTRACT,
        "dispatch_contract": measured.get("dispatch_contract") == DISPATCH,
        "warmup_settlement_ceiling_seconds": measured.get("warmup_settlement_ceiling_seconds") == 300,
        "navigation": measured.get("navigation") in ("offset", "cursor"),
        "expected_navigation": measured.get("expected_navigation") in ("auto", measured.get("navigation")),
        "retained_items": _integer(corpus.get("retained_items"), 100) and corpus["retained_items"] == limits.get("retained_items"),
        "retained_feeds": corpus.get("retained_feeds") == 20,
        "article_bytes": _integer(corpus.get("article_bytes"), 256) and corpus["article_bytes"] == limits.get("article_bytes"),
        "feed_skew": isinstance(corpus.get("feed_skew"), str) and bool(corpus["feed_skew"].strip()),
        "handling_mode": corpus.get("handling_mode") == "enforced",
        "seed_elapsed_ms": _finite(corpus.get("seed_elapsed_ms"), positive=True),
        "reader_phases": valid_phases and [row.get("readers") for row in phases] == limits.get("reader_phases"),
        "http_errors": measured.get("http_errors") == [], "producer_errors": measured.get("producer_errors") == []}
    errors = _checks(checks, "workload")
    provider_total = 0
    if valid_phases:
        for index, row in enumerate(phases):
            found, provider_total = _phase(row, index=index, limits=limits, provider_total=provider_total,
                                          navigation=measured.get("navigation"))
            errors.extend(found)
        rows = [request for phase in phases for request in _rows(phase.get("requests")) if isinstance(request, dict)]
        summary = {"attempts": measured.get("http_requests"), "status_counts": {"200": len(rows)},
            "p50_ms": measured.get("latency_p50_ms"), "p95_ms": measured.get("latency_p95_ms"),
            "successful_p95_ms": measured.get("latency_p95_ms"),
            "sample_qualification": "at_least_30_samples" if len(rows) >= 30 else "small_sample_inconclusive"}
        errors += _checks({"http_totals": _summary(summary, rows)}, "workload")
        peaks = [row.get("memory_peak_bytes") for row in phases]
        recoveries = [row.get("backlog_recovery_ms") for row in phases]
        errors += _checks({"memory_peak_bytes": all(_integer(value, 1) for value in peaks)
            and measured.get("memory_peak_bytes") == max(peaks),
            "backlog_recovery_ms": all(_finite(value, positive=True) for value in recoveries)
            and measured.get("backlog_recovery_ms") == max(recoveries)}, "workload")
    artifacts = measured.get("disjoint_export_artifacts")
    valid_exports = isinstance(artifacts, list) and valid_phases and len(artifacts) == 2 * len(phases)
    if valid_exports:
        valid_exports = all(isinstance(row, dict) and row.get("round") == index // 2 + 1
            and row.get("source_group") == index % 2 and row.get("item_count") == 20
            and _integer(row.get("size_bytes"), 100000) and row["size_bytes"] <= 10 * 1024**2
            and _hash(row.get("sha256")) for index, row in enumerate(artifacts))
        valid_exports = valid_exports and all(artifacts[index]["sha256"] != artifacts[index + 1]["sha256"]
            for index in range(0, len(artifacts), 2))
    errors += _checks({"full_text_exports": valid_exports}, "workload")
    return errors


def compare_topology_results(baseline: dict, candidate: dict, *, regression_percent: float = 20) -> dict:
    _number(regression_percent)
    mismatches = []
    for label, run in (("baseline", baseline), ("candidate", candidate)):
        mismatches.extend(f"{label}:{error}" for error in [*_identity(run), *_limits(run), *_infrastructure(run), *_workload(run)])
    for field in ("harness_sha256", "container_image_ids", "platform", "cpu_affinity", "limits"):
        if baseline.get(field) != candidate.get(field):
            mismatches.append(field)
    a, b = baseline.get("measurements", {}), candidate.get("measurements", {})
    for field in ("dispatch_contract", "warmup_settlement_ceiling_seconds"):
        if a.get(field) != b.get(field):
            mismatches.append(f"workload:{field}")
    for field in ("retained_items", "retained_feeds", "article_bytes", "feed_skew"):
        if a.get("corpus", {}).get(field) != b.get("corpus", {}).get(field):
            mismatches.append(f"corpus:{field}")
    phase_a, phase_b = a.get("reader_phases", []), b.get("reader_phases", [])
    if not phase_a or [row.get("readers") for row in phase_a] != [row.get("readers") for row in phase_b]:
        mismatches.append("reader_phases")
    result = {"schema_version": 1, "kind": "retained_http_capacity_comparison", "measurement_contract": CONTRACT,
        "compatible": not mismatches, "incompatible_fields": mismatches, "conclusive": False,
        "regressions": [], "metrics": [], "regression_percent": regression_percent,
        "baseline_source": baseline.get("backend_source_snapshot_sha256"),
        "candidate_source": candidate.get("backend_source_snapshot_sha256"),
        "navigation": {"baseline": a.get("navigation"), "candidate": b.get("navigation")},
        "memory_observations": {"baseline": _memory_observations(baseline), "candidate": _memory_observations(candidate)},
        "memory_reference": MEMORY_REFERENCE,
        "scope": "Same-harness/configuration observations; operator must establish the same physical host. Not a production SLA."}
    result["resource_pressure_warnings"] = [{"source": label, "service": role, "code": "memory_pressure_observed",
        "peak_over_configured_bytes": row["peak_over_configured_bytes"], "max_boundary_events": row["max_boundary_events"]}
        for label, roles in result["memory_observations"].items() for role, row in roles.items() if row.get("pressure_observed")]
    if mismatches:
        return result
    conclusive = True
    for old, new in zip(phase_a, phase_b, strict=True):
        for kind in ("items", "statistics", "exports"):
            left, right = old.get("by_path", {}).get(kind, {}), new.get("by_path", {}).get(kind, {})
            counts = [left.get("attempts"), right.get("attempts")]
            if any(type(value) is not int or value < 1 for value in counts):
                raise ValueError("Capacity comparison lacks per-path attempts")
            if left.get("status_counts") != {"200": counts[0]} or right.get("status_counts") != {"200": counts[1]}:
                raise ValueError("Non-success attempts cannot satisfy a clean latency comparison")
            if min(counts) < 30:
                conclusive = False
            for percentile in ("p50_ms", "p95_ms"):
                previous = _number(left.get(percentile), positive=True)
                current = _number(right.get(percentile))
                delta = (current / previous - 1) * 100
                metric = {"readers": old["readers"], "path": kind, "metric": percentile,
                    "baseline": previous, "candidate": current, "delta_percent": round(delta, 3),
                    "sample_counts": counts,
                    "status": "insufficient_samples" if min(counts) < 30 else "review_regression" if delta > regression_percent else "within_guardrail"}
                result["metrics"].append(metric)
                if metric["status"] == "review_regression":
                    result["regressions"].append(metric)
    result["conclusive"] = conclusive
    return result
