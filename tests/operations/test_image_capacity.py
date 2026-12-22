"""Network-free checks for disposable image qualification."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import time
import unittest
import uuid
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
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
        raw = Path(__file__).with_name("runtime_metrics_sample.prom").read_text()
        raw = raw.replace("1777777777", str(int(time.time())))
        stack.execute = Mock(return_value=raw.replace("site-a", "capacity"))
        self.assertEqual(stack.metrics()["credentials"], 50)
        self.assertEqual(sum(stack.metrics().values()), 69)
        stack.execute.return_value = stack.execute.return_value.splitlines()[0]
        with self.assertRaises(topology.QualificationFailure):
            stack.metrics()

    def test_explicit_analyze_uses_only_the_verified_container_and_owned_relations(self):
        args = ["--tag", "candidate", "--items", "100000", "--output", "new"]
        self.assertFalse(workload.arguments(args).analyze)
        self.assertTrue(workload.arguments(args + ["--analyze"]).analyze)
        with patch.object(topology, "require_local_docker", return_value={}):
            stack = topology.Stack(Path("/tmp"), "candidate", False)
        stack.services = {"db": "owned-database"}
        stack.execute = Mock(return_value="6")
        stack.analyze_corpus()
        command = stack.execute.call_args.args
        self.assertEqual(command[:4], ("docker", "exec", "owned-database", "psql"))
        self.assertIn("threatlens_migration", command)
        self.assertIn("relowner = current_user::regrole", command[-1])
        stack.execute.return_value = "5"
        with self.assertRaises(topology.QualificationFailure):
            stack.analyze_corpus()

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
            ["--database-profile", "unlimited"],
        ):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                workload.arguments(common + invalid)
        self.assertFalse(workload.arguments(common + ["--items", "200000"]).smoke)

    def test_database_profiles_require_the_selected_docker_limits(self):
        with patch.object(topology, "require_local_docker", side_effect=dict):
            default = topology.Stack(Path("/tmp"), "candidate", False)
            large = topology.Stack(Path("/tmp"), "candidate", False, "large")
        self.assertEqual(default.env, {})
        self.assertEqual(large.env, {"DB_CPUS": "4", "DB_MEMORY": "4g"})
        for stack, quota in ((default, 2), (large, 4)):
            sample = {"cpus": quota, "memory_limit": quota * 1024**3}
            stack.verify_database(sample)
            for key in sample:
                with self.assertRaises(topology.QualificationFailure):
                    stack.verify_database({**sample, key: 1})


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
        stack.python.side_effect = [{"feed": workload.FEED_EXPECTED}, {}]
        with (
            patch.object(workload, "api", return_value={"status": "ready"}),
            self.assertRaisesRegex(topology.QualificationFailure, "provider calls"),
        ):
            workload.settled(
                stack, {"live_ids": ["feed"]}, [("token", uuid.uuid4())], {}, workload.time.monotonic()
            )

    def test_graph_requires_exact_visible_items_and_edges_with_correct_sources(self):
        names = {str(uuid.uuid4()): f"Retained {i}" for i in range(17)}
        root = next(iter(names))
        seed = {"hidden_feed": "forbidden", "item_id": root, "ioc_id": "shared", "graph": names}
        payload = {
            "root_item_id": root,
            "focus_node_id": "item:" + root,
            "nodes": [{"id": "ioc:shared", "type": "domain"}],
            "edges": [],
        }
        for key, name in names.items():
            node_id = "item:" + key
            payload["nodes"].append(
                {
                    "id": node_id,
                    "type": "item",
                    "metadata": {"item_id": key, "feed_name": name, "is_root": key == root},
                }
            )
            payload["edges"].append(
                {"source": node_id, "target": "ioc:shared", "relation": "mentions"}
                if key == root
                else {"source": "ioc:shared", "target": node_id, "relation": "observed_in"}
            )
        with patch.object(workload, "api", return_value=payload):
            workload.read(Mock(), seed, "token", "graph")
        for defect in ("duplicate", "hidden_name", "hidden_id", "wrong_root", "broken_edge"):
            result = deepcopy(payload)
            if defect == "duplicate":
                result["nodes"][-1] = result["nodes"][-2]
            elif defect == "hidden_name":
                result["nodes"][-1]["metadata"]["feed_name"] = "Retained 18"
            elif defect == "hidden_id":
                result["nodes"][-1]["id"] = "item:" + str(uuid.uuid4())
            elif defect == "wrong_root":
                result["nodes"][1]["metadata"]["is_root"] = False
            else:
                result["edges"][-1] = result["edges"][-2]
            with (
                self.subTest(defect=defect),
                patch.object(workload, "api", return_value=result),
                self.assertRaises(topology.QualificationFailure),
            ):
                workload.read(Mock(), seed, "token", "graph")

    def test_one_slow_feed_cannot_be_hidden_by_another_feed(self):
        stack = Mock()
        stack.python.return_value = {
            key: {"ingested": n, "articles": n, "processed": n, "errors": 0}
            for key, n in zip(["one", "two", "three"], [5, 3, 4], strict=True)
        }
        runs = [("token", uuid.uuid4()) for _ in range(3)]
        report = {}
        with (
            patch.object(workload, "api", return_value={"status": "ready"}),
            patch.object(workload.time, "monotonic", side_effect=[119] * 6 + [120]),
            patch.object(workload.time, "sleep") as sleep,
            self.assertRaisesRegex(topology.QualificationFailure, "deadline"),
        ):
            workload.settled(stack, {"live_ids": ["one", "two", "three"]}, runs, report, 0)
        sleep.assert_called_once_with(1)
        self.assertEqual(report["workers"]["processed"], 12)
        self.assertEqual([row["processed"] for row in report["workers"]["by_batch"]], [5, 3, 4])

    def test_three_batches_may_settle_until_the_original_deadline(self):
        stack = Mock()
        seed = {"live_ids": ["one", "two", "three"], "tokens": ["admin", "token"], "visible": 10}
        runs = [("token", uuid.uuid4()) for _ in range(3)]
        ready = dict.fromkeys(seed["live_ids"], workload.FEED_EXPECTED)
        pending = {**ready, "three": {**workload.FEED_EXPECTED, "processed": 3}}
        stack.python.side_effect = [pending, ready, {f"capacity-{n}": 2 for n in range(3)}]
        report = {}
        with (
            patch.object(workload, "api", return_value={"status": "ready"}) as api,
            patch.object(workload, "read", return_value={"totals": {"items_total": 22}}),
            patch.object(workload.time, "monotonic", side_effect=[177] * 6 + [179, 179.99]),
            patch.object(workload.time, "sleep"),
        ):
            workload.settled(stack, seed, runs, report, 60)
        self.assertEqual(api.call_count, 3)
        self.assertEqual(api.call_args.kwargs["timeout"], 3)
        self.assertEqual(report["workers"]["settle_seconds"], 119.99)
        self.assertEqual(report["workers"]["provider_calls"], 6)
        self.assertEqual(report["workers"]["research_ready"], 3)
        self.assertEqual(report["visible_after"], 22)

    def test_complete_poll_after_deadline_and_late_drain_both_fail(self):
        stack = Mock()
        stack.python.return_value = {"feed": workload.FEED_EXPECTED}
        with patch.object(workload, "api", return_value={"status": "ready"}):
            for observations in ([179, 179, 181], [181]):
                with (
                    self.subTest(observations=observations),
                    patch.object(workload.time, "monotonic", side_effect=observations),
                    self.assertRaisesRegex(topology.QualificationFailure, "deadline"),
                ):
                    workload.settled(stack, {"live_ids": ["feed"]}, [("token", uuid.uuid4())], {}, 60)
        stack.python.assert_called_once_with("api", workload.OBSERVE, timeout=1)

    def test_late_dispatch_never_submits_catch_up_work(self):
        with (
            patch.object(workload.time, "monotonic", return_value=20.25),
            patch.object(workload, "pulse") as pulse,
            patch.object(workload, "read") as read,
        ):
            run, details = workload.produce(Mock(), {}, 1, 20, 0.25)
            self.assertIsNone(run)
            self.assertEqual(details, {"lag_ms": 250, "error": "Late dispatch"})
            self.assertEqual(
                workload.timed_read(Mock(), {}, "token", "detail", 20, 0.25), (250, 0, "Late dispatch")
            )
        pulse.assert_not_called()
        read.assert_not_called()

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
