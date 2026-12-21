#!/usr/bin/env python3
"""Verify the delivered C driver, retained source and system libpq linkage."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata as metadata
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tarfile


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_members(archive: Path, expected_hash: str, prefix: str) -> None:
    if sha256(archive) != expected_hash:
        raise ValueError("Retained Psycopg source archive changed")
    required = {"psycopg_c/psycopg_c/_psycopg.pyx", "psycopg_c/psycopg_c/pq.pyx",
                "psycopg_c/build_backend/cython_backend.py", "psycopg_c/build_backend/psycopg_build_ext.py",
                "psycopg_c/pyproject.toml", "psycopg_c/LICENSE.txt"}
    with tarfile.open(archive) as source:
        files = {item.name.removeprefix(prefix + "/") for item in source.getmembers() if item.isfile()}
    if not required <= files:
        raise ValueError("Retained archive lacks preferred Cython source and build instructions")


def linkage_paths(output: str) -> dict[str, Path]:
    result = {}
    for line in output.splitlines():
        fields = line.strip().split()
        if not fields:
            continue
        if "not found" in line:
            raise ValueError("A Psycopg native dependency is unavailable")
        if len(fields) >= 3 and fields[1] == "=>":
            name, path = fields[0], fields[2]
        elif fields[0].startswith("/"):
            name, path = Path(fields[0]).name, fields[0]
        else:
            continue  # The kernel-provided virtual DSO has no package file.
        if not path.startswith("/") or name in result:
            raise ValueError("Ambiguous Psycopg native dependency linkage")
        result[name] = Path(path).resolve()
    if "libpq.so.5" not in result:
        raise ValueError("Psycopg is not dynamically linked to system libpq5")
    return result


def verify(*, compliance: Path = Path("/app/compliance"), materials: Path = Path("/usr/share/doc/threatlens")) -> dict:
    import psycopg
    import psycopg.pq
    import psycopg_c

    record = json.loads((compliance / "psycopg-source.json").read_text())
    if (record.get("schema_version") != 1 or record.get("package") != "psycopg-c"
            or psycopg.__version__ != record["version"] or psycopg_c.__version__ != record["version"]
            or psycopg.pq.__impl__ != "c" or importlib.util.find_spec("psycopg_binary") is not None):
        raise ValueError("Backend does not use the exact source-built C driver")
    installed = {dist.metadata["Name"].lower().replace("_", "-") for dist in metadata.distributions()}
    if "psycopg-binary" in installed:
        raise ValueError("Bundled binary driver remains installed")
    if installed.intersection({"cython", "setuptools", "wheel"}):
        raise ValueError("Source-build Python tools remain in the runtime")
    for name in ("pip", "ensurepip"):
        if importlib.util.find_spec(name) is not None:
            raise ValueError("Runtime package installer remains installed")
    for name in ("gcc", "cc", "clang", "pg_config", "pip", "pip3", "pip3.12"):
        if shutil.which(name):
            raise ValueError("Runtime compiler, development tools or installer remain installed")
    archive = Path(record["retained_source"])
    source_members(archive, record["source_sha256"], "psycopg-" + record["source_commit"])
    build = materials / "psycopg-build"
    evidence = {name: sha256(build / name) for name in (
        "backend.Dockerfile", "requirements-build.txt", "build-tool-packages.txt", "toolchain.txt", "wheel-sha256.txt")}
    for name, notice in record["build_tool_notices"].items():
        if sha256(build / name) != notice["sha256"]:
            raise ValueError("Retained Cython source-build notice changed")
    if (build / "backend.Dockerfile").read_bytes() != (compliance / "recipes/backend.Dockerfile").read_bytes():
        raise ValueError("Retained Psycopg build recipe changed")
    libraries, extensions = {}, []
    for name in ("psycopg_c._psycopg", "psycopg_c.pq"):
        extension = Path(importlib.util.find_spec(name).origin)
        output = subprocess.run(["ldd", str(extension)], capture_output=True, text=True, check=True).stdout
        resolved = linkage_paths(output)
        for soname, path in resolved.items():
            owner = subprocess.run(["dpkg-query", "--search", str(path)], capture_output=True, text=True, check=True).stdout.strip()
            package = owner.split(": ", 1)[0]
            if soname == "libpq.so.5" and package.split(":", 1)[0] != "libpq5":
                raise ValueError("Psycopg libpq is outside the maintained Debian package")
            libraries[soname] = {"path": str(path), "owner": package, "sha256": sha256(path)}
        extensions.append({"module": name, "path": str(extension), "sha256": sha256(extension)})
    return {"schema_version": 1, "passed": True, "implementation": psycopg.pq.__impl__, "version": psycopg.__version__,
            "libpq_version": psycopg.pq.version(), "source_sha256": sha256(archive),
            "generated_c_sha256": sha256(materials / "source/psycopg-generated-c.tar.gz"),
            "build_evidence_sha256": evidence, "extensions": extensions, "native_libraries": libraries,
            "legal_clearance": False, "scope": "Actual delivered C extension/source/system-library integrity; no database, load or source-delivery claim"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    arguments.output.write_text(json.dumps(verify(), indent=2) + "\n")
