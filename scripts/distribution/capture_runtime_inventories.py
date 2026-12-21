#!/usr/bin/env python3
"""Capture public package databases from two owned, never-started image containers.

Docker storage IDs are recorded as observed, not reclassified as registry config
digests. No image environment or arbitrary labels are retained. Cleanup is bounded
and verified; daemon/host loss remains a failed capture, never a runtime pass.
Forced process termination can prevent cleanup or a final receipt; a caller must
treat a missing receipt as failure and remove only this run's labelled resources.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import secrets
import shutil
import subprocess
from pathlib import Path

COMPONENTS = {"backend": ("ThreatLens Backend", "/var/lib/dpkg/status", "dpkg-status"),
              "web": ("ThreatLens Web", "/lib/apk/db/installed", "apk-installed")}
LABEL = "io.threatlens.runtime-inventory"
PREFIX = "org.opencontainers.image."
DIGEST = re.compile(r"sha256:[a-f0-9]{64}\Z")
FAILURES = (OSError, ValueError, TypeError, KeyError, RuntimeError, subprocess.SubprocessError)


def command(runner, arguments: list[str]) -> str:
    result = runner(["docker", *arguments], capture_output=True, text=True, timeout=60)
    if result.returncode:
        raise RuntimeError("Docker package capture failed; responses withheld")
    return result.stdout


def single_record(raw: str) -> dict:
    rows = json.loads(raw)
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
        raise ValueError("Exactly one Docker identity is required")
    return rows[0]


def image_record(raw: str, component: str, platform: str, version: str, revision: str) -> dict:
    record = single_record(raw)
    configuration = record.get("Config")
    labels = configuration.get("Labels") if isinstance(configuration, dict) else None
    expected = {PREFIX + "title": COMPONENTS[component][0], PREFIX + "version": version,
                PREFIX + "revision": revision}
    if (not isinstance(record.get("Id"), str) or not DIGEST.fullmatch(record["Id"])
            or (record.get("Os"), record.get("Architecture")) != tuple(platform.split("/"))
            or not isinstance(labels, dict) or any(labels.get(key) != value for key, value in expected.items())):
        raise ValueError("Image identity differs from the requested platform/version/source")
    return {"Id": record["Id"], "Os": record["Os"], "Architecture": record["Architecture"],
            "Config": {"Labels": expected}}


def file_identity(path: Path) -> dict:
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= 16_000_000:
        raise ValueError("A bounded regular package database is required")
    with path.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    return {"bytes": path.stat().st_size, "sha256": checksum}


def capture_component(*, component: str, image: str, platform: str, version: str, revision: str,
                      output: Path, nonce: str, pending: dict, runner) -> dict:
    destination = output / component
    destination.mkdir()
    result = {"component": component, "requested_image": image, "passed": False}
    temporary = destination / ".package-database"
    try:
        record = image_record(command(runner, ["image", "inspect", image]), component, platform, version, revision)
        result["image_id"] = record["Id"]
        name = f"threatlens-runtime-inventory-{nonce}-{component}"
        pending[name] = record["Id"]
        command(runner, ["create", "--name", name, "--label", LABEL + "=" + nonce,
                         "--platform", platform, "--network", "none", "--read-only", "--cap-drop", "ALL",
                         "--security-opt", "no-new-privileges:true", "--entrypoint", "/bin/false", record["Id"]])
        created = single_record(command(runner, ["container", "inspect", name]))
        settings, state = created.get("Config"), created.get("State")
        ownership = settings.get("Labels") if isinstance(settings, dict) else None
        if (created.get("Image") != record["Id"] or created.get("Name") != "/" + name
                or not isinstance(ownership, dict) or ownership.get(LABEL) != nonce
                or not isinstance(state, dict) or state.get("Running") is not False or state.get("Status") != "created"):
            raise ValueError("Capture container identity/ownership/stopped state differs")
        inspection = destination / "image.json"
        inspection.write_text(json.dumps(record, indent=2) + "\n")
        command(runner, ["cp", "-L", name + ":" + COMPONENTS[component][1], str(temporary)])
        identity = file_identity(temporary)
        temporary.rename(destination / "installed")
        result.update(passed=True, inventory={"path": component + "/installed", "kind": COMPONENTS[component][2], **identity},
                      inspection={"path": component + "/image.json", **file_identity(inspection)},
                      copied_without_execution=True)
    except FAILURES as error:
        result.update(error=type(error).__name__, error_detail="Package identity/capture failed; responses withheld")
    finally:
        if temporary.is_dir() and not temporary.is_symlink():
            shutil.rmtree(temporary)
        else:
            temporary.unlink(missing_ok=True)
    return result


def cleanup(*, runner, nonce: str, pending: dict) -> bool:
    failed = False
    listing = ["ps", "-aq", "--no-trunc", "--filter", "label=" + LABEL + "=" + nonce]
    try:
        identities = command(runner, listing).split()
        if len(identities) != len(set(identities)) or any(not re.fullmatch(r"[a-f0-9]{64}", value) for value in identities):
            raise ValueError("Owned capture container inventory is malformed")
    except FAILURES:
        return False
    for identity in identities:
        try:
            row = single_record(command(runner, ["container", "inspect", identity]))
            settings = row.get("Config")
            labels = settings.get("Labels") if isinstance(settings, dict) else None
            name = row.get("Name")
            if not isinstance(name, str):
                raise ValueError("Owned capture container name is malformed")
            name = name.removeprefix("/")
            if (not isinstance(labels, dict) or labels.get(LABEL) != nonce
                    or name not in pending or row.get("Image") != pending[name]):
                raise ValueError("Refusing to remove a container outside this capture")
            command(runner, ["rm", "--force", "--volumes", identity])
        except FAILURES:
            failed = True
    try:
        return not command(runner, listing).strip() and not failed
    except FAILURES:
        return False


def capture(*, backend_image: str, web_image: str, platform: str, expected_version: str,
            expected_revision: str, output: Path, runner=subprocess.run) -> dict:
    images = {"backend": backend_image, "web": web_image}
    for component, image in images.items():
        pattern = rf"(?:ghcr\.io/patriksi/threatlens-{component}@sha256:[a-f0-9]{{64}}|threatlens-{component}:[A-Za-z0-9_][A-Za-z0-9_.-]*)"
        if not isinstance(image, str) or not re.fullmatch(pattern, image):
            raise ValueError("Explicit matching first-party backend/web images are required")
    if (platform not in {"linux/amd64", "linux/arm64"} or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", expected_version)
            or not re.fullmatch(r"[a-f0-9]{40}", expected_revision)):
        raise ValueError("An exact platform, numeric version and full source revision are required")
    if any(path.is_symlink() for path in (output, *output.parents)):
        raise ValueError("Capture output cannot traverse a symlink")
    output.mkdir(parents=True, mode=0o700, exist_ok=False)
    nonce, pending = secrets.token_hex(12), {}
    report = {"schema_version": 1, "passed": False, "platform": platform, "expected_version": expected_version,
              "expected_revision": expected_revision, "components": {}, "cleanup_verified": False,
              "ownership_label": LABEL + "=" + nonce,
              "scope": "Public package metadata from owned stopped image containers; no execution, runtime/ARM qualification or legal-clearance claim."}
    try:
        for component, image in images.items():
            report["components"][component] = capture_component(component=component, image=image, platform=platform,
                version=expected_version, revision=expected_revision, output=output, nonce=nonce, pending=pending, runner=runner)
    finally:
        report["cleanup_verified"] = cleanup(runner=runner, nonce=nonce, pending=pending)
        report["passed"] = (set(report["components"]) == set(COMPONENTS)
                            and all(row["passed"] for row in report["components"].values()) and report["cleanup_verified"])
        (output / "capture.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("backend-image", "web-image", "platform", "expected-version", "expected-revision"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--output", type=Path, required=True)
    try:
        report = capture(**vars(parser.parse_args()))
    except FAILURES as error:
        parser.exit(1, f"Runtime inventory capture failed: {type(error).__name__}; responses withheld\n")
    print("Stopped image package capture: " + ("passed" if report["passed"] else "FAILED; inspect retained capture.json"))
    return int(not report["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
