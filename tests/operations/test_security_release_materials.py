from __future__ import annotations

import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import package_infrastructure_materials as materials


class ReleaseMaterialsTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.exports = self.root / "exports"
        self.exports.mkdir()
        self.revision = "a" * 40
        components = {}
        for component in ("postgres", "redis"):
            components[component] = {"platforms": {}}
            for architecture in ("amd64", "arm64"):
                platform = "linux/" + architecture
                identity = "sha256:" + ("b" if architecture == "amd64" else "c") * 64
                components[component]["platforms"][platform] = identity
                directory = self.exports / f"infrastructure-materials-{component}-linux-{architecture}"
                (directory / "materials").mkdir(parents=True)
                (directory / "materials/metadata.json").write_text(json.dumps({"vcs_ref": self.revision}))
                (directory / "export.json").write_text(json.dumps({"passed": True, "cleanup_verified": True,
                    "component": component, "platform": platform, "revision": self.revision,
                    "image": f"ghcr.io/patriksi/threatlens-{component}@{identity}"}))
        self.release_set = self.root / "release-set.json"
        self.release_set.write_text(json.dumps({"commit": self.revision, "version": "2.3.0", "components": components}))

    def tearDown(self):
        self.temporary.cleanup()

    def package(self):
        return materials.package(exports=self.exports, release_set=self.release_set,
            output=self.root / "output", version="2.3.0", revision=self.revision,
            verifier=lambda *args, **kwargs: {"passed": True})

    def test_all_four_platform_bundles_are_bound_to_immutable_release_and_checksummed(self):
        result = self.package()
        self.assertEqual(len(result["materials"]), 4)
        self.assertFalse(result["legal_clearance"])
        self.assertEqual(len((self.root / "output/SHA256SUMS").read_text().splitlines()), 6)
        for row in result["materials"]:
            with zipfile.ZipFile(self.root / "output" / row["archive"]) as archive:
                self.assertIn("materials/metadata.json", archive.namelist())
                self.assertIn("export.json", archive.namelist())

    def test_other_image_or_failed_cleanup_cannot_be_published_as_release_materials(self):
        control = self.exports / "infrastructure-materials-redis-linux-arm64/export.json"
        data = json.loads(control.read_text())
        data["cleanup_verified"] = False
        control.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            self.package()
        self.assertFalse((self.root / "output").exists())

    def test_source_bundle_symlink_cannot_export_unrelated_host_files(self):
        directory = self.exports / "infrastructure-materials-redis-linux-arm64"
        original = directory / "materials"
        original.rename(self.root / "other-materials")
        original.symlink_to(self.root / "other-materials", target_is_directory=True)
        with self.assertRaises(ValueError):
            self.package()


if __name__ == "__main__":
    unittest.main()
