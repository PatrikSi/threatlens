from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from copy import deepcopy
from io import StringIO
from pathlib import Path
from unittest.mock import call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from security import promote_images as release
from security.image_registry import COMPONENTS, RegistryError, TransientRegistryError, repository
from security_image_fixtures import COMMIT, VERSION, digest, write_set


def index(sources):
    document = {"schemaVersion": 2, "manifests": [
        {"digest": value, "platform": {"os": platform.split("/")[0], "architecture": platform.split("/")[1]}}
        for platform, value in sources.items()]}
    return {"document": document, "digest": digest(json.dumps(document, sort_keys=True))}


class RegistryModel:
    def __init__(self, sources, existing=True):
        self.sources, self.manifests, self.writes = sources, {}, []
        self.fail_tag = self.read_failure = self.concurrent_change = self.restore_failure = None
        self.fail_after_write = False
        self.failed = False
        self.version = VERSION
        for component in COMPONENTS:
            old = index({platform: digest("old" + component + platform) for platform in release.PLATFORMS})
            self.manifests[(repository(component), old["digest"])] = old
            if existing:
                for alias in ("main", "latest"):
                    self.manifests[(repository(component), alias)] = old

    def manifest(self, name, reference):
        if (name, reference) == self.read_failure:
            raise RegistryError("Synthetic registry access uncertainty")
        return deepcopy(self.manifests.get((name, reference)))

    def platform_subject(self, component, identity, platform):
        if self.sources[component][platform] != identity:
            raise RegistryError("Synthetic platform mismatch")
        return {"app_version": self.version, "vcs_ref": COMMIT}

    def run(self, command, **kwargs):
        self.writes.append(command)
        tags, sources = [], []
        parts = iter(command[4:])
        for part in parts:
            if part == "--tag":
                tags.append(next(parts))
            else:
                sources.append(part)
        name = tags[0].rsplit(":", 1)[0]
        if len(sources) == 1:
            current = self.manifests[(name, sources[0].rsplit("@", 1)[1])]
        else:
            component = name.rsplit("-", 1)[1]
            current = index(self.sources[component])
        failure = self.fail_tag in tags and not self.failed
        if self.restore_failure in tags and self.failed:
            return subprocess.CompletedProcess(command, 1, "synthetic-private-diagnostic", "")
        if not failure or self.fail_after_write:
            self.manifests[(name, current["digest"])] = current
            for tag in tags:
                self.manifests[(name, tag.rsplit(":", 1)[1])] = current
        if failure:
            self.failed = True
            if self.concurrent_change:
                component, alias = self.concurrent_change
                changed = index({platform: digest("external" + platform) for platform in release.PLATFORMS})
                self.manifests[(repository(component), alias)] = changed
            return subprocess.CompletedProcess(command, 1, "synthetic-private-diagnostic", "")
        return subprocess.CompletedProcess(command, 0, "", "")


class PromotionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.digests, self.evidence, self.policy, self.sources = write_set(self.root)
        self.registry = RegistryModel(self.sources)
        self.original = deepcopy(self.registry.manifests)

    def tearDown(self):
        self.temporary.cleanup()

    def arguments(self):
        return {"digests": self.digests, "evidence": self.evidence, "policy": self.policy,
                "output": self.root / "out", "commit": COMMIT, "version": VERSION,
                "ref_type": "branch", "ref_name": "main", "registry": self.registry, "runner": self.registry.run,
                "recovery_artifact_id": "123", "runtime_config": self.root / "runtime-images.json"}  # Synthetic acknowledged artifact, never a remote upload claim.

    def prepare(self):
        return release.promote(**self.arguments(), prepare_only=True)

    def promote(self, **kwargs):
        prepared = self.prepare()
        if not prepared["passed"]:
            return prepared
        return release.promote(**(self.arguments() | kwargs), plan=self.root / "out/recovery-plan.json")

    def test_six_owned_subjects_promote_with_one_immutable_vendor_dependency(self):
        result = self.promote()
        self.assertTrue(result["passed"])
        self.assertEqual(set(result["components"]), set(COMPONENTS))
        self.assertFalse(result["aliases_atomic"])
        self.assertEqual(len(result["alias_changes"]), 6)
        self.assertEqual([row["component"] for row in result["alias_changes"][:3]], ["postgres", "backend", "web"])
        self.assertEqual(set(json.loads((self.root / "out/release-set.json").read_text())["components"]), set(COMPONENTS))
        cohort = json.loads((self.root / "out/release-set.json").read_text())
        external = cohort["external_dependencies"]["redis"]
        self.assertFalse(external["managed_by_threatlens"])
        self.assertEqual(set(external["subjects"]), set(release.PLATFORMS))
        self.assertTrue(all("redis" not in " ".join(command) for command in self.registry.writes))

    def test_missing_vendor_platform_stops_every_owned_write(self):
        folder = self.evidence / "upstream-redis-linux-arm64"
        (folder / "sbom.spdx.json").unlink()
        self.assertFalse(self.promote()["passed"])
        self.assertEqual(self.registry.writes, [])

    def test_vendor_fixable_findings_cannot_borrow_an_old_passing_inventory(self):
        path = self.evidence / "upstream-redis-linux-amd64/scan.json"
        scan = json.loads(path.read_text())
        scan["Results"] = [{"Target": "vendor-runtime", "Vulnerabilities": [{"VulnerabilityID": "CVE-2026-0001",
            "PkgName": "synthetic", "InstalledVersion": "1", "FixedVersion": "2", "Severity": "CRITICAL"}]}]
        path.write_text(json.dumps(scan))
        self.assertFalse(self.promote()["passed"])
        self.assertEqual(self.registry.writes, [])

    def test_changed_vendor_config_invalidates_the_acknowledged_prewrite_plan(self):
        self.assertTrue(self.prepare()["passed"])
        path = self.root / "runtime-images.json"
        path.write_text(path.read_text() + "\n")
        result = release.promote(**self.arguments(), plan=self.root / "out/recovery-plan.json")
        self.assertFalse(result["passed"])
        self.assertEqual(self.registry.writes, [])

    def test_missing_or_malformed_platform_digest_aborts_before_any_write(self):
        (self.digests / "postgres-linux-arm64.txt").unlink()
        self.assertFalse(self.promote()["passed"])
        self.assertEqual(self.registry.writes, [])

    def test_changed_immutable_tag_cannot_be_overwritten(self):
        old = self.original[(repository("backend"), "main")]
        self.registry.manifests[(repository("backend"), "sha-" + COMMIT)] = old
        self.assertFalse(self.promote()["passed"])
        self.assertEqual(self.registry.writes, [])

    def test_registry_read_uncertainty_is_not_bootstrap_absence(self):
        self.registry.read_failure = (repository("backend"), "latest")
        self.assertFalse(self.promote()["passed"])
        self.assertEqual(self.registry.writes, [])

    def promote_with_readbacks(self, responses, *, write_number=1):
        key = (repository("postgres"), "main")
        tag = ":".join(key)
        manifest = self.registry.manifest

        def observe(name, reference):
            if (name, reference) == key and responses and sum(tag in cmd for cmd in self.registry.writes) == write_number:
                value = responses.pop(0)
                if isinstance(value, RegistryError):
                    raise value
                return value
            return manifest(name, reference)

        with patch.object(self.registry, "manifest", observe), patch.object(release.time, "sleep") as sleep:
            result = self.promote()
        self.assertEqual(responses, [])
        return result, sleep.call_args_list, [cmd for cmd in self.registry.writes if tag in cmd]

    def test_stale_and_transient_reads_retry_only_verification(self):
        for existing in (True, False):
            with self.subTest(existing=existing):
                self.registry = RegistryModel(self.sources, existing=existing)
                old = self.registry.manifest(repository("postgres"), "main")
                result, delays, writes = self.promote_with_readbacks([old, TransientRegistryError("private"), old])
                self.assertTrue(result["passed"])
                self.assertEqual(delays, [call(1), call(2), call(4)])
                self.assertEqual(len(writes), 1)
                self.assertEqual([row["observation"] for row in result["alias_readbacks"]],
                                 ["previous", "transient_read_error", "previous"])
                self.assertNotIn("private", json.dumps(result))

    def test_exhausted_stale_reads_abort_and_restore_the_written_alias(self):
        old = self.original[(repository("postgres"), "main")]
        result, delays, writes = self.promote_with_readbacks([old] * 4)
        self.assertFalse(result["passed"])
        self.assertEqual(result["failed_stage"], "alias-readback")
        self.assertTrue(result["rollback_complete"])
        self.assertEqual(delays, [call(1), call(2), call(4)])
        self.assertEqual(len(writes), 2)
        self.assertEqual(result["rollback"][0]["status"], "restored_verified")
        self.assertEqual(self.registry.manifest(repository("postgres"), "main"), old)

    def test_missing_alias_after_write_requires_a_verified_digest(self):
        result, delays, writes = self.promote_with_readbacks([None])
        self.assertTrue(result["passed"])
        self.assertEqual(result["alias_readbacks"][0]["observation"], "absent")
        self.assertEqual(delays, [call(1)])
        self.assertEqual(len(writes), 1)

    def test_still_stale_at_rollback_requires_manual_verification(self):
        old = self.original[(repository("postgres"), "main")]
        result, _, writes = self.promote_with_readbacks([old] * 5)
        self.assertFalse(result["passed"])
        self.assertFalse(result["rollback_complete"])
        self.assertTrue(result["manual_recovery_required"])
        self.assertEqual(result["rollback"][0]["status"], "previous_state_unconfirmed")
        self.assertEqual(len(writes), 1)

    def test_uncertain_write_and_stale_rollback_read_cannot_certify_recovery(self):
        self.registry.fail_tag = repository("postgres") + ":main"
        self.registry.fail_after_write = True
        old = self.original[(repository("postgres"), "main")]
        result, delays, writes = self.promote_with_readbacks([old])
        self.assertFalse(result["passed"])
        self.assertEqual(result["failed_stage"], "alias-write")
        self.assertFalse(result["rollback_complete"])
        self.assertTrue(result["manual_recovery_required"])
        self.assertEqual(delays, [])
        self.assertEqual(len(writes), 1)

    def test_permanent_read_failure_aborts_immediately(self):
        result, delays, writes = self.promote_with_readbacks([RegistryError("private")])
        self.assertFalse(result["passed"])
        self.assertTrue(result["rollback_complete"])
        self.assertEqual(delays, [])
        self.assertEqual(len(writes), 2)
        self.assertNotIn("private", json.dumps(result))

    def test_concurrent_digest_aborts_without_retry_or_restore(self):
        key = (repository("postgres"), "main")
        changed = index({platform: digest("external" + platform) for platform in release.PLATFORMS})

        def competing_writer(command, **kwargs):
            outcome = self.registry.run(command, **kwargs)
            if ":".join(key) in command:
                self.registry.manifests[key] = changed
            return outcome

        with patch.object(release.time, "sleep") as sleep:
            result = self.promote(runner=competing_writer)
        self.assertFalse(result["passed"])
        self.assertFalse(result["rollback_complete"])
        self.assertEqual(result["alias_readbacks"][0]["observation"], "unexpected")
        self.assertEqual(result["rollback"][0]["status"], "not_restored_concurrent_change")
        sleep.assert_not_called()
        self.assertEqual(sum(":".join(key) in cmd for cmd in self.registry.writes), 1)

    def test_restore_verification_retries_a_stale_read_without_repeating_the_restore(self):
        self.registry.fail_tag = repository("backend") + ":main"
        self.registry.fail_after_write = True
        result, delays, writes = self.promote_with_readbacks([index(self.sources["postgres"])], write_number=2)
        self.assertFalse(result["passed"])
        self.assertTrue(result["rollback_complete"])
        self.assertEqual(delays, [call(1)])
        self.assertEqual(len(writes), 2)

    def test_every_known_alias_restores_after_uncertain_partial_second_group_failure(self):
        self.registry.fail_tag = repository("backend") + ":latest"
        self.registry.fail_after_write = True
        result = self.promote()
        self.assertFalse(result["passed"])
        self.assertEqual(result["failed_stage"], "alias-write")
        self.assertTrue(result["rollback_complete"])
        self.assertEqual(len(result["rollback"]), 5)
        for component in COMPONENTS:
            for alias in ("main", "latest"):
                self.assertEqual(self.registry.manifest(repository(component), alias), self.original[(repository(component), alias)])
        self.assertNotIn("synthetic-private-diagnostic", json.dumps(result))

    def test_bootstrap_partial_aliases_remain_explicit_failed_incomplete_rollback(self):
        self.registry = RegistryModel(self.sources, existing=False)
        self.registry.fail_tag = repository("web") + ":main"
        self.registry.fail_after_write = True
        result = self.promote()
        self.assertFalse(result["passed"])
        self.assertFalse(result["rollback_complete"])
        self.assertEqual({row["status"] for row in result["rollback"]}, {"new_alias_retained_no_safe_tag_only_delete"})
        self.assertTrue(all("delete" not in command for command in self.registry.writes))

    def test_concurrent_alias_change_is_not_clobbered_by_rollback(self):
        self.registry.fail_tag = repository("backend") + ":latest"
        self.registry.concurrent_change = ("backend", "main")
        result = self.promote()
        self.assertFalse(result["rollback_complete"])
        self.assertTrue(any(row["status"] == "not_restored_concurrent_change" for row in result["rollback"]))

    def test_restore_failure_cannot_report_success(self):
        self.registry.fail_tag = repository("backend") + ":latest"
        self.registry.restore_failure = repository("postgres") + ":latest"
        result = self.promote()
        self.assertFalse(result["passed"])
        self.assertFalse(result["rollback_complete"])

    def test_platform_build_version_mismatch_aborts_before_any_write(self):
        self.registry.version = "2.2.0"
        self.assertFalse(self.promote()["passed"])
        self.assertEqual(self.registry.writes, [])

    def test_scan_hash_or_new_fixable_vulnerability_cannot_borrow_passing_inventory(self):
        folder = self.evidence / "image-security-postgres-linux-amd64"
        scan = json.loads((folder / "scan.json").read_text())
        scan["Results"] = [{"Target": "synthetic", "Vulnerabilities": [{"VulnerabilityID": "CVE-2026-0001",
            "PkgName": "synthetic", "InstalledVersion": "1.0", "FixedVersion": "1.1", "Severity": "CRITICAL"}]}]
        (folder / "scan.json").write_text(json.dumps(scan))
        self.assertFalse(self.promote()["passed"])
        self.assertEqual(self.registry.writes, [])

    def test_prepare_is_read_only_and_snapshots_every_prior_alias_and_qualified_source(self):
        self.assertTrue(self.prepare()["passed"])
        self.assertEqual(self.registry.writes, [])
        plan = json.loads((self.root / "out/recovery-plan.json").read_text())
        for component in COMPONENTS:
            item = plan["components"][component]
            self.assertEqual(item["platforms"], self.sources[component])
            self.assertEqual(item["desired_immutable_reference"], repository(component) + ":sha-" + COMMIT)
            self.assertEqual(set(item["previous_aliases"]), {"main", "latest"})
            self.assertEqual(set(item["evidence_sha256"]), set(release.PLATFORMS))

    def test_missing_or_changed_saved_plan_prevents_every_registry_write(self):
        self.assertFalse(release.promote(**self.arguments())["passed"])
        self.assertEqual(self.registry.writes, [])
        self.assertTrue(self.prepare()["passed"])
        self.registry.manifests[(repository("postgres"), "main")] = index(self.sources["postgres"])
        result = release.promote(**self.arguments(), plan=self.root / "out/recovery-plan.json")
        self.assertFalse(result["passed"])
        self.assertEqual(self.registry.writes, [])

    def test_every_registry_write_has_a_durable_intent_and_complete_snapshot(self):
        def verify_before_write(command, **kwargs):
            durable = json.loads((self.root / "out/promotion.json").read_text())
            self.assertEqual(set(durable["recovery_plan"]["components"]), set(COMPONENTS))
            self.assertIn(durable["checkpoints"][-1]["event"], {"immutable_write_intent", "alias_write_intent"})
            if durable["checkpoints"][-1]["event"] == "alias_write_intent":
                self.assertEqual(set(durable["components"]), set(COMPONENTS))
            return self.registry.run(command, **kwargs)
        self.assertTrue(self.promote(runner=verify_before_write)["passed"])
        durable = json.loads((self.root / "out/promotion.json").read_text())
        self.assertTrue(durable["passed"])
        self.assertEqual(durable["checkpoints"][-1]["event"], "finished")

    def test_term_and_int_after_uncertain_write_restore_known_aliases(self):
        for number in (signal.SIGTERM, signal.SIGINT):
            with self.subTest(signal=number):
                self.registry = RegistryModel(self.sources)
                fired = False
                def interrupted(command, signal_number=number, **kwargs):
                    nonlocal fired
                    result = self.registry.run(command, **kwargs)
                    if repository("backend") + ":main" in command and not fired:
                        fired = True
                        os.kill(os.getpid(), signal_number)
                    return result
                with release.termination_signals():
                    result = self.promote(runner=interrupted)
                self.assertFalse(result["passed"])
                self.assertTrue(result["rollback_complete"])
                self.assertEqual(result["error"], "PromotionInterrupted")
                durable = json.loads((self.root / "out/promotion.json").read_text())
                self.assertTrue(durable["rollback_complete"])

    def test_interruption_during_rollback_retains_uncertain_intent_and_stops(self):
        self.registry.fail_tag = repository("backend") + ":main"
        fired = False
        def interrupted(command, **kwargs):
            nonlocal fired
            result = self.registry.run(command, **kwargs)
            if self.registry.failed and repository("postgres") + ":main" in command and not fired:
                fired = True
                raise release.PromotionInterrupted("Synthetic second interruption")
            return result
        result = self.promote(runner=interrupted)
        self.assertFalse(result["passed"])
        self.assertFalse(result["rollback_complete"])
        durable = json.loads((self.root / "out/promotion.json").read_text())
        self.assertEqual(durable["rollback"][-1]["status"], "rollback_interrupted_write_may_have_completed")
        self.assertEqual(len(self.registry.writes), len(COMPONENTS) + 3)  # Owned indexes, two aliases, one restore.

    def test_interruption_before_final_success_checkpoint_still_rolls_back(self):
        fired = False
        def interrupted(path, document):
            nonlocal fired
            if document["checkpoints"][-1]["event"] == "finished" and document["passed"] and not fired:
                fired = True
                raise release.PromotionInterrupted("Synthetic final checkpoint interruption")
            release.atomic_json(path, document)
        result = self.promote(journal_writer=interrupted)
        self.assertFalse(result["passed"])
        self.assertTrue(result["rollback_complete"])
        self.assertEqual(len(result["rollback"]), 2 * len(COMPONENTS))
        durable = json.loads((self.root / "out/promotion.json").read_text())
        self.assertFalse(durable["passed"])
        self.assertTrue(durable["rollback_complete"])

    def test_initial_checkpoint_failure_prevents_all_registry_writes(self):
        def broken(path, document):
            raise OSError("Synthetic storage failure")
        result = self.promote(journal_writer=broken)
        self.assertFalse(result["passed"])
        self.assertTrue(result["journal_failed"])
        self.assertTrue(result["manual_recovery_required"])
        self.assertEqual(self.registry.writes, [])

    def test_failed_post_write_checkpoint_prevents_any_further_or_compensating_write(self):
        def broken(path, document):
            if document["checkpoints"][-1]["event"] == "alias_verified":
                raise OSError("Synthetic storage failure")
            release.atomic_json(path, document)
        result = self.promote(journal_writer=broken)
        self.assertFalse(result["passed"])
        self.assertTrue(result["journal_failed"])
        self.assertEqual(len(self.registry.writes), len(COMPONENTS) + 1)
        durable = json.loads((self.root / "out/promotion.json").read_text())
        self.assertEqual(durable["checkpoints"][-1]["event"], "alias_write_intent")
        self.assertEqual(durable["alias_changes"][-1]["component"], "postgres")
        self.assertFalse(durable["alias_changes"][-1].get("verified", False))

    def test_rollback_intent_checkpoint_failure_prevents_restore_write(self):
        self.registry.fail_tag = repository("backend") + ":main"
        def broken(path, document):
            if document["checkpoints"][-1]["event"] == "rollback_write_intent":
                raise OSError("Synthetic storage failure")
            release.atomic_json(path, document)
        result = self.promote(journal_writer=broken)
        self.assertFalse(result["passed"])
        self.assertTrue(result["journal_failed"])
        self.assertEqual(len(self.registry.writes), len(COMPONENTS) + 2)
        self.assertFalse(result["rollback_complete"])

    def test_atomic_checkpoint_fsyncs_file_and_directory_and_cleans_failed_temporary(self):
        path = self.root / "atomic.json"
        with patch("security.promotion_journal.os.fsync", wraps=os.fsync) as sync:
            release.atomic_json(path, {"before": "safe"})
            self.assertEqual(sync.call_count, 2)
        with patch("security.promotion_journal.os.replace", side_effect=OSError("Synthetic rename failure")), self.assertRaises(OSError):
            release.atomic_json(path, {"after": "unsafe"})
        self.assertEqual(json.loads(path.read_text()), {"before": "safe"})
        self.assertEqual(list(self.root.glob(".journal-*")), [])

    def test_cli_requires_acknowledged_remote_artifact_before_any_registry_access(self):
        arguments = ["promote_images.py", "--digests", str(self.digests), "--evidence", str(self.evidence),
                     "--output", str(self.root / "out"), "--commit", COMMIT, "--version", VERSION,
                     "--ref-type", "branch", "--ref-name", "main", "--plan", str(self.root / "plan.json")]
        with patch.object(sys, "argv", arguments), patch.object(release, "Registry") as registry, redirect_stderr(StringIO()), self.assertRaises(SystemExit) as caught:
            release.main()
        self.assertEqual(caught.exception.code, 2)
        registry.assert_not_called()

    def test_imported_mutation_api_also_requires_acknowledged_remote_artifact(self):
        self.assertTrue(self.prepare()["passed"])
        for value in (None, "", "0", "not-an-artifact", 123):
            with self.subTest(value=value):
                result = release.promote(**(self.arguments() | {"recovery_artifact_id": value}),
                                         plan=self.root / "out/recovery-plan.json")
                self.assertFalse(result["passed"])
                self.assertEqual(self.registry.writes, [])

    def test_rollback_write_also_requires_a_durable_intent_and_records_verification(self):
        self.registry.fail_tag = repository("backend") + ":main"
        self.registry.fail_after_write = True
        def verify_before_write(command, **kwargs):
            durable = json.loads((self.root / "out/promotion.json").read_text())
            self.assertIn(durable["checkpoints"][-1]["event"],
                          {"immutable_write_intent", "alias_write_intent", "rollback_write_intent"})
            return self.registry.run(command, **kwargs)
        result = self.promote(runner=verify_before_write)
        self.assertFalse(result["passed"])
        self.assertTrue(result["rollback_complete"])
        self.assertTrue(any(event["event"] == "rollback_write_intent" for event in result["checkpoints"]))
        self.assertTrue(any(row["status"] == "restored_verified" for row in result["rollback"]))


if __name__ == "__main__":
    unittest.main()
