"""Network-free checks for disposable image qualification."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
import uuid
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/operations"))
import image_capacity_stack as topology
import qualify_image_capacity as workload

sys.path.pop(0)


def config():
    result = {"name": "owned", "services": {}}
    for group, names in (("networks", topology.NETWORKS), ("volumes", topology.STORAGE)):
        result[group] = {
            name: {"internal": True, "labels": {topology.OWNER: "run"}, "name": "owned_" + name}
            for name in names
        }
    for role, ref in topology.image_set("candidate").items():
        result["services"][role] = {
            "image": ref,
            "pull_policy": "never",
            "labels": {topology.OWNER: "run"},
            "cpus": 1,
            "mem_limit": 2048,
            "pids_limit": 32,
            "networks": ["backplane"],
        }
    result["services"]["api"].update(networks=["backplane", "frontend"])
    result["services"]["web"].update(
        networks=["ingress", "frontend"], ports=[{"host_ip": "127.0.0.1", "target": 3000}]
    )
    return result


class IsolationTests(unittest.TestCase):
    def validate(self, rendered):
        topology.validate_config(
            rendered, topology.image_set("candidate"), "owned", "run", Path("/tmp/owned")
        )

    def test_only_disposable_resources_and_ephemeral_loopback_are_allowed(self):
        self.validate(config())
        for path, change in (
            (("services", "api"), {"networks": ["ingress"]}),
            (("services", "worker"), {"build": {"context": "."}}),
            (("services", "worker-ai"), {"image": "unowned:latest"}),
            (("services", "worker-exports"), {"ports": [{"target": 443}]}),
            (("services", "beat"), {"network_mode": "host"}),
            (("services", "web"), {"ports": [{"host_ip": "0.0.0.0", "target": 3000}]}),
            (
                ("services", "db"),
                {"volumes": [{"type": "bind", "source": "/srv/data", "target": "/var/lib/postgresql/data"}]},
            ),
            (
                ("services", "api"),
                {
                    "volumes": [
                        {
                            "type": "bind",
                            "source": "/tmp/provider.pem",
                            "target": "/provider.pem",
                            "read_only": True,
                        }
                    ]
                },
            ),
            (("services", "redis"), {"pids_limit": -1}),
            (("networks", "frontend"), {"internal": False}),
            (("volumes", "postgres_data"), {"external": True}),
            (("volumes", "postgres_data"), {"driver_opts": {"device": "/srv/data", "o": "bind"}}),
            (("volumes", "redis_data"), {"labels": {topology.OWNER: "another"}}),
        ):
            with self.subTest(path=path, change=change):
                rendered = config()
                rendered[path[0]][path[1]].update(change)
                with self.assertRaises(topology.QualificationFailure):
                    self.validate(rendered)

    def test_cleanup_refuses_mixed_ownership_and_rechecks_after_removal(self):
        with patch.object(topology, "require_local_docker", return_value={}):
            stack = topology.Stack(Path("/tmp"), "candidate", False)
        stack.started = True
        stack.compose = Mock()
        stack.execute = Mock(side_effect=["other\nowned", "owned"] * 3)
        with (
            patch.object(topology.time, "sleep"),
            self.assertRaisesRegex(topology.QualificationFailure, "ownership"),
        ):
            stack.close()
        stack.compose.assert_not_called()
        stack.resources = Mock(
            side_effect=[
                {"container": ["owned"]},
                {"container": ["owned"]},
                {"container": ["owned"]},
                {"container": []},
            ]
        )
        with patch.object(topology.time, "sleep"):
            stack.close()
        self.assertEqual(stack.compose.call_count, 2)
        stack.compose.assert_called_with("down", "--volumes", "--timeout", "8", timeout=100)

    def test_revision_and_metrics_presence_are_mandatory_for_measurements(self):
        with patch.object(topology, "require_local_docker", return_value={}):
            stack = topology.Stack(Path("/tmp"), "candidate", False)
        latest = max((topology.ROOT / "backend/alembic/versions").glob("[0-9][0-9][0-9][0-9]_*.py"))
        stack.python = Mock(return_value={"migration": latest.stem, "metrics_available": True})
        self.assertEqual(stack.verify_schema()["migration"], latest.stem)
        for migration, metrics in (("0128_item_navigation", True), (latest.stem, False)):
            stack.python.return_value = {"migration": migration, "metrics_available": metrics}
            with self.assertRaises(topology.QualificationFailure):
                stack.verify_schema()

    def test_metrics_requires_nonempty_operator_gauges(self):
        with patch.object(topology, "require_local_docker", return_value={}):
            stack = topology.Stack(Path("/tmp"), "candidate", False)
        stack.services = {"api": "owned"}
        stack.execute = Mock(
            return_value="""threatlens_credentials{deployment="capacity",kind="api_token",state="expiring"} 4
threatlens_redis_queue_depth{deployment="capacity",queue="ai"} 1
threatlens_work_pending{deployment="capacity",kind="ai"} 0
threatlens_work_oldest_seconds{deployment="capacity",kind="ai"} 0
threatlens_runtime_observed_seconds{deployment="capacity"} 1700000000
"""
        )
        self.assertEqual(stack.metrics()["credentials"], 1)
        stack.execute.return_value = stack.execute.return_value.splitlines()[0]
        with self.assertRaises(topology.QualificationFailure):
            stack.metrics()

    def test_failure_after_start_always_cleans_and_does_not_log_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "evidence.json"
            args = ["--tag", "candidate", "--items", "100000", "--output", str(output)]
            stack = Mock(project="owned", owner="run")
            stack.prepare.return_value = {}
            stack.verify_schema.return_value = {}
            stack.python.side_effect = RuntimeError("secret-in-subprocess")
            with patch.object(workload, "Stack", return_value=stack), redirect_stdout(io.StringIO()) as log:
                self.assertEqual(workload.main(args), 1)
                with self.assertRaises(FileExistsError):
                    workload.main(args)
            stack.close.assert_called_once()
            self.assertNotIn("secret", log.getvalue() + output.read_text())
            report = json.loads(output.read_text())
            self.assertEqual(
                (report["status"], report["phase"], report["cleanup"]), ("failed", "seed", "verified")
            )

    def test_interruption_still_verifies_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "evidence.json"
            stack = Mock(project="owned", owner="run")
            with (
                patch.object(workload, "Stack", return_value=stack),
                patch.object(workload, "run", side_effect=KeyboardInterrupt),
                redirect_stdout(io.StringIO()),
            ):
                result = workload.main(["--tag", "candidate", "--items", "100000", "--output", str(path)])
            self.assertEqual(result, 1)
            self.assertEqual(json.loads(path.read_text())["cleanup"], "verified")
            stack.close.assert_called_once()

    def test_failure_to_clean_cannot_be_a_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "evidence.json"
            stack = Mock(project="owned", owner="run")
            stack.close.side_effect = RuntimeError("secret")
            with (
                patch.object(workload, "Stack", return_value=stack),
                patch.object(workload, "run"),
                redirect_stdout(io.StringIO()),
            ):
                result = workload.main(["--tag", "candidate", "--items", "200000", "--output", str(path)])
            self.assertEqual(result, 1)
            self.assertEqual(json.loads(path.read_text())["cleanup"], "failed")

    def test_size_duration_rate_and_tag_are_bounded(self):
        common = ["--tag", "candidate", "--items", "100000", "--output", "new"]
        for invalid in (
            ["--tag", "../outside"],
            ["--items", "1000"],
            ["--smoke"],
            ["--seconds", "600"],
            ["--rate", "21"],
            ["--readers", "0"],
        ):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                workload.arguments(common + invalid)
        self.assertFalse(workload.arguments(common + ["--items", "200000"]).smoke)


class ObservationTests(unittest.TestCase):
    def test_health_checks_oom_events_restarts_and_docker_limits(self):
        sample = {
            "status": "running",
            "exit": 0,
            "health": "healthy",
            "restarts": 0,
            "oom": False,
            "memory_limit": 4096,
            "cpus": 1,
            "pid_limit": 32,
            "memory": {"events": {"oom": 0, "oom_kill": 0}},
        }
        workload.verify_health({"api": sample})
        for change in (
            {"restarts": 1},
            {"oom": True},
            {"health": "starting"},
            {"cpus": 0},
            {"memory": {"events": {"oom": 1, "oom_kill": 0}}},
        ):
            with self.assertRaises(topology.QualificationFailure):
                workload.verify_health({"api": {**sample, **change}})

    def test_counts_require_completed_workers_and_two_private_provider_calls(self):
        stack = Mock()
        stack.python.side_effect = [{"ingested": 4, "articles": 4, "processed": 4, "errors": 0}, {}]
        with (
            patch.object(workload, "api", return_value={"status": "ready"}),
            self.assertRaisesRegex(topology.QualificationFailure, "provider calls"),
        ):
            workload.settled(stack, {}, [("token", uuid.uuid4())], {})

    def test_hidden_source_and_out_of_bounds_totals_fail(self):
        seed = {"hidden_feed": "forbidden", "item_id": str(uuid.uuid4()), "visible": 10, "live_ids": ["feed"]}
        for value in (
            {"totals": {"items_total": 10}, "feed_breakdown": [{"feed_id": "forbidden"}]},
            {"totals": {"items_total": 15}},
        ):
            with (
                patch.object(workload, "api", return_value=value),
                self.assertRaises(topology.QualificationFailure),
            ):
                workload.read(Mock(), seed, "token", "overview")

    def test_latency_uses_nearest_rank_and_keeps_empty_samples_distinct(self):
        self.assertEqual(workload.summarize([]), {"samples": 0})
        self.assertEqual(
            workload.summarize(range(1, 21)), {"samples": 20, "p50": 10, "p95": 19, "p99": 20, "max": 20}
        )

    def test_http_errors_and_dropped_reads_are_failed_observations(self):
        options = workload.arguments(
            [
                "--tag",
                "candidate",
                "--items",
                "1000",
                "--seconds",
                "5",
                "--rate",
                "2",
                "--readers",
                "16",
                "--smoke",
                "--output",
                "new",
            ]
        )
        seed = {"tokens": ["admin", "analyst"], "live_ids": ["feed"]}
        for lateness in (0, 10):
            report = {}
            with (
                patch.object(workload, "produce", return_value=(("analyst", uuid.uuid4()), {})),
                patch.object(workload, "settled"),
                patch.object(workload, "timed_read", return_value=(1, 3, "HTTP 503")),
                patch.object(workload.time, "sleep"),
                patch.object(workload.time, "monotonic", side_effect=[0] + [lateness] * 21 + [12]),
                self.assertRaisesRegex(topology.QualificationFailure, "unsuccessful"),
            ):
                workload.exercise(Mock(), seed, options, report)
            self.assertEqual(report["scheduled_reads"], 10)
            self.assertEqual(report["successful_reads"], 0)
            self.assertEqual(sum(report["read_errors"].values()) + sum(report["dropped_reads"].values()), 10)
            self.assertTrue(report["dropped_reads"] if lateness else report["read_errors"])

    def test_no_redirects_to_other_destinations(self):
        self.assertIsNone(
            workload.NoRedirect().redirect_request(None, None, None, None, None, "https://outside.test")
        )


if __name__ == "__main__":
    unittest.main()
