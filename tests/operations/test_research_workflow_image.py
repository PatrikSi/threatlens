"""An exact-image research gate must refuse stale source and checkout overlays."""

import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "verify_research_workflow", ROOT / "scripts/verify_research_workflow.py"
)
workflow = importlib.util.module_from_spec(spec)
with patch.object(sys, "path", [str(ROOT / "scripts"), *sys.path]):
    spec.loader.exec_module(workflow)


def source_tree(root):
    for name in (
        "app/api.py",
        "alembic/migration.py",
        "scripts/start-api.sh",
        "compliance/LICENSE",
    ):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("current source: " + name)
    for name in ("alembic.ini", "requirements.txt", "requirements-lock.txt"):
        (root / name).write_text("current configuration: " + name)


class ResearchWorkflowImageTests(unittest.TestCase):
    def test_cleanup_failure_cannot_leave_a_passed_summary_or_mask_the_original_failure(
        self,
    ):
        for primary_error in (None, ValueError("original scenario failure")):
            with (
                self.subTest(primary_error=primary_error),
                tempfile.TemporaryDirectory() as directory,
            ):
                smoke = workflow.Smoke.__new__(workflow.Smoke)
                smoke.args = SimpleNamespace(evidence_dir=directory)
                smoke.summary = {"status": "running"}
                cleanup_error = RuntimeError("owned fixture cleanup failed")
                cleanup_context = {
                    "status": "failed",
                    "ownership_label": "test-owned",
                    "failures": ["container-removal"],
                }

                def exercise():
                    if primary_error is not None:
                        raise primary_error
                    smoke.summary["status"] = "passed"

                def cleanup():
                    smoke.summary["cleanup"] = cleanup_context
                    raise cleanup_error

                smoke._verify, smoke.cleanup = exercise, cleanup
                expected_error = primary_error or cleanup_error
                with self.assertRaises(type(expected_error)) as caught:
                    smoke.verify()
                self.assertIs(caught.exception, expected_error)
                saved = json.loads(
                    (Path(directory) / "research-smoke-summary.json").read_text()
                )
                self.assertEqual(saved["status"], "failed")
                self.assertEqual(saved["error_type"], type(expected_error).__name__)
                self.assertEqual(saved["error"], str(expected_error))
                self.assertEqual(saved["cleanup"], cleanup_context)
                if primary_error is not None:
                    self.assertIn(str(cleanup_error), primary_error.__notes__)

    def test_source_and_locked_dependency_changes_invalidate_the_fingerprint(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_tree(root)
            original = workflow.artifact_source_fingerprint(root)
            (root / "app/__pycache__").mkdir()
            (root / "app/__pycache__/api.pyc").write_bytes(b"bytecode")
            (root / "app/.env").symlink_to(root / "unavailable-secret")
            self.assertEqual(workflow.artifact_source_fingerprint(root), original)
            (root / "app/api.py").write_text("changed application")
            changed = workflow.artifact_source_fingerprint(root)
            self.assertNotEqual(changed["sha256"], original["sha256"])
            (root / "requirements-lock.txt").write_text("changed lock")
            self.assertNotEqual(
                workflow.artifact_source_fingerprint(root)["sha256"], changed["sha256"]
            )

    def test_missing_runtime_input_and_source_symlinks_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_tree(root)
            (root / "requirements-lock.txt").unlink()
            with self.assertRaisesRegex(RuntimeError, "requirements-lock"):
                workflow.artifact_source_fingerprint(root)
            (root / "requirements-lock.txt").write_text("restored lock")
            (root / "app/linked.py").symlink_to(root / "alembic.ini")
            with self.assertRaisesRegex(RuntimeError, "symlinks"):
                workflow.artifact_source_fingerprint(root)

    def test_matching_version_does_not_allow_stale_source_or_incomplete_fingerprint(
        self,
    ):
        source = {"sha256": "a" * 64, "files": 100}
        expected = dict(
            expected_version="2.2.0", expected_source=source, version_label="2.2.0"
        )
        workflow.verify_image_artifact(
            **expected, actual={"version": "2.2.0", "source": source}
        )
        for actual in (
            {"version": "2.1.0", "source": source},
            {"version": "2.2.0", "source": {"sha256": "b" * 64, "files": 100}},
            {"version": "2.2.0", "source": {"sha256": "a" * 64}},
        ):
            with self.subTest(actual=actual), self.assertRaises(RuntimeError):
                workflow.verify_image_artifact(**expected, actual=actual)
        with self.assertRaisesRegex(RuntimeError, "version"):
            workflow.verify_image_artifact(
                **{**expected, "version_label": "2.1.0"},
                actual={"version": "2.2.0", "source": source},
            )

    def test_image_mode_requires_explicit_expected_version_before_docker_access(self):
        with (
            patch.object(sys, "argv", ["verify_research_workflow", "--image-source"]),
            patch.object(workflow.signal, "signal"),
            patch.object(workflow, "Smoke") as smoke,
            patch.object(sys, "stderr", io.StringIO()),
            self.assertRaises(SystemExit) as error,
        ):
            workflow.main()
        self.assertEqual(error.exception.code, 2)
        smoke.assert_not_called()

    def test_expected_version_must_match_checkout_before_the_image_probe(self):
        smoke = workflow.Smoke.__new__(workflow.Smoke)
        smoke.args = SimpleNamespace(expected_version="2.1.0")
        smoke.docker = Mock()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "VERSION").write_text("2.2.0")
            with self.assertRaisesRegex(RuntimeError, "repository VERSION"):
                smoke.verify_baked_artifact(root=root, scratch=root)
        smoke.docker.assert_not_called()

    def test_image_mode_pins_image_identity_and_refuses_application_overlays(self):
        for destination, rejected in (
            ("/app/app", True),
            ("/app", True),
            ("/app/.env", False),
        ):
            with self.subTest(destination=destination):
                smoke = workflow.Smoke.__new__(workflow.Smoke)
                smoke.args = SimpleNamespace(image_source=True)
                smoke.prefix, smoke.suffix, smoke.containers = "owned", "unique", []
                smoke.summary = {"images": {"owned:tag": "sha256:immutable"}}
                smoke.docker = Mock(
                    side_effect=["created", json.dumps([{"Destination": destination}])]
                )
                if rejected:
                    with self.assertRaisesRegex(RuntimeError, "overlay"):
                        smoke.start("api", "owned:tag", [], "python")
                else:
                    self.assertEqual(
                        smoke.start("api", "owned:tag", [], "python"), "owned-api"
                    )
                self.assertIn("sha256:immutable", smoke.docker.call_args_list[0].args)
                self.assertNotIn("owned:tag", smoke.docker.call_args_list[0].args)


if __name__ == "__main__":
    unittest.main()
