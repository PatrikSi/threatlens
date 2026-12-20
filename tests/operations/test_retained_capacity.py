from __future__ import annotations

import copy
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/operations"))
from qualification_workload import CapacityRecoveryError, _accept_processing, _capacity_recovered, capture_capacity_failure, product_navigation, require_provider_evidence, summarize_requests, validate_item_navigation
from qualification_runtime import parse_memory_observation


class RetainedCapacityTests(unittest.TestCase):
    def test_cursor_navigation_requires_the_cursor_response_and_real_progress(self):
        page = {"items": [], "current_cursor": "current", "next_cursor": "following", "page_size": 25,
                "as_of": "2026-12-20T00:00:00Z"}
        self.assertEqual(validate_item_navigation(page, "cursor", "current"), "following")
        for change in ({"next_cursor": "current"}, {"current_cursor": None}, {"page_size": 100}, {"items": [None] * 26}):
            with self.assertRaises(ValueError):
                validate_item_navigation({**page, **change}, "cursor", "current")
        with self.assertRaises(ValueError):
            validate_item_navigation({"items": []}, "cursor", None)

    def test_saturated_observation_keeps_failed_and_completed_request_evidence(self):
        rows = [{"status": 200, "elapsed_ms": 10}, {"status": 503, "elapsed_ms": 1000}]
        with self.assertRaises(CapacityRecoveryError) as caught:
            with capture_capacity_failure(rows, [{"processing_pending": 2}], [], readers=20):
                error = RuntimeError("synthetic observation failure")
                error.response = Mock(status_code=500)
                raise error
        evidence = caught.exception.qualification_observations
        self.assertEqual(evidence["requests"], rows)
        self.assertEqual(evidence["http"]["status_counts"], {"200": 1, "503": 1})
        self.assertEqual(evidence["observation_error"], {"type": "RuntimeError", "status": 500})

    def test_outer_fixture_schema_is_rejected_instead_of_silently_using_offset(self):
        with self.assertRaisesRegex(ValueError, "product API"):
            product_navigation({"paths": {"/__browser__/ready": {"get": {}}}})

    def test_provider_evidence_requires_a_real_successful_call_and_matching_receipts(self):
        zero = {key: 0 for key in ("ai_runs", "ai_ready", "ai_receipts", "ai_usage")}
        ready = {key: 1 for key in zero}
        require_provider_evidence([{"success": True}], ready)
        for calls, evidence in (([], zero), ([], ready), ([{"success": True}], zero),
                                ([{"success": False}], ready), ([{"success": True}], {**ready, "ai_receipts": 0})):
            with self.assertRaisesRegex(RuntimeError, "Positive controlled"):
                require_provider_evidence(calls, evidence)

    def test_canonical_admission_refreshes_conflicts_and_bounds_the_selected_sources(self):
        client = Mock()
        def discovery(revision):
            return Mock(json=lambda: {"items": [
                {"item_id": "selected", "stage": "article", "revision": revision, "can_retry": True},
                {"item_id": "unrelated", "stage": "article", "revision": revision, "can_retry": True},
                {"item_id": "selected", "stage": "ioc", "revision": revision, "can_retry": True}]})
        client.get.side_effect = [discovery("old"), discovery("fresh")]
        client.post.side_effect = [
            Mock(status_code=409, json=lambda: {"error": {"code": "processing_conflict"}}),
            Mock(status_code=202, json=lambda: {"id": "accepted"})]
        self.assertEqual(_accept_processing(client, {"feed_ids": ["feed"], "item_ids": ["selected"]},
                                           {"article"}), ["accepted"])
        requests = [call.kwargs["json"] for call in client.post.call_args_list]
        self.assertEqual(requests[0]["items"], [{"item_id": "selected", "stage": "article", "revision": "old"}])
        self.assertEqual(requests[1]["items"], [{"item_id": "selected", "stage": "article", "revision": "fresh"}])
        self.assertNotEqual(requests[0]["idempotency_key"], requests[1]["idempotency_key"])

    def test_canonical_admission_keeps_capacity_rejections_visible(self):
        client = Mock()
        client.get.return_value = Mock(json=lambda: {"items": [
            {"item_id": "selected", "stage": "article", "revision": "current", "can_retry": True}]})
        client.post.return_value = Mock(status_code=429, json=lambda: {"error": {"code": "processing_capacity"}})
        with self.assertRaisesRegex(RuntimeError, "429"):
            _accept_processing(client, {"feed_ids": ["feed"], "item_ids": ["selected"]}, {"article"})
        self.assertEqual(client.post.call_count, 1)

    def test_cli_rejects_external_targets_and_invalid_scenarios_before_creation(self):
        script = Path(__file__).resolve().parents[2] / "scripts/operations/qualify_local_topology.py"
        common = [sys.executable, str(script), "--output", "/tmp/unused-capacity-test.json", "--target-id", "negative-test"]
        scenarios = [(["--reader-phases", "1,20,20"], {}),
                     (["--source-root", "/definitely/not/a/repository"], {}),
                     ([], {"THREATLENS_TEST_DATABASE_URL": "postgresql://not-an-authorized-fixture"})]
        for arguments, additions in scenarios:
            environment = {key: value for key, value in os.environ.items()
                           if key not in {"THREATLENS_TEST_DATABASE_URL", "THREATLENS_TEST_REDIS_URL", "THREATLENS_BROWSER_BASE_URL"}}
            result = subprocess.run([*common, *arguments], env={**environment, **additions},
                capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)

    def test_exact_cgroup_peak_and_oom_counters(self):
        value = parse_memory_observation("100\n200\nlow 0\nhigh 0\nmax 2\noom 0\noom_kill 0\n")
        self.assertEqual(value["current_bytes"], 100)
        self.assertEqual(value["peak_bytes"], 200)
        self.assertEqual(value["events"]["max"], 2)

    def test_unavailable_cgroup_observation_is_not_zero_memory(self):
        for raw in ("", "100\n200\nmax 0", "300\n200\noom 0\noom_kill 0", "100\n200\noom invalid\noom_kill 0"):
            with self.assertRaises(ValueError):
                parse_memory_observation(raw)

    def test_failed_attempts_are_visible_and_not_fast_successes(self):
        rows = [{"status": 200, "elapsed_ms": 10.0}, {"status": 503, "elapsed_ms": 1000.0},
                {"status": 0, "elapsed_ms": 20000.0}]
        summary = summarize_requests(rows)
        self.assertEqual(summary["status_counts"], {"200": 1, "503": 1, "0": 1})
        self.assertEqual(summary["p95_ms"], 20000.0)
        self.assertEqual(summary["successful_p95_ms"], 10.0)
        self.assertEqual(summary["sample_qualification"], "small_sample_inconclusive")

    def test_empty_measurement_is_not_zero_latency(self):
        summary = summarize_requests([])
        self.assertIsNone(summary["p50_ms"])
        self.assertIsNone(summary["p95_ms"])
        self.assertEqual(summary["attempts"], 0)

    def test_recovery_requires_all_accepted_work_and_worker_canaries(self):
        progress = {"classified": 40, "total": 40, "with_iocs": 40,
                    "queue_execution_fresh": {str(index): True for index in range(4)}}
        background = {"ingested_items": 12, "ingestion_ready": 12, "processing_pending": 0,
                      "queue_lengths": {"processing": 0}, "unacked": 0}
        self.assertTrue(_capacity_recovered(progress, background, ["ready", "ready"], 12))
        for field in ("ingestion_ready", "processing_pending", "unacked", "queue_lengths"):
            changed = copy.deepcopy(background)
            changed[field] = {"processing": 1} if field == "queue_lengths" else 1
            self.assertFalse(_capacity_recovered(progress, changed, ["ready", "ready"], 12))
        changed = copy.deepcopy(progress)
        changed["queue_execution_fresh"]["0"] = False
        self.assertFalse(_capacity_recovered(changed, background, ["ready", "ready"], 12))
        self.assertFalse(_capacity_recovered(progress, background, ["ready", "queued"], 12))


if __name__ == "__main__":
    unittest.main()
