"""Stopped package capture fences image identities, public output and owned cleanup."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/distribution"))
import capture_runtime_inventories as capture

REVISION = "a" * 40
IMAGE_IDS = {"backend": "sha256:" + "b" * 64, "web": "sha256:" + "c" * 64}
PRIVATE = "synthetic-private-diagnostic-and-environment"


class DockerModel:
    def __init__(self, architecture="amd64"):
        self.architecture, self.commands, self.containers = architecture, [], {}
        self.image_change = self.container_change = self.copy_change = None
        self.fail_at = self.remove_failure = None
        self.timeout_create = self.short_ids = self.foreign_cleanup = False
        self.malformed_cleanup_name = False

    def run(self, command, **kwargs):
        self.commands.append(command)
        args, stdout = command[1:], ""
        if args[:2] == ["image", "inspect"]:
            component = "backend" if "backend" in args[-1] else "web"
            row = {"Id": IMAGE_IDS[component], "Os": "linux", "Architecture": self.architecture,
                   "Config": {"Env": [PRIVATE], "Labels": {
                       capture.PREFIX + "title": capture.COMPONENTS[component][0],
                       capture.PREFIX + "version": "2.3.0", capture.PREFIX + "revision": REVISION,
                       "private-arbitrary-label": PRIVATE}}}
            if component == "backend" and self.image_change:
                field, value = self.image_change
                if field.startswith(capture.PREFIX):
                    row["Config"]["Labels"][field] = value
                else:
                    row[field] = value
            stdout = json.dumps([row])
        elif args[0] == "create":
            component = next(key for key, value in IMAGE_IDS.items() if value == args[-1])
            name, owner = args[args.index("--name") + 1], args[args.index("--label") + 1].split("=", 1)[1]
            identity = ("d" if component == "backend" else "e") * 64
            self.containers[identity] = {"Id": identity, "Name": "/" + name, "Image": args[-1],
                "State": {"Running": False, "Status": "created"},
                "Config": {"Env": [PRIVATE], "Labels": {capture.LABEL: owner}}}
            if component == "backend" and self.timeout_create:
                raise subprocess.TimeoutExpired(command, 60, output=PRIVATE)
            stdout = identity
        elif args[:2] == ["container", "inspect"]:
            row = next(copy.deepcopy(row) for identity, row in self.containers.items()
                       if args[-1] in (identity, row["Name"].removeprefix("/")))
            if args[-1].endswith("-backend") and self.container_change:
                row.update(self.container_change)
            if self.foreign_cleanup and len(args[-1]) == 64:
                row["Config"]["Labels"][capture.LABEL] = "foreign"
            if self.malformed_cleanup_name and args[-1] == "d" * 64:
                row["Name"] = None
            stdout = json.dumps([row])
        elif args[0] == "cp":
            component = "backend" if "-backend:" in args[-2] else "web"
            assert args[1] == "-L"
            assert args[-2].endswith(":" + capture.COMPONENTS[component][1])
            if component == "backend" and self.fail_at == "cp":
                return subprocess.CompletedProcess(command, 1, PRIVATE, PRIVATE)
            path = Path(args[-1])
            if component == "backend" and self.copy_change == "symlink":
                path.symlink_to(path.parent / "image.json")
            elif component == "backend" and self.copy_change == "directory":
                path.mkdir()
                (path / "unrelated").write_text(PRIVATE)
            elif component == "backend" and self.copy_change == "fifo":
                os.mkfifo(path)
            else:
                path.write_bytes(b"" if component == "backend" and self.copy_change == "empty"
                                 else (component + " public package metadata\n").encode())
        elif args[0] == "ps":
            assert "--no-trunc" in args
            stdout = "\n".join(identity[:12] if self.short_ids else identity for identity in self.containers)
        elif args[0] == "rm":
            assert "--force" in args and "--volumes" in args
            if args[-1].startswith("d") and self.remove_failure:
                return subprocess.CompletedProcess(command, 1, PRIVATE, PRIVATE)
            self.containers.pop(args[-1])
        else:
            raise AssertionError(command)
        return subprocess.CompletedProcess(command, 0, stdout, "")


class RuntimeInventoryCaptureTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.docker = DockerModel()

    def collect(self, **changes):
        options = {"backend_image": "threatlens-backend:review", "web_image": "threatlens-web:review",
                   "platform": "linux/amd64", "expected_version": "2.3.0", "expected_revision": REVISION,
                   "output": self.root / "capture", "runner": self.docker.run}
        options.update(changes)
        return capture.capture(**options)

    def test_both_platform_shapes_pin_observed_ids_without_execution_or_private_configuration(self):
        for architecture in ("amd64", "arm64"):
            with self.subTest(architecture=architecture):
                self.docker = DockerModel(architecture)
                output = self.root / architecture
                result = self.collect(platform="linux/" + architecture, output=output)
                self.assertTrue(result["passed"])
                self.assertTrue(result["cleanup_verified"])
                self.assertFalse(self.docker.containers)
                self.assertFalse(any(row[1] in {"run", "start", "exec", "pull"} for row in self.docker.commands))
                for component in capture.COMPONENTS:
                    row = result["components"][component]
                    self.assertEqual(row["image_id"], IMAGE_IDS[component])
                    self.assertTrue(row["copied_without_execution"])
                    self.assertEqual(row["inventory"], {"path": component + "/installed", "kind": capture.COMPONENTS[component][2],
                                                        **capture.file_identity(output / component / "installed")})
                for path in output.rglob("*"):
                    if path.is_file():
                        self.assertNotIn(PRIVATE, path.read_text())

    def test_immutable_registry_manifest_and_observed_docker_identity_stay_distinct(self):
        images = {component + "_image": "ghcr.io/patriksi/threatlens-" + component + "@sha256:" + "1" * 64
                  for component in capture.COMPONENTS}
        result = self.collect(**images)
        self.assertTrue(result["passed"])
        for component in capture.COMPONENTS:
            self.assertEqual(result["components"][component]["requested_image"], images[component + "_image"])
            self.assertEqual(result["components"][component]["image_id"], IMAGE_IDS[component])

    def test_foreign_mutable_cross_component_or_invalid_inputs_never_call_docker(self):
        for change in ({"backend_image": "redis:7.4.12"}, {"web_image": "threatlens-backend:review"},
                       {"backend_image": "ghcr.io/patriksi/threatlens-backend:main"},
                       {"platform": "linux/386"}, {"expected_revision": "short"}, {"expected_version": "2.3"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.collect(**change)
        self.assertEqual(self.docker.commands, [])

    def test_image_platform_version_revision_component_and_identity_mismatches_fail_before_copy(self):
        for field, value in (("Architecture", "arm64"), (capture.PREFIX + "version", "9.9.9"),
                             (capture.PREFIX + "revision", "b" * 40), (capture.PREFIX + "title", "Other"), ("Id", "bad")):
            with self.subTest(field=field):
                self.docker = DockerModel()
                self.docker.image_change = field, value
                result = self.collect(output=self.root / field)
                self.assertFalse(result["passed"])
                self.assertTrue(result["components"]["web"]["passed"])
                self.assertFalse(any(row[1] == "cp" and "-backend:" in row[-2] for row in self.docker.commands))

    def test_changed_container_image_name_ownership_or_running_state_cannot_supply_metadata(self):
        for change in ({"Image": "sha256:" + "f" * 64}, {"Name": "/foreign"},
                       {"Config": {"Labels": {capture.LABEL: "foreign"}}},
                       {"State": {"Running": True, "Status": "running"}}):
            with self.subTest(change=change):
                self.docker = DockerModel()
                self.docker.container_change = change
                result = self.collect(output=self.root / str(len(self.docker.commands)) / str(len(str(change))))
                self.assertFalse(result["passed"])
                self.assertFalse(any(row[1] == "cp" and "-backend:" in row[-2] for row in self.docker.commands))
                self.assertTrue(result["cleanup_verified"])

    def test_create_reply_timeout_still_discovers_and_cleans_owned_resources(self):
        self.docker.timeout_create = True
        result = self.collect()
        self.assertFalse(result["passed"])
        self.assertTrue(result["cleanup_verified"])
        self.assertFalse(self.docker.containers)
        self.assertNotIn(PRIVATE, json.dumps(result))

    def test_copy_failure_keeps_failed_evidence_and_attempts_other_component(self):
        self.docker.fail_at = "cp"
        result = self.collect()
        self.assertFalse(result["passed"])
        self.assertTrue(result["components"]["web"]["passed"])
        self.assertTrue(result["cleanup_verified"])
        self.assertNotIn(PRIVATE, (self.root / "capture/capture.json").read_text())

    def test_cleanup_failure_attempts_remaining_owned_containers_and_cannot_pass(self):
        self.docker.remove_failure = True
        result = self.collect()
        self.assertFalse(result["passed"])
        self.assertFalse(result["cleanup_verified"])
        self.assertEqual(list(self.docker.containers), ["d" * 64])

    def test_foreign_cleanup_ownership_or_short_ids_are_never_removed(self):
        for flag in ("foreign_cleanup", "short_ids"):
            self.docker = DockerModel()
            setattr(self.docker, flag, True)
            result = self.collect(output=self.root / flag)
            self.assertFalse(result["cleanup_verified"])
            self.assertFalse(result["passed"])
            self.assertFalse(any(row[1] == "rm" for row in self.docker.commands))

    def test_malformed_cleanup_name_keeps_failed_receipt_and_attempts_other_owned_container(self):
        self.docker.malformed_cleanup_name = True
        result = self.collect()
        self.assertFalse(result["passed"])
        self.assertFalse(result["cleanup_verified"])
        self.assertEqual(list(self.docker.containers), ["d" * 64])
        retained = json.loads((self.root / "capture/capture.json").read_text())
        self.assertEqual(retained, result)
        self.assertNotIn(PRIVATE, json.dumps(retained))

    def test_empty_directory_or_symlink_copy_is_not_public_inventory(self):
        for change in ("empty", "directory", "symlink", "fifo"):
            self.docker = DockerModel()
            self.docker.copy_change = change
            result = self.collect(output=self.root / change)
            self.assertFalse(result["components"]["backend"]["passed"])
            self.assertTrue(result["cleanup_verified"])
            self.assertFalse((self.root / change / "backend/.package-database").exists())

    def test_existing_or_symlinked_outputs_preserve_user_files_without_docker(self):
        output = self.root / "existing"
        output.mkdir()
        (output / "user-file").write_text("preserve")
        alias = self.root / "alias"
        alias.symlink_to(output, target_is_directory=True)
        for destination in (output, alias / "child"):
            with self.subTest(destination=destination), self.assertRaises((ValueError, FileExistsError)):
                self.collect(output=destination)
        self.assertEqual((output / "user-file").read_text(), "preserve")
        self.assertEqual(self.docker.commands, [])


if __name__ == "__main__":
    unittest.main()
