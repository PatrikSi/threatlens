#!/usr/bin/env python3
"""Package the two owned PostgreSQL platform material exports as release assets."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path

from verify_infrastructure_artifacts import verify
from security.external_redis import CONFIG, dependency


def external_dependency(cohort: dict, config: Path) -> dict:
    canonical = dependency(config)
    external = cohort.get("external_dependencies")
    if not isinstance(external, dict) or set(external) != {"redis"}:
        raise ValueError("Exactly one canonical external Redis record is required")
    record = external["redis"]
    if (not isinstance(record, dict) or any(record.get(key) != value for key, value in canonical.items())
            or record.get("configuration_sha256") != hashlib.sha256(config.read_bytes()).hexdigest()
            or record.get("index_digest") != canonical["image"].rsplit("@", 1)[1]
            or record.get("managed_by_threatlens") is not False):
        raise ValueError("Release set does not bind the canonical external Redis dependency")
    subjects = record.get("subjects")
    if not isinstance(subjects, dict) or set(subjects) != set(canonical["platforms"]):
        raise ValueError("Both qualified external Redis platform records are required")
    expected_hashes = {"upstream-index.json", "upstream-manifest.json", "upstream-subject.json",
                       "scan.json", "sbom.spdx.json", "inventory.json"}
    for platform, digest in canonical["platforms"].items():
        subject = subjects[platform]
        if not isinstance(subject, dict):
            raise ValueError("External Redis material subject is malformed")
        hashes = subject.get("evidence_sha256", {})
        if (subject.get("image") != canonical["repository"] + "@" + digest
                or not re.fullmatch(r"sha256:[a-f0-9]{64}", subject.get("config_digest", ""))
                or not isinstance(hashes, dict) or set(hashes) != expected_hashes
                or any(not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value) for value in hashes.values())):
            raise ValueError("External Redis material provenance is incomplete or changed")
    return record


def package(*, exports: Path, release_set: Path, output: Path, version: str,
            revision: str, source: Path = Path("docker/infrastructure"), runtime_config: Path = CONFIG, verifier=verify) -> dict:
    cohort = json.loads(release_set.read_text())
    if (cohort.get("schema_version") != 2 or cohort.get("commit") != revision or cohort.get("version") != version
            or set(cohort.get("components", {})) != {"backend", "web", "postgres"}):
        raise ValueError("Material release set differs from source/version")
    vendor = external_dependency(cohort, runtime_config)
    expected = {f"infrastructure-materials-{component}-linux-{architecture}"
                for component in ("postgres",) for architecture in ("amd64", "arm64")}
    if {path.name for path in exports.iterdir()} != expected:
        raise ValueError("Exactly two PostgreSQL platform material exports are required")
    records = []
    for component in ("postgres",):
        for architecture in ("amd64", "arm64"):
            platform = "linux/" + architecture
            directory = exports / f"infrastructure-materials-{component}-linux-{architecture}"
            control = directory / "export.json"
            if (directory.is_symlink() or control.is_symlink() or (directory / "materials").is_symlink()
                    or {path.name for path in directory.iterdir()} != {"export.json", "materials"}):
                raise ValueError("Material export has unexpected or unsafe members")
            result = json.loads(control.read_text())
            digest = cohort["components"][component]["platforms"][platform]
            image = f"ghcr.io/patriksi/threatlens-{component}@{digest}"
            if (result.get("passed") is not True or result.get("cleanup_verified") is not True
                    or (result.get("component"), result.get("platform"), result.get("revision"), result.get("image"))
                    != (component, platform, revision, image)):
                raise ValueError("Material export does not bind the exact qualified platform subject")
            assessed = verifier(directory / "materials", source=source, component=component, version=version)
            metadata = json.loads((directory / "materials/metadata.json").read_text())
            if metadata.get("vcs_ref") != revision or not assessed.get("passed"):
                raise ValueError("Exported material source revision changed")
            records.append({"component": component, "platform": platform, "image": image, "directory": directory})
    output.mkdir(parents=True, exist_ok=False)
    for row in records:
        destination = output / f"threatlens-{row['component']}-{row['platform'].replace('/', '-')}-materials"
        archive = Path(shutil.make_archive(str(destination), "zip", row.pop("directory")))
        row.update(archive=archive.name, sha256=hashlib.sha256(archive.read_bytes()).hexdigest())
    shutil.copyfile(release_set, output / "release-set.json")
    result = {"schema_version": 2, "version": version, "revision": revision, "materials": records,
              "external_dependencies": {"redis": vendor},
              "legal_clearance": False,
              "obligations": "Owner review of actual redistribution/service terms and OS source obligations remains required; artifact packaging is not clearance."}
    (output / "materials-manifest.json").write_text(json.dumps(result, indent=2) + "\n")
    sums = [f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}" for path in sorted(output.iterdir())]
    (output / "SHA256SUMS").write_text("\n".join(sums) + "\n")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("exports", "release-set", "output", "source"):
        parser.add_argument("--" + name, type=Path, required=name != "source", default=Path("docker/infrastructure") if name == "source" else None)
    parser.add_argument("--version", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--runtime-config", type=Path, default=CONFIG)
    package(**vars(parser.parse_args()))


if __name__ == "__main__":
    main()
