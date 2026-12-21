#!/usr/bin/env python3
"""Bind fresh release evidence to reused subjects without claiming a new build."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from package_infrastructure_materials import external_dependency

try:
    from .image_inventory import inventory as assess_inventory
    from .image_inventory import load_json
    from .external_redis import CONFIG
    from .image_registry import COMPONENTS, DIGEST, repository
    from .qualified_image_set import select_platform
except ImportError:
    from image_inventory import inventory as assess_inventory
    from image_inventory import load_json
    from external_redis import CONFIG
    from image_registry import COMPONENTS, DIGEST, repository
    from qualified_image_set import select_platform

PREDICATE_TYPE = "https://github.com/PatrikSi/threatlens/attestations/release-qualification/v1"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def platform_evidence(*, image: str, platform: str, recorded: Path, scan: Path, sbom: Path, policy: Path) -> dict:
    assessed = assess_inventory(load_json(scan), load_json(sbom), load_json(policy),
                                image=image, platform=platform, today=date.today())
    assessed["inputs_sha256"] = {key: sha256(path) for key, path in (("scan", scan), ("sbom", sbom), ("policy", policy))}
    if assessed["blocking_findings"] or load_json(recorded) != assessed:
        raise ValueError("Fresh complete platform evidence differs or still blocks publication")
    return {"kind": "fresh-platform-security-inventory", "inventory_sha256": sha256(recorded),
            "inputs_sha256": assessed["inputs_sha256"], "blocking_findings": 0,
            "findings": len(assessed["findings"]), "sbom": assessed["sbom"]}


def completed_plan(promotion: dict, cohort: dict, *, commit: str, version: str,
                   ref_type: str, ref_name: str) -> dict:
    plan = promotion.get("recovery_plan")
    if (promotion.get("schema_version") != 2 or promotion.get("aliases_atomic") is not False
            or not re.fullmatch(r"[1-9][0-9]*", promotion.get("recovery_artifact_id", ""))
            or any(key in promotion for key in ("journal_failed", "manual_recovery_required", "failed_stage", "error"))
            or promotion.get("rollback") != [] or not isinstance(plan, dict)
            or plan.get("schema_version") != 2
            or any(plan.get(key) != value for key, value in
                   (("commit", commit), ("version", version), ("ref_type", ref_type), ("ref_name", ref_name)))):
        raise ValueError("A completed schema-2 promotion with an acknowledged recovery snapshot is required")
    serialized = (json.dumps(plan, indent=2) + "\n").encode()
    if (promotion.get("recovery_plan_sha256") != hashlib.sha256(serialized).hexdigest()
            or plan.get("external_dependencies") != cohort.get("external_dependencies")
            or not re.fullmatch(r"[a-f0-9]{64}", plan.get("policy_sha256", ""))
            or set(plan.get("components", {})) != set(COMPONENTS)):
        raise ValueError("Completed promotion does not bind its exact recovery plan and dependency set")
    external_dependency(cohort, CONFIG)
    aliases = ["main", "latest"] if ref_type == "branch" else [version.rsplit(".", 1)[0], "latest"]
    if plan.get("aliases") != aliases:
        raise ValueError("Recovery plan aliases differ from the actual publication context")
    for component in COMPONENTS:
        row, subject = plan["components"][component], cohort["components"][component]
        if (row.get("image") != repository(component) or row.get("platforms") != subject["platforms"]
                or set(row.get("previous_aliases", {})) != set(aliases)):
            raise ValueError("Recovery plan does not bind the promoted owned platforms")
    return plan


def completed_journal(promotion: dict, cohort: dict, plan: dict) -> None:
    checkpoints = promotion.get("checkpoints")
    if (not isinstance(checkpoints, list) or not checkpoints
            or [row.get("sequence") for row in checkpoints] != list(range(1, len(checkpoints) + 1))
            or checkpoints[0].get("event") != "recovery_snapshot_verified"
            or checkpoints[-1] != {"sequence": len(checkpoints), "event": "finished", "passed": True}):
        raise ValueError("Completed promotion requires its contiguous terminal success journal")
    events = [row.get("event") for row in checkpoints]
    allowed = {"recovery_snapshot_verified", "immutable_write_intent", "immutable_verified",
               "all_desired_indexes_verified", "alias_write_intent", "alias_verified", "finished"}
    if (any(event not in allowed for event in events) or events.count("recovery_snapshot_verified") != 1
            or events.count("finished") != 1):
        raise ValueError("Completed journal contains a failure, unknown transition or repeated terminal state")
    verified = [row for row in checkpoints if row.get("event") == "immutable_verified"]
    if (len(verified) != len(COMPONENTS) or {row.get("component") for row in verified} != set(COMPONENTS)
            or any(row.get("digest") != cohort["components"][row["component"]]["index_digest"] for row in verified)
            or sum(row.get("event") == "all_desired_indexes_verified" for row in checkpoints) != 1):
        raise ValueError("Completed journal does not verify every owned immutable index")
    expected = {(component, alias) for component in COMPONENTS for alias in plan["aliases"]}
    changes = promotion.get("alias_changes", [])
    if len(changes) != len(expected) or {(row.get("component"), row.get("alias")) for row in changes} != expected:
        raise ValueError("Completed promotion requires every verified channel alias")
    journal_aliases = [{key: value for key, value in row.items() if key not in {"sequence", "event"}}
                       for row in checkpoints if row.get("event") == "alias_verified"]
    if journal_aliases != changes:
        raise ValueError("Completed journal alias verifications differ from the report")
    intents = [{key: value for key, value in row.items() if key not in {"sequence", "event"}}
               for row in checkpoints if row.get("event") == "alias_write_intent"]
    if intents != [{key: value for key, value in row.items() if key != "verified"} for row in changes]:
        raise ValueError("Completed channel changes lack their durable write intents")
    for row in changes:
        component, alias = row["component"], row["alias"]
        before = plan["components"][component]["previous_aliases"][alias]
        if (row.get("verified") is not True or row.get("before") != before
                or before is not None and not DIGEST.fullmatch(before)
                or row.get("desired") != cohort["components"][component]["index_digest"]):
            raise ValueError("Completed alias does not bind its recovery state and qualified destination")


def index_evidence(*, selection: Path, cohort_path: Path, promotion_path: Path, component: str,
                   digest: str, commit: str, version: str, ref_type: str, ref_name: str) -> dict:
    chosen, cohort, promotion = load_json(selection), load_json(cohort_path), load_json(promotion_path)
    if (cohort.get("schema_version") != 2 or cohort.get("commit") != commit or cohort.get("version") != version
            or set(cohort.get("components", {})) != set(COMPONENTS)
            or promotion.get("passed") is not True or promotion.get("commit") != commit
            or promotion.get("version") != version or promotion.get("components") != cohort["components"]):
        raise ValueError("Completed promotion and the exact release set are required")
    plan = completed_plan(promotion, cohort, commit=commit, version=version, ref_type=ref_type, ref_name=ref_name)
    completed_journal(promotion, cohort, plan)
    for name in COMPONENTS:
        actual = cohort["components"][name]
        expected = chosen["components"][name]
        if (actual.get("image") != repository(name) or actual.get("index_digest") != expected["index_digest"]
                or set(actual.get("platforms", {})) != {"linux/amd64", "linux/arm64"}):
            raise ValueError("Promoted index differs from the original qualified selection")
        for platform, leaf in actual["platforms"].items():
            selected = select_platform(selection, commit=commit, version=version, ref_type=ref_type,
                                       ref_name=ref_name, component=name, platform=platform, built_digest=None)
            if selected != leaf:
                raise ValueError("Promoted platform differs from the original qualified selection")
    if cohort["components"][component]["index_digest"] != digest:
        raise ValueError("Attestation subject differs from the promoted index")
    return {"kind": "completed-release-promotion", "release_set_sha256": sha256(cohort_path),
            "promotion_sha256": sha256(promotion_path), "recovery_plan_sha256": promotion.get("recovery_plan_sha256")}


def predicate(*, selection: Path, component: str, platform: str, digest: str, version: str, commit: str,
              ref_type: str, ref_name: str, inventory: Path | None = None, scan: Path | None = None,
              sbom: Path | None = None, policy: Path | None = None, release_set: Path | None = None,
              promotion: Path | None = None) -> dict:
    chosen = load_json(selection)
    if chosen.get("reuse") is not True or component not in COMPONENTS:
        raise ValueError("Release qualification requires a reused owned subject")
    if platform == "index":
        if release_set is None or promotion is None or any(path is not None for path in (inventory, scan, sbom, policy)):
            raise ValueError("Index qualification requires only completed release/promotion evidence")
        evidence = index_evidence(selection=selection, cohort_path=release_set, promotion_path=promotion,
                                  component=component, digest=digest, commit=commit, version=version,
                                  ref_type=ref_type, ref_name=ref_name)
    else:
        if (any(path is None for path in (inventory, scan, sbom, policy))
                or release_set is not None or promotion is not None):
            raise ValueError("Platform qualification requires all fresh security evidence")
        selected = select_platform(selection, commit=commit, version=version, ref_type=ref_type,
                                   ref_name=ref_name, component=component, platform=platform, built_digest=None)
        if selected != digest:
            raise ValueError("Attestation subject differs from the original qualified platform")
        evidence = platform_evidence(image=repository(component) + "@" + digest, platform=platform,
                                      recorded=inventory, scan=scan, sbom=sbom, policy=policy)
    return {"schema_version": 1, "operation": "release-qualification", "source_commit": commit,
            "version": version, "image": repository(component) + "@" + digest, "platform": platform,
            "build_performed_in_this_run": False, "original_build_provenance_verified_in_preflight": True,
            "selection_sha256": sha256(selection), "qualification": evidence}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("selection", "inventory", "scan", "sbom", "policy", "release-set", "promotion", "output"):
        parser.add_argument("--" + name, type=Path, required=name in {"selection", "output"})
    parser.add_argument("--component", choices=COMPONENTS, required=True)
    parser.add_argument("--platform", choices=("linux/amd64", "linux/arm64", "index"), required=True)
    for name in ("digest", "version", "commit"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--ref-type", choices=("branch", "tag"), default=os.environ.get("GITHUB_REF_TYPE"))
    parser.add_argument("--ref-name", default=os.environ.get("GITHUB_REF_NAME"))
    args = vars(parser.parse_args())
    output = args.pop("output")
    try:
        result = predicate(**args)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, indent=2) + "\n")
    except (OSError, ValueError, TypeError, KeyError):
        parser.exit(1, "Release qualification rejected incomplete or mismatched evidence; responses withheld\n")


if __name__ == "__main__":
    main()
