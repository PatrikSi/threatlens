"""Bound the delivered source/recipe and native-linkage verification contract."""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("psycopg_runtime_verifier", ROOT / "backend/scripts/verify_psycopg_runtime.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
source_spec = importlib.util.spec_from_file_location("python_source_verifier", ROOT / "backend/scripts/verify_python_source_materials.py")
python_sources = importlib.util.module_from_spec(source_spec)
source_spec.loader.exec_module(python_sources)


class PsycopgSourceBuildTests(unittest.TestCase):
    def test_driver_source_version_commit_recipe_and_notices_remain_bound(self):
        record = json.loads((ROOT / "backend/compliance/psycopg-source.json").read_text())
        recipe = (ROOT / "docker/backend.Dockerfile").read_bytes()
        self.assertEqual(recipe, (ROOT / "backend/compliance/recipes/backend.Dockerfile").read_bytes())
        self.assertIn(f"psycopg[c]=={record['version']}", (ROOT / "backend/requirements.txt").read_text().splitlines())
        lock = (ROOT / "backend/requirements-lock.txt").read_text().splitlines()
        self.assertIn(f"psycopg-c=={record['version']}", lock)
        self.assertFalse(any(line.startswith("psycopg-binary==") for line in lock))
        self.assertEqual(record["source_url"].rsplit("/", 1)[1], record["source_commit"])
        self.assertIn(f"ADD --checksum=sha256:{record['source_sha256']} {record['source_url']}".encode(), recipe)
        for name, notice in record["build_tool_notices"].items():
            self.assertEqual(module.sha256(ROOT / "backend/compliance/psycopg" / name), notice["sha256"])

    def test_source_guard_requires_preferred_source_and_build_scripts(self):
        required = {"psycopg_c/psycopg_c/_psycopg.pyx", "psycopg_c/psycopg_c/pq.pyx",
                    "psycopg_c/build_backend/cython_backend.py", "psycopg_c/build_backend/psycopg_build_ext.py",
                    "psycopg_c/pyproject.toml", "psycopg_c/LICENSE.txt"}
        with tempfile.TemporaryDirectory() as temporary:
            archive = Path(temporary) / "source.tar.gz"
            for omitted in (None, *sorted(required)):
                with tarfile.open(archive, "w:gz") as output:
                    for name in sorted(required - {omitted}):
                        entry = tarfile.TarInfo("upstream/" + name)
                        entry.size = 4
                        output.addfile(entry, io.BytesIO(b"test"))
                checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
                with self.subTest(omitted=omitted):
                    if omitted is None:
                        module.source_members(archive, checksum, "upstream")
                        with self.assertRaisesRegex(ValueError, "archive changed"):
                            module.source_members(archive, "0" * 64, "upstream")
                    else:
                        with self.assertRaisesRegex(ValueError, "preferred Cython"):
                            module.source_members(archive, checksum, "upstream")

    def test_native_linkage_rejects_missing_static_or_ambiguous_libraries(self):
        valid = "linux-vdso.so.1 (0x1234)\nlibpq.so.5 => /usr/lib/libpq.so.5 (0x1234)\n"
        self.assertIn("libpq.so.5", module.linkage_paths(valid))
        for output in ("", "statically linked", "libpq.so.5 => not found", valid + valid,
                       "libpq.so.5 => relative/path (0x1234)"):
            with self.subTest(output=output), self.assertRaises(ValueError):
                module.linkage_paths(output)

    def test_named_runtime_base_remains_the_complete_delivered_apt_closure(self):
        recipe = (ROOT / "docker/backend.Dockerfile").read_text()
        before, final = recipe.split("FROM runtime-base AS runtime\n", 1)
        self.assertIn("AS runtime-base", before)
        self.assertNotIn("apt-get", final)

    def test_additional_source_archives_bind_exact_runtime_versions_and_recipe_checksums(self):
        manifest = json.loads((ROOT / "backend/compliance/python-sources.json").read_text())
        lock = set((ROOT / "backend/requirements-lock.txt").read_text().splitlines())
        recipe = (ROOT / "docker/backend.Dockerfile").read_text()
        self.assertEqual({row["package"] for row in manifest["packages"]}, {"certifi", "chardet"})
        for row in manifest["packages"]:
            self.assertIn(row["package"] + "==" + row["version"], lock)
            self.assertIn(f"ADD --checksum=sha256:{row['source_sha256']} {row['source_url']}", recipe)

    def test_retained_python_source_rejects_changed_installed_code_or_license(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)
            (path / "demo").mkdir()
            (path / "demo/module.py").write_bytes(b"preferred-source")
            archive = path / "demo.tar.gz"
            with tarfile.open(archive, "w:gz") as output:
                for name, value in (("demo-1/LICENSE", b"original-license"),
                                    ("demo-1/demo/module.py", b"preferred-source")):
                    entry = tarfile.TarInfo(name)
                    entry.size = len(value)
                    output.addfile(entry, io.BytesIO(value))
            record = {"package": "demo", "version": "1", "retained_source": str(archive),
                      "source_sha256": module.sha256(archive), "archive_prefix": "demo-1",
                      "license_file": "LICENSE", "license_sha256": hashlib.sha256(b"original-license").hexdigest()}
            distribution = SimpleNamespace(version="1", files=["demo/module.py"], locate_file=lambda name: path / name)
            self.assertTrue(python_sources.verify_package(record, distribution)["passed"])
            for change in ({"source_sha256": "0" * 64}, {"license_sha256": "0" * 64}, {"version": "2"}):
                with self.subTest(change=change), self.assertRaises(ValueError):
                    python_sources.verify_package({**record, **change}, distribution)
            (path / "demo/module.py").write_bytes(b"modified-source")
            with self.assertRaisesRegex(ValueError, "differs from"):
                python_sources.verify_package(record, distribution)
            distribution.files = ["demo/missing.py"]
            with self.assertRaisesRegex(ValueError, "lacks a delivered"):
                python_sources.verify_package(record, distribution)
            distribution.files = []
            with self.assertRaisesRegex(ValueError, "No delivered"):
                python_sources.verify_package(record, distribution)


if __name__ == "__main__":
    unittest.main()
