#!/usr/bin/env python3
"""Promote three owned images with a bound read-only external Redis dependency."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import time
from pathlib import Path

try:
    from .external_redis import CONFIG
    from .image_registry import COMPONENTS, Registry, RegistryError, TransientRegistryError, repository
    from .promotion_journal import (
        Journal,
        JournalFailure,
        PromotionInterrupted,
        atomic_json,
        termination_signals,
    )
    from .promotion_plan import PLATFORMS, index_sources, prepare, verify_evidence
except ImportError:
    from external_redis import CONFIG
    from image_registry import COMPONENTS, Registry, RegistryError, TransientRegistryError, repository
    from promotion_journal import (
        Journal,
        JournalFailure,
        PromotionInterrupted,
        atomic_json,
        termination_signals,
    )
    from promotion_plan import PLATFORMS, index_sources, prepare, verify_evidence

FAILURES = (OSError, ValueError, TypeError, KeyError, RegistryError, subprocess.SubprocessError, PromotionInterrupted)


def _create(runner, tags: list[str], sources: list[str]) -> None:
    command = ["docker", "buildx", "imagetools", "create"]
    for tag in tags:
        command.extend(("--tag", tag))
    result = runner([*command, *sources], capture_output=True, text=True, timeout=300)
    if result.returncode:
        raise RegistryError("Registry write failed; response withheld")


def _verify_alias(registry, report: dict, name: str, alias: str, *, previous: str | None, expected: str) -> None:
    """Wait for an acknowledged write to become visible without repeating it."""
    for delay in (0, 1, 2, 4):
        if delay:
            time.sleep(delay)
        try:
            current = registry.manifest(name, alias)
        except TransientRegistryError:
            observation = "transient_read_error"
        else:
            actual = current["digest"] if current else None
            if actual == expected:
                return
            if actual == previous:
                observation = "previous"
            else:
                observation = "absent" if actual is None else "unexpected"
        # Keep diagnostics separate from the intent and verification checkpoints.
        report.setdefault("alias_readbacks", []).append({
            "image": name, "alias": alias, "expected": expected, "observation": observation,
        })
        if observation == "unexpected":
            raise RegistryError("Unexpected alias state after write")
    raise RegistryError("Alias write could not be verified")


def rollback(report: dict, attempted: list[dict], registry, runner, journal: Journal, *, unverified: dict | None) -> None:
    report["rollback_complete"] = False
    for entry in reversed(attempted):
        restore = {"component": entry["component"], "alias": entry["alias"], "before": entry["before"]}
        report["rollback"].append(restore)
        name = repository(entry["component"])
        try:
            current = registry.manifest(name, entry["alias"])
            actual = current["digest"] if current else None
            if entry is unverified and actual == entry["before"] and actual != entry["desired"]:
                # Another stale read cannot prove that the attempted write is absent.
                restore["status"] = "previous_state_unconfirmed"
            elif actual == entry["before"]:
                restore["status"] = "unchanged_or_already_restored"
            elif actual != entry["desired"]:
                restore["status"] = "not_restored_concurrent_change"
            elif entry["before"] is None:
                restore["status"] = "new_alias_retained_no_safe_tag_only_delete"
            else:
                restore["status"] = "restore_intent"
                journal.checkpoint(report, "rollback_write_intent", **restore)
                _create(runner, [name + ":" + entry["alias"]], [name + "@" + entry["before"]])
                _verify_alias(registry, report, name, entry["alias"], previous=entry["desired"], expected=entry["before"])
                restore["status"] = "restored_verified"
        except PromotionInterrupted:
            restore["status"] = "rollback_interrupted_write_may_have_completed"
            journal.checkpoint(report, "rollback_interrupted", **restore)
            return
        except FAILURES:
            restore["status"] = "restore_failed_response_withheld"
        journal.checkpoint(report, "rollback_checked", **restore)
    report["rollback_complete"] = all(row["status"] in {"unchanged_or_already_restored", "restored_verified"}
                                      for row in report["rollback"])


def promote(*, digests: Path, evidence: Path, policy: Path, output: Path, commit: str,
            version: str, ref_type: str, ref_name: str, plan: Path | None = None,
            prepare_only: bool = False, recovery_artifact_id: str | None = None,
            registry=None, runner=subprocess.run, evidence_verifier=verify_evidence,
            journal_writer=atomic_json, runtime_config: Path = CONFIG) -> dict:
    registry = registry or Registry()
    output.mkdir(parents=True, exist_ok=True)
    report = {"schema_version": 2, "passed": False, "commit": commit, "version": version,
              "aliases_atomic": False, "components": {}, "alias_changes": [], "rollback": [],
              "recovery_artifact_id": recovery_artifact_id}
    journal, attempted, stage = Journal(output / "promotion.json", journal_writer), [], "preflight"
    unverified = None
    try:
        if not prepare_only and (plan is None or not isinstance(recovery_artifact_id, str)
                                 or not re.fullmatch(r"[1-9][0-9]*", recovery_artifact_id)):
            raise ValueError("Mutation requires a saved plan and acknowledged remote artifact ID")
        prepared = prepare(digests=digests, evidence=evidence, policy=policy, commit=commit, version=version,
                           ref_type=ref_type, ref_name=ref_name, registry=registry, evidence_verifier=evidence_verifier,
                           runtime_config=runtime_config)
        if prepare_only:
            atomic_json(output / "recovery-plan.json", prepared)
            report.update(passed=True, prepared=True)
            return report
        plan_bytes = plan.read_bytes() if plan is not None else b"null"
        if json.loads(plan_bytes) != prepared:
            raise ValueError("A saved recovery plan matching all current inputs and prior aliases is required")
        report.update(recovery_plan=prepared, recovery_plan_sha256=hashlib.sha256(plan_bytes).hexdigest())
        # The complete snapshot precedes even immutable index writes. The workflow
        # has already acknowledged uploading its unchanged plan to remote artifacts.
        journal.checkpoint(report, "recovery_snapshot_verified")
        stage = "immutable-indexes"
        for component in COMPONENTS:
            subject = prepared["components"][component]
            name, sources, immutable = subject["image"], subject["platforms"], subject["immutable_before"]
            existing = next((value for value in immutable.values() if value), None)
            missing = [name + ":" + tag for tag, value in immutable.items() if value is None]
            if missing:
                inputs = ([name + "@" + existing] if existing else
                          [name + "@" + sources[platform] for platform in PLATFORMS])
                journal.checkpoint(report, "immutable_write_intent", component=component, tags=missing, sources=inputs)
                _create(runner, missing, inputs)
            current = registry.manifest(name, "sha-" + commit)
            if current is None or index_sources(current["document"]) != sources:
                raise ValueError("Written immutable index does not match the qualified platforms")
            for tag in immutable:
                actual = registry.manifest(name, tag)
                if actual is None or actual["digest"] != current["digest"]:
                    raise ValueError("Immutable release tags do not identify one exact index")
            report["components"][component] = {"image": name, "index_digest": current["digest"], "platforms": sources}
            journal.checkpoint(report, "immutable_verified", component=component, digest=current["digest"])
        release_set = {"schema_version": 2, "commit": commit, "version": version,
                       "components": report["components"], "external_dependencies": prepared["external_dependencies"],
                       "deployment_input": "Use owned indexes and the vendor dependency as one immutable set; aliases are not cross-repository atomic."}
        atomic_json(output / "release-set.json", release_set)
        for component, subject in report["components"].items():
            (output / f"threatlens-{component}.txt").write_text(subject["index_digest"] + "\n")
        # All desired indexes are durable before the first mutable alias write.
        journal.checkpoint(report, "all_desired_indexes_verified")
        for alias in prepared["aliases"]:
            for component in ("postgres", "backend", "web"):
                stage = "alias-precondition"
                name = repository(component)
                before = prepared["components"][component]["previous_aliases"][alias]
                current = registry.manifest(name, alias)
                if (current["digest"] if current else None) != before:
                    raise RegistryError("Alias changed concurrently before promotion")
                desired = report["components"][component]["index_digest"]
                entry = {"component": component, "alias": alias, "before": before, "desired": desired}
                attempted.append(entry)
                report["alias_changes"].append(entry)
                journal.checkpoint(report, "alias_write_intent", **entry)
                stage = "alias-write"
                unverified = entry
                _create(runner, [name + ":" + alias], [name + "@" + desired])
                stage = "alias-readback"
                _verify_alias(registry, report, name, alias, previous=before, expected=desired)
                unverified = None
                entry["verified"] = True
                journal.checkpoint(report, "alias_verified", **entry)
        report["passed"] = True
        journal.checkpoint(report, "finished", passed=True)
        return report
    except JournalFailure:
        report.update(passed=False, journal_failed=True, rollback_complete=False, manual_recovery_required=True)
        return report  # No compensating mutation is allowed without a durable checkpoint.
    except FAILURES as error:
        report.update(passed=False, failed_stage=stage, error=type(error).__name__,
                      error_detail="Release qualification/promotion failed; registry responses withheld")
        try:
            journal.checkpoint(report, "promotion_failed", stage=stage, error=type(error).__name__)
            rollback(report, attempted, registry, runner, journal, unverified=unverified)
            if not report["rollback_complete"]:
                report["manual_recovery_required"] = True
        except JournalFailure:
            report.update(journal_failed=True, rollback_complete=False, manual_recovery_required=True)
            return report
        except PromotionInterrupted:
            report.update(rollback_complete=False, manual_recovery_required=True)
    try:
        journal.checkpoint(report, "finished", passed=report["passed"])
    except (JournalFailure, PromotionInterrupted):
        report.update(passed=False, rollback_complete=False, manual_recovery_required=True)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--digests", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--policy", type=Path, default=Path("config/security/vulnerability-exceptions.json"))
    parser.add_argument("--runtime-config", type=Path, default=CONFIG)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--ref-type", required=True)
    parser.add_argument("--ref-name", required=True)
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--recovery-artifact-id")
    args = parser.parse_args()
    if not args.prepare_only and (args.plan is None or not re.fullmatch(r"[1-9][0-9]*", args.recovery_artifact_id or "")):
        parser.error("Promotion requires --plan and the acknowledged recovery artifact ID")
    with termination_signals():
        report = promote(**vars(args))
    if report["passed"] and not args.prepare_only and (destination := os.environ.get("GITHUB_OUTPUT")):
        with open(destination, "a") as output:
            output.writelines(component + "-digest=" + subject["index_digest"] + "\n"
                              for component, subject in report["components"].items())
    print("Three-image release promotion " + ("prepared" if report.get("prepared") else "passed" if report["passed"] else "FAILED; inspect retained promotion evidence"))
    return int(not report["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
