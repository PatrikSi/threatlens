"""Deployment and disposable QA must select the same supported patch families."""

from __future__ import annotations

import ast
import json
import re
import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]


def _literal_images(relative: str) -> set[str]:
    tree = ast.parse((ROOT / relative).read_text())
    return {node.value for node in ast.walk(tree) if isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and re.fullmatch(r"(?:postgres|redis):[a-zA-Z0-9][a-zA-Z0-9_.-]*", node.value)}


class InfrastructureImageDefaultsTests(unittest.TestCase):
    def setUp(self):
        compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
        lock = json.loads((ROOT / "docker/infrastructure/sources.lock.json").read_text())
        self.postgres = "postgres:" + lock["components"]["postgres"]["server_version"]
        self.redis = "redis:" + lock["components"]["redis"]["server_version"] + "-alpine"
        self.production_images = {"postgres": compose["services"]["db"]["image"],
                                  "redis": compose["services"]["redis"]["image"]}
        self.expected = {self.postgres, self.redis}

    def test_deployment_uses_explicit_supported_patch_and_distribution_families(self):
        self.assertRegex(self.postgres, r"^postgres:16\.\d+$")
        self.assertRegex(self.redis, r"^redis:7\.4\.\d+-alpine$")
        self.assertNotIn("alpine", self.postgres)
        for component, image in self.production_images.items():
            self.assertEqual(image, "ghcr.io/patriksi/threatlens-" + component
                             + ":${THREATLENS_IMAGE_TAG:-latest}")

    def test_backend_browser_and_capacity_defaults_match_deployment(self):
        # The frozen retained-topology comparison harness is intentionally outside
        # this contract: historical evidence must retain its captured inputs.
        for path in ("backend/tests/conftest.py", "backend/tests/capacity/docker_services.py",
                     "web/browser/server/run.py"):
            with self.subTest(path=path):
                self.assertEqual(_literal_images(path), self.expected)

    def test_actual_image_smoke_cli_defaults_match_deployment(self):
        for path in ("scripts/verify_mcp_proxy.py", "scripts/verify_research_workflow.py"):
            tree = ast.parse((ROOT / path).read_text())
            defaults = {}
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                    continue
                if node.func.attr != "add_argument" or not node.args:
                    continue
                option = node.args[0]
                if isinstance(option, ast.Constant) and option.value in {"--postgres-image", "--redis-image"}:
                    defaults[option.value] = next(ast.literal_eval(k.value) for k in node.keywords if k.arg == "default")
            with self.subTest(path=path):
                self.assertEqual(defaults, {"--postgres-image": self.postgres, "--redis-image": self.redis})

    def test_ci_service_images_and_explicit_smoke_arguments_match_deployment(self):
        source = (ROOT / ".github/workflows/quality-gates.yml").read_text()
        workflow = yaml.safe_load(source)
        found = set()
        for job in workflow["jobs"].values():
            for service in job.get("services", {}).values():
                image = service.get("image", "")
                if image.startswith(("postgres:", "redis:")):
                    found.add(image)
        self.assertEqual(found, self.expected)
        # Built-image gates use their explicitly selected first-party images;
        # functional gates can still use the vanilla server defaults.
        for option, vanilla, built in (("postgres", self.postgres, "threatlens-postgres:dev"),
                                        ("redis", self.redis, "threatlens-redis:dev")):
            self.assertEqual(set(re.findall(r"--" + option + r"-image\s+(\S+)", source)) - {vanilla, built}, set())

    def test_disposable_recovery_stack_matches_deployment_images(self):
        recovery = yaml.safe_load((ROOT / "tests/recovery/docker-compose.e2e.yml").read_text())
        found = {value["image"] for value in recovery["services"].values()
                 if value.get("image", "").startswith(("postgres:", "redis:"))}
        self.assertEqual(found, self.expected)

    def test_compose_update_automation_keeps_major_migrations_explicit(self):
        updates = yaml.safe_load((ROOT / ".github/dependabot.yml").read_text())["updates"]
        self.assertTrue(any(row["package-ecosystem"] == "docker" for row in updates))
        compose = next(row for row in updates if row["package-ecosystem"] == "docker-compose")
        self.assertEqual(compose["directory"], "/")
        self.assertEqual(compose["schedule"]["interval"], "weekly")
        ignores = {row["dependency-name"]: row["update-types"] for row in compose["ignore"]}
        for name in ("postgres", "redis"):
            self.assertIn("version-update:semver-major", ignores[name])
        group = compose["groups"]["infrastructure-compatible"]
        self.assertEqual(set(group["patterns"]), {"postgres", "redis"})
        self.assertEqual(set(group["update-types"]), {"minor", "patch"})


if __name__ == "__main__":
    unittest.main()
