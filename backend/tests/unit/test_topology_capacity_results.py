from copy import deepcopy

import pytest

from scripts.topology_capacity_results import compare_topology_results


def artifact():
    routes = {"items": "/api/v1/items", "statistics": "/api/v1/stats/overview", "exports": "/api/v1/exports/jobs"}
    requests = [{"kind": kind, "status": 200, "elapsed_ms": elapsed, "reader": 0, "bytes": 100,
        "route": routes[kind], "cursor_continuation": False}
        for kind in ("items", "statistics", "exports") for elapsed in [100] * 28 + [200] * 2]
    summary = {"attempts": 30, "status_counts": {"200": 30}, "p50_ms": 100, "p95_ms": 200,
        "successful_p95_ms": 200, "sample_qualification": "at_least_30_samples"}
    harness = ("qualify_local_topology.py", "qualification_fixture.py", "qualification_retained_fixture.py",
        "qualification_workload.py", "qualification_runtime.py", "web/browser/server/fixture_server.py",
        "backend/tests/capacity/workload_support.py")
    queues = ("default", "ingest", "processing", "exports-v1", "ai", "maintenance", "notifications")
    return {"schema_version": 1, "measurement_contract": "retained-http-mixed-v3", "kind": "local_topology_qualification",
        "status": "passed", "scope": "disposable_local_only", "production_qualified": False,
        "source_revision": "a" * 40, "source_dirty": False, "source_binding": "controlled source snapshot",
        "backend_source_snapshot_sha256": "a" * 64, "nginx_source_sha256": "b" * 64, "nginx_main_source_sha256": "c" * 64,
        "runtime_packages": {"SQLAlchemy": "2.0.0"},
        "cleanup": {"status": "passed", "remaining_container_ids": [], "remaining_process_roles": [], "errors": [],
                    "exact_label": "threatlens.qualification.run=" + "d" * 32},
        "harness_sha256": {name: "e" * 64 for name in harness},
        "container_image_ids": {role: "sha256:" + "f" * 64 for role in ("postgres", "redis", "nginx")},
        "container_memory": {role: {"current_bytes": 100, "peak_bytes": 200, "events": {"oom": 0, "oom_kill": 0, "max": 0}}
            for role in ("postgres", "redis", "nginx")},
        "independent_host_monitor": {"fleet_available": True, "active_incidents": {}, "fleet": {
            role: {"running": 1, "oom_instances": 0, "memory_limit_bytes": 1024**3 if role == "postgres" else 128 * 1024**2}
            for role in ("postgres", "redis", "nginx")}},
        "platform": "synthetic Linux", "cpu_affinity": [0], "initial_host_cpu_affinity": [0, 1],
        "limits": {"retained_items": 10000, "reader_phases": [1], "duration_seconds": 30, "per_phase_duration_seconds": 30,
            "concurrency": 1, "article_bytes": 2048, "warmup_settlement_ceiling_seconds": 300,
            "explicit_dispatch_interval_seconds": 5, "host_cpu_count": 1, "container_cpu_total": 1.5,
            "latency_p95_ms": 60000, "process_rss_bytes": 4096 * 1024**2, "postgres_memory_bytes": 1024**3,
            "redis_memory_bytes": 128 * 1024**2, "nginx_memory_bytes": 128 * 1024**2,
            "aggregate_memory_ceiling_bytes": (4096 + 1024 + 128 + 128) * 1024**2},
        "measurements": {"corpus": {"retained_items": 10000, "retained_feeds": 20,
            "article_bytes": 2048, "feed_skew": "3x", "handling_mode": "enforced", "seed_elapsed_ms": 1},
            "measurement_contract": "retained-http-mixed-v3", "navigation": "offset", "expected_navigation": "offset",
            "dispatch_contract": "canonical-credential-bound-recovery-API; production dispatcher wake every 5 seconds; normal repair grace",
            "warmup_settlement_ceiling_seconds": 300, "http_requests": 90, "http_errors": [], "producer_errors": [],
            "latency_p50_ms": 100, "latency_p95_ms": 200, "memory_peak_bytes": 1000, "backlog_recovery_ms": 20000,
            "disjoint_export_artifacts": [{"round": 1, "source_group": group, "item_count": 20,
                "size_bytes": 200000, "sha256": ("a" if group == 0 else "b") * 64} for group in (0, 1)],
            "reader_phases": [{"readers": 1, "duration_seconds": 30, "arrival_model": "paced_closed_loop_150ms",
                "by_path": {kind: deepcopy(summary) for kind in ("items", "statistics", "exports")},
                "http": {**summary, "attempts": 90, "status_counts": {"200": 90}}, "requests": requests,
                "http_errors": [], "producer_errors": [], "controlled_provider_calls": [{"success": True, "elapsed_ms": 200}],
                "processing_items": 40, "backlog_recovery_ms": 20000, "recovered_under_read_load": True,
                "memory_peak_bytes": 1000, "samples": [{"process_rss_bytes_by_role": {"api": 1000}}],
                "final_background": {"ingested_items": 12, "ingestion_ready": 12, "processing_pending": 0,
                    "processing_oldest_age_ms": 0, "queue_lengths": {queue: 0 for queue in queues}, "unacked": 0,
                    "unfinished_work_sample": [], "ai_runs": 1, "ai_ready": 1, "ai_receipts": 1, "ai_usage": 1,
                    "processing_work_by_state": [{"stage": stage, "status": "succeeded", "attempts": 1, "count": count}
                        for stage, count in (("article", 12), ("classification", 92), ("ioc", 92))]}}]}}


def test_comparison_retains_changed_navigation_and_flags_regression():
    baseline = artifact()
    candidate = deepcopy(baseline)
    candidate["measurements"]["navigation"] = "cursor"
    candidate["measurements"]["expected_navigation"] = "cursor"
    phase = candidate["measurements"]["reader_phases"][0]
    for row in phase["requests"]:
        if row["kind"] == "items":
            row.update(route="/api/v1/items/library", cursor_continuation=True)
        if row["kind"] == "statistics" and row["elapsed_ms"] == 200:
            row["elapsed_ms"] = 300
    phase["by_path"]["statistics"].update(p95_ms=300, successful_p95_ms=300)
    result = compare_topology_results(baseline, candidate)
    assert result["compatible"] and result["conclusive"]
    assert result["navigation"] == {"baseline": "offset", "candidate": "cursor"}
    assert len(result["regressions"]) == 1
    assert result["regressions"][0]["path"] == "statistics"


@pytest.mark.parametrize("field,value", [("limits", {}), ("harness_sha256", {}),
    ("container_image_ids", {}), ("cleanup", {"status": "failed"}), ("status", "failed")])
def test_incompatible_or_failed_evidence_is_not_a_pass(field, value):
    baseline = artifact()
    candidate = deepcopy(baseline)
    candidate[field] = value
    result = compare_topology_results(baseline, candidate)
    assert not result["compatible"] and not result["conclusive"]


def test_small_samples_are_inconclusive_and_rejections_are_never_fast_successes():
    baseline, candidate = artifact(), artifact()
    row = candidate["measurements"]["reader_phases"][0]["by_path"]["items"]
    row.update(attempts=3, status_counts={"200": 3}, p95_ms=100, successful_p95_ms=100,
               sample_qualification="small_sample_inconclusive")
    phase = candidate["measurements"]["reader_phases"][0]
    phase["requests"] = [request for index, request in enumerate(phase["requests"]) if request["kind"] != "items" or index < 3]
    phase["http"].update(attempts=63, status_counts={"200": 63})
    candidate["measurements"]["http_requests"] = 63
    assert not compare_topology_results(baseline, candidate)["conclusive"]
    row["status_counts"] = {"200": 2, "503": 1}
    assert not compare_topology_results(baseline, candidate)["compatible"]


@pytest.mark.parametrize("path", [
    ("schema_version",), ("harness_sha256",), ("container_image_ids",), ("backend_source_snapshot_sha256",),
    ("source_revision",), ("nginx_source_sha256",), ("nginx_main_source_sha256",), ("runtime_packages",),
    ("platform",), ("cpu_affinity",), ("initial_host_cpu_affinity",), ("limits",), ("container_memory",),
    ("independent_host_monitor",), ("cleanup",), ("cleanup", "remaining_process_roles"), ("measurements", "corpus"),
    ("independent_host_monitor", "fleet", "postgres", "memory_limit_bytes"),
    ("container_memory", "postgres", "events", "max"),
    ("measurements", "dispatch_contract"), ("measurements", "warmup_settlement_ceiling_seconds"),
    ("measurements", "navigation"), ("measurements", "disjoint_export_artifacts"),
    ("measurements", "expected_navigation"),
    ("measurements", "reader_phases", 0, "requests"), ("measurements", "reader_phases", 0, "samples"),
    ("measurements", "reader_phases", 0, "controlled_provider_calls"),
    ("measurements", "reader_phases", 0, "final_background"),
], ids=lambda path: ".".join(map(str, path)))
def test_missing_evidence_on_both_sides_never_establishes_compatibility(path):
    baseline, candidate = artifact(), artifact()
    for run in (baseline, candidate):
        target = run
        for component in path[:-1]:
            target = target[component]
        del target[path[-1]]
    compared = compare_topology_results(baseline, candidate)
    assert not compared["compatible"] and not compared["conclusive"]
    assert compared["incompatible_fields"]


@pytest.mark.parametrize("problem", ["zero_provider", "missing_receipt", "unready_ingest", "queued_work",
    "unacked", "incomplete_stage", "oom", "oom_kill", "wrong_actual_limit", "hash_placeholder", "fake_image", "summary_mismatch", "remaining_process", "duplicate_export"])
def test_forged_pass_status_does_not_replace_completion_and_input_evidence(problem):
    baseline, candidate = artifact(), artifact()
    phase = candidate["measurements"]["reader_phases"][0]
    background = phase["final_background"]
    if problem == "zero_provider":
        phase["controlled_provider_calls"] = []
        background.update(ai_runs=0, ai_ready=0, ai_receipts=0, ai_usage=0)
    elif problem == "missing_receipt":
        background["ai_receipts"] = 0
    elif problem == "unready_ingest":
        background["ingestion_ready"] = 11
    elif problem == "queued_work":
        background["queue_lengths"]["processing"] = 1
    elif problem == "unacked":
        background["unacked"] = 1
    elif problem == "incomplete_stage":
        background["processing_work_by_state"][1]["status"] = "retry_wait"
    elif problem == "oom":
        candidate["container_memory"]["postgres"]["events"]["oom"] = 1
    elif problem == "oom_kill":
        candidate["container_memory"]["postgres"]["events"]["oom_kill"] = 1
    elif problem == "wrong_actual_limit":
        candidate["independent_host_monitor"]["fleet"]["postgres"]["memory_limit_bytes"] = 2 * 1024**3
    elif problem == "hash_placeholder":
        candidate["harness_sha256"] = {key: "same" for key in candidate["harness_sha256"]}
    elif problem == "fake_image":
        candidate["container_image_ids"]["postgres"] = "latest"
    elif problem == "remaining_process":
        candidate["cleanup"]["remaining_process_roles"] = ["processing"]
    elif problem == "duplicate_export":
        exports = candidate["measurements"]["disjoint_export_artifacts"]
        exports[1]["sha256"] = exports[0]["sha256"]
    else:
        phase["by_path"]["items"]["p95_ms"] = 1
    compared = compare_topology_results(baseline, candidate)
    assert not compared["compatible"] and not compared["conclusive"]


def test_transient_charge_peak_and_reclaim_pressure_are_explicit_not_a_changed_runtime_cap():
    baseline, candidate = artifact(), artifact()
    limit = candidate["limits"]["postgres_memory_bytes"]
    candidate["container_memory"]["postgres"].update(peak_bytes=limit + 8192)
    candidate["container_memory"]["postgres"]["events"]["max"] = 3
    compared = compare_topology_results(baseline, candidate)
    assert compared["compatible"] and compared["conclusive"]
    memory = compared["memory_observations"]["candidate"]["postgres"]
    assert memory["independently_observed_limit_bytes"] == memory["configured_limit_bytes"] == limit
    assert memory["peak_over_configured_bytes"] == 8192
    assert compared["resource_pressure_warnings"] == [{"source": "candidate", "service": "postgres",
        "code": "memory_pressure_observed", "peak_over_configured_bytes": 8192, "max_boundary_events": 3}]
