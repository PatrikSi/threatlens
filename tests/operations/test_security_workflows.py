"""Cross-file controls for the four-family release and recurring evidence chain."""
from __future__ import annotations

import itertools
import sys
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from security.image_registry import COMPONENTS

ROOT = Path(__file__).resolve().parents[2]


def workflow(name):
    return yaml.safe_load((ROOT / ".github/workflows" / name).read_text())


class SecurityWorkflowTests(unittest.TestCase):
    def test_release_controls_enforce_the_project_complexity_and_style_configuration(self):
        steps = workflow("security-assurance.yml")["jobs"]["evidence-tools"]["steps"]
        lint = next(step for step in steps if "-m ruff check" in step.get("run", ""))
        self.assertIn("--config backend/pyproject.toml", lint["run"])
        for path in ("scripts/security", "tests/operations/test_security_*.py",
                     "scripts/export_infrastructure_materials.py", "scripts/package_infrastructure_materials.py",
                     "scripts/verify_infrastructure_images.py", "scripts/verify_infrastructure_artifacts.py"):
            self.assertIn(path, lint["run"])
        self.assertTrue(any("('pip', 'ruff')" in step.get("run", "")
                            and "backend/requirements-dev.txt" in step["run"] for step in steps))

    def test_every_first_party_family_has_both_qualified_platform_builds(self):
        build = workflow("publish-images.yml")["jobs"]["build"]
        rows = build["strategy"]["matrix"]["include"]
        self.assertEqual({(row["name"], row["platform"]) for row in rows},
                         set(itertools.product(COMPONENTS, ("linux/amd64", "linux/arm64"))))
        self.assertEqual(len(rows), 8)
        self.assertFalse(build["strategy"]["fail-fast"])
        steps = build["steps"]
        raw = next(step for step in steps if step.get("id") == "full_inventory")
        self.assertIn("capture_image_evidence.py", raw["run"])
        self.assertEqual(raw["env"]["EXACT_IMAGE"], "${{ env.REGISTRY_IMAGE }}@${{ steps.build.outputs.digest }}")
        self.assertIn("!cancelled()", raw["if"])
        self.assertIn("REGISTRY_USERNAME", raw["env"])
        blocker = next(step for step in steps if step.get("name") == "Scan exact platform digest")
        self.assertEqual(blocker["with"]["exit-code"], "1")
        self.assertTrue(blocker["with"]["ignore-unfixed"])
        self.assertEqual(blocker["with"]["severity"], "HIGH,CRITICAL")
        retained = next(step for step in steps if step.get("name") == "Retain every platform scan and SPDX inventory")
        self.assertEqual(retained["if"], "always()")

    def test_published_stack_pins_all_roles_to_the_four_exact_platform_subjects(self):
        smoke = workflow("publish-images.yml")["jobs"]["smoke"]
        command = next(step["run"] for step in smoke["steps"] if 'release-images.yml" <<EOF' in step.get("run", ""))
        services = yaml.safe_load(command.split('release-images.yml" <<EOF\n', 1)[1].split('\nEOF', 1)[0])["services"]
        production = yaml.safe_load((ROOT / "docker-compose.yml").read_text())["services"]
        self.assertEqual(set(services), set(production))
        for service, config in services.items():
            component = {"web": "web", "db": "postgres", "redis": "redis"}.get(service, "backend")
            self.assertEqual(config["image"], "${" + component + "_ref}")
            self.assertEqual(config["platform"], "${{ matrix.platform }}")
        self.assertTrue(any("verify_infrastructure_images.py" in step.get("run", "")
                            and "--expected-revision" in step["run"] for step in smoke["steps"]))

    def test_local_and_published_smoke_execute_infrastructure_on_requested_architecture(self):
        source = (ROOT / ".github/workflows/quality-gates.yml").read_text()
        self.assertNotIn('for name in service_names if name not in {"db", "redis"}', source)
        self.assertIn("Capture and gate all four actual local image inventories", source)
        for name, job in (("quality-gates.yml", "container-smoke"), ("publish-images.yml", "smoke")):
            steps = workflow(name)["jobs"][job]["steps"]
            helper = next(step for step in steps if "verify_infrastructure_images.py" in step.get("run", ""))
            self.assertIn("--upstream-postgres-image", helper["run"])
            self.assertIn("--upstream-redis-image", helper["run"])
            self.assertIn("--expected-revision", helper["run"])
            self.assertFalse(any("setup-qemu-action@" in step.get("uses", "") for step in steps))
            self.assertTrue(any("write_execution_context.py" in step.get("run", "") for step in steps))

    def test_runtime_smoke_matrices_require_native_hosts_for_both_architectures(self):
        for name, job, architecture_key in (("quality-gates.yml", "container-smoke", "arch"),
                                            ("publish-images.yml", "smoke", "platform")):
            with self.subTest(workflow=name):
                smoke = workflow(name)["jobs"][job]
                self.assertEqual(smoke["runs-on"], "${{ matrix.runner }}")
                rows = smoke["strategy"]["matrix"]["include"]
                expected = {"amd64": "ubuntu-latest", "arm64": "ubuntu-24.04-arm"}
                self.assertEqual(len(rows), len(expected))
                self.assertEqual({row[architecture_key].removeprefix("linux/"): row["runner"]
                                  for row in rows}, expected)
                commands = "\n".join(step.get("run", "") for step in smoke["steps"])
                self.assertNotIn("ignore-warnings", commands)
                self.assertNotIn("ARM64-COW-BUG", commands)

    def test_recurring_matrix_covers_four_families_and_reusable_calls_test_the_tools(self):
        jobs = workflow("security-assurance.yml")["jobs"]
        self.assertEqual(set(jobs["image-inventory"]["strategy"]["matrix"]["image"]), set(COMPONENTS))
        self.assertEqual(set(jobs["image-inventory"]["strategy"]["matrix"]["arch"]), {"amd64", "arm64"})
        self.assertNotIn("if", jobs["evidence-tools"])
        self.assertTrue(any("test_security_*.py" in step.get("run", "") for step in jobs["evidence-tools"]["steps"]))
        steps = jobs["image-inventory"]["steps"]
        capture = next(step for step in steps if "capture_image_evidence.py" in step.get("run", ""))
        self.assertIn('--image "$EXACT_IMAGE" --platform "linux/$IMAGE_ARCH"', capture["run"])
        self.assertFalse(any(key.startswith("TRIVY_") for key in capture["env"]))
        self.assertTrue(any(step.get("uses", "").startswith("aquasecurity/setup-trivy@") for step in steps))

    def test_promotion_revalidates_all_evidence_and_retains_failed_rollback_records(self):
        steps = workflow("publish-images.yml")["jobs"]["promote"]["steps"]
        helper = next(step for step in steps if step.get("id") == "promote")
        self.assertIn("promote_images.py", helper["run"])
        self.assertIn("--evidence image-security", helper["run"])
        self.assertTrue(any(step.get("with", {}).get("pattern") == "image-security-*" for step in steps))
        retained = next(step for step in steps if step.get("name") == "Retain promotion and verified rollback evidence")
        self.assertEqual(retained["if"], "always()")
        self.assertTrue(any("release-set.json" in step.get("with", {}).get("path", "") for step in steps))

    def test_remote_recovery_snapshot_is_an_acknowledged_prerequisite_to_registry_mutation(self):
        steps = workflow("publish-images.yml")["jobs"]["promote"]["steps"]
        prepare = next(step for step in steps if "--prepare-only" in step.get("run", ""))
        retained = next(step for step in steps if step.get("id") == "recovery_snapshot")
        mutate = next(step for step in steps if step.get("id") == "promote")
        self.assertLess(steps.index(prepare), steps.index(retained))
        self.assertLess(steps.index(retained), steps.index(mutate))
        self.assertNotIn("if", mutate)  # Normal success dependency includes acknowledged artifact upload.
        self.assertTrue(retained["uses"].startswith("actions/upload-artifact@"))
        self.assertEqual(retained["with"]["if-no-files-found"], "error")
        self.assertEqual(retained["with"]["path"], "promoted-digests/recovery-plan.json")
        self.assertIn("--plan promoted-digests/recovery-plan.json", mutate["run"])
        self.assertIn("--recovery-artifact-id '${{ steps.recovery_snapshot.outputs.artifact-id }}'", mutate["run"])

    def test_external_distribution_is_blocked_before_push_without_gating_local_quality(self):
        publish = workflow("publish-images.yml")["jobs"]
        self.assertIn("distribution-readiness", publish["build"]["needs"])
        gate = publish["distribution-readiness"]
        self.assertTrue(any("check_distribution_readiness.py" in step.get("run", "") for step in gate["steps"]))
        self.assertNotIn("distribution-readiness", workflow("quality-gates.yml")["jobs"])
        self.assertNotIn("distribution-readiness", workflow("security-assurance.yml")["jobs"])
        release_steps = publish["release"]["steps"]
        self.assertTrue(any("package_infrastructure_materials.py" in step.get("run", "") for step in release_steps))
        self.assertTrue(any("gh release upload" in step.get("run", "") for step in release_steps))


if __name__ == "__main__":
    unittest.main()
