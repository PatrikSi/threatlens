"""Contracts for narrow, reproducible infrastructure packaging and release mapping."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]
CONTEXT = ROOT / "docker/infrastructure"


class InfrastructurePackagingTests(unittest.TestCase):
    def setUp(self):
        self.lock = json.loads((CONTEXT / "sources.lock.json").read_text())

    def test_multiplatform_base_and_builder_refs_are_pinned_to_source_lock(self):
        for component in ("postgres",):
            recipe = (ROOT / f"docker/{component}.Dockerfile").read_text()
            images = re.findall(r"^FROM(?: --platform=\S+)? (\S+)", recipe, re.MULTILINE)
            expected = [self.lock["components"][component]["upstream_image"]]
            if component == "postgres":
                expected.insert(0, self.lock["components"][component]["builder"]["image"])
            self.assertEqual(images, expected)
            for image in images:
                self.assertRegex(image, r"@sha256:[a-f0-9]{64}$")
            self.assertNotRegex(recipe, r"(?m)^(ENTRYPOINT|CMD|USER|VOLUME|STOPSIGNAL)\s")

    def test_gosu_keeps_source_identity_and_cross_builds_without_mutating_modules(self):
        recipe = (ROOT / "docker/postgres.Dockerfile").read_text()
        helper = self.lock["components"]["postgres"]["helper"]
        self.assertIn(helper["source_archive_url"], recipe)
        self.assertIn("--checksum=sha256:" + helper["source_archive_sha256"], recipe)
        for contract in ("GOTOOLCHAIN=local", "CGO_ENABLED=0", 'GOARCH="$TARGETARCH"',
                         "go mod verify", "-mod=readonly", "-trimpath", "-buildvcs=false"):
            self.assertIn(contract, recipe)
        self.assertFalse(helper["source_modified"])
        self.assertIn("(devel)", helper["main_module_metadata"])

    def test_upstream_build_recipes_and_license_texts_match_locked_provenance(self):
        for component in ("postgres",):
            provenance = self.lock["components"][component]["upstream_build_source"]
            for source in provenance["files"]:
                data = (CONTEXT / "upstream" / component / source["file"]).read_bytes()
                self.assertEqual(hashlib.sha256(data).hexdigest(), source["sha256"])
        self.assertEqual((CONTEXT / "LICENSE.threatlens.txt").read_bytes(), (ROOT / "LICENSE").read_bytes())
        self.assertEqual(set(self.lock["components"]), {"postgres"})
        self.assertFalse((ROOT / "docker/redis.Dockerfile").exists())
        self.assertFalse(self.lock["publication_obligations"]["legal_clearance"])

    def test_context_is_allowlisted_and_retains_exact_local_recipes(self):
        ignore = (CONTEXT / ".dockerignore").read_text().splitlines()
        self.assertEqual(ignore[0], "*")
        self.assertNotIn("!**", ignore)
        for component in ("postgres",):
            self.assertEqual((CONTEXT / "recipes" / f"{component}.Dockerfile").read_bytes(),
                             (ROOT / "docker" / f"{component}.Dockerfile").read_bytes())
        self.assertFalse(any(path.name.startswith(".env") for path in CONTEXT.rglob("*")))

    def test_upstream_image_updates_require_explicit_major_upgrade_review(self):
        updates = yaml.safe_load((ROOT / ".github/dependabot.yml").read_text())["updates"]
        docker = next(row for row in updates if row["package-ecosystem"] == "docker")
        self.assertIn("/docker", docker["directories"])
        self.assertEqual(docker["schedule"]["interval"], "weekly")
        patterns = {row["dependency-name"]: row["update-types"] for row in docker["ignore"]}
        for component in ("postgres",):
            self.assertIn("version-update:semver-major", patterns["*" + component])
        compatible = docker["groups"]["infrastructure-compatible"]
        self.assertEqual(set(compatible["patterns"]), {"*postgres", "*redis"})
        self.assertEqual(set(compatible["update-types"]), {"minor", "patch"})

    def test_paste_only_redis_generation_rejects_marker_drift_and_restores_source(self):
        spec = importlib.util.spec_from_file_location("redis_compose_sync", ROOT / "scripts/redis/sync-compose-command.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        compose = (ROOT / "docker-compose.yml").read_text()
        source = (ROOT / "scripts/redis/start-redis.sh").read_bytes()
        self.assertEqual(module.synchronized_compose(compose, source), compose)
        changed = compose.replace("appendonly yes", "appendonly no", 1)
        self.assertNotEqual(module.synchronized_compose(changed, source), changed)
        for invalid in (compose.replace(module.BEGIN, ""), compose.replace(module.BEGIN, module.BEGIN * 2)):
            with self.assertRaises(ValueError):
                module.synchronized_compose(invalid, source)

    def test_three_owned_builders_share_release_identity_and_contexts_are_narrow(self):
        compose = yaml.safe_load((ROOT / "docker-compose.build.yml").read_text())
        api_args = compose["services"]["api"]["build"]["args"]
        for service in ("api", "web", "db"):
            args = compose["services"][service]["build"]["args"]
            self.assertEqual({key: args[key] for key in ("APP_VERSION", "BUILD_DATE", "VCS_REF")}, api_args)
        for service, component in (("db", "postgres"),):
            build = compose["services"][service]["build"]
            self.assertEqual((ROOT / build["context"]).resolve(), CONTEXT.resolve())
            self.assertEqual((CONTEXT / build["dockerfile"]).resolve(), ROOT / f"docker/{component}.Dockerfile")
        production = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
        self.assertTrue(all("build" not in service for service in production["services"].values()))
        self.assertNotIn("redis", compose["services"])

    def test_redis_production_integration_uses_private_config_and_environment_health_auth(self):
        service = yaml.safe_load((ROOT / "docker-compose.yml").read_text())["services"]["redis"]
        self.assertEqual(service["command"][:2], ["/bin/sh", "-ec"])
        embedded = service["command"][2].split("# BEGIN generated Redis launcher; do not edit\n", 1)[1].split("# END generated Redis launcher", 1)[0]
        self.assertEqual(embedded.replace("$$", "$"), (ROOT / "scripts/redis/start-redis.sh").read_text())
        self.assertIn("REDISCLI_AUTH=", service["healthcheck"]["test"][-1])
        self.assertNotIn(" -a ", service["healthcheck"]["test"][-1])
        self.assertTrue(any("/tmp:" in mount for mount in service["tmpfs"]))
        wrapper = (ROOT / "scripts/redis/start-redis.sh").read_text()
        for contract in ("umask 077", "mktemp /tmp/", "chmod 0600", "chown redis:redis",
                         "appendonly yes", "requirepass", "exec /usr/local/bin/docker-entrypoint.sh redis-server"):
            self.assertIn(contract, wrapper)

    def test_version_helper_updates_three_owned_images_and_recipe_copy(self):
        original_version = (ROOT / "VERSION").read_bytes()
        with tempfile.TemporaryDirectory(prefix="threatlens-version-contract-") as temporary:
            root = Path(temporary)
            paths = ["scripts/set-version.sh", "VERSION", "web/package.json", "web/package-lock.json",
                     "backend/app/version.py", "docker-compose.build.yml", "backend/compliance/recipes/backend.Dockerfile"]
            paths += [f"docker/{component}.Dockerfile" for component in ("backend", "web", "postgres")]
            paths += [f"docker/infrastructure/recipes/{component}.Dockerfile" for component in ("postgres",)]
            for relative in paths:
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / relative, target)
            subprocess.run(["git", "init", "--quiet", str(root)], check=True, capture_output=True)
            subprocess.run(["bash", str(root / "scripts/set-version.sh"), "2.99.1"], cwd=root,
                           check=True, capture_output=True)
            self.assertEqual((root / "VERSION").read_text().strip(), "2.99.1")
            for component in ("backend", "web", "postgres"):
                self.assertIn("ARG APP_VERSION=2.99.1", (root / f"docker/{component}.Dockerfile").read_text())
            for component in ("postgres",):
                self.assertEqual((root / f"docker/{component}.Dockerfile").read_bytes(),
                                 (root / f"docker/infrastructure/recipes/{component}.Dockerfile").read_bytes())
            self.assertEqual((root / "docker/backend.Dockerfile").read_bytes(),
                             (root / "backend/compliance/recipes/backend.Dockerfile").read_bytes())
        self.assertEqual((ROOT / "VERSION").read_bytes(), original_version)


if __name__ == "__main__":
    unittest.main()
