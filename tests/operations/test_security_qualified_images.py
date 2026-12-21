"""Immutable reuse requires complete indexes and original hosted-main provenance."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from security import qualified_image_set as module

COMMIT, VERSION = "a" * 40, "2.3.0"
CONTEXT = dict(commit=COMMIT, version=VERSION, ref_type="tag", ref_name="v" + VERSION)


def digest(value):
    return "sha256:" + hashlib.sha256(value.encode()).hexdigest()


def output(image, commit=COMMIT, trigger="push"):
    policy = module.statement_policy(image, commit, trigger)
    invocation = module.SOURCE + "/actions/runs/123/attempts/1"
    return [{"verificationResult": {"signature": {"certificate": {**module.certificate_policy(commit),
        "buildTrigger": trigger, "githubWorkflowTrigger": trigger, "runInvocationURI": invocation}},
        "verifiedTimestamps": [{"type": "Tlog", "timestamp": "2026-12-21T07:51:33Z"}],
        "statement": {"_type": "https://in-toto.io/Statement/v1", "predicateType": module.PREDICATE,
            "subject": policy["subject"], "predicate": {"buildDefinition": {
                "buildType": "https://actions.github.io/buildtypes/workflow/v1",
                "externalParameters": {"workflow": policy["workflow"]}, "resolvedDependencies": policy["dependencies"],
                "internalParameters": {"github": policy["github"]}},
                "runDetails": {"builder": {"id": policy["builder"]}, "metadata": {"invocationId": invocation}}}}}}]


def proof(image, commit):
    return module.verify_provenance(image, commit, runner=lambda command: json.dumps(output(image, commit)).encode())


class Registry:
    def __init__(self):
        self.indexes = {}
        self.aliases = {}
        self.subject_change = {}
        self.calls = []
        for component in module.COMPONENTS:
            rows = [{"platform": {"os": "linux", "architecture": platform.split("/")[1]},
                     "digest": digest(component + platform)} for platform in module.PLATFORMS]
            self.indexes[component] = {"digest": digest(component + "index"), "document": {"schemaVersion": 2, "manifests": rows}}

    def manifest(self, image, reference):
        self.calls.append((image, reference))
        component = image.rsplit("-", 1)[1]
        if reference == "sha-" + COMMIT:
            return self.indexes[component]
        return self.aliases.get((component, reference))

    def platform_subject(self, component, identity, platform):
        return {"component": component, "platform": platform, "image": module.repository(component) + "@" + identity,
                "config_digest": digest(component + platform + "config"), "app_version": VERSION, "vcs_ref": COMMIT,
                **self.subject_change}


class QualifiedImagesTests(unittest.TestCase):
    def setUp(self):
        self.registry = Registry()

    def resolve(self, **context):
        return module.resolve(**{**CONTEXT, **context}, registry=self.registry, verifier=proof)

    def test_complete_reuse_verifies_nine_exact_original_subjects(self):
        called = []

        def verify(image, commit):
            called.append(image)
            return proof(image, commit)

        record = module.resolve(**CONTEXT, registry=self.registry, verifier=verify)
        self.assertTrue(record["passed"])
        self.assertTrue(record["reuse"])
        self.assertEqual(len(set(called)), 9)
        self.assertEqual(set(record["components"]), set(module.COMPONENTS))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "selection.json"
            module.write_receipt(path, record)
            expected = self.registry.indexes["backend"]["document"]["manifests"][0]["digest"]
            self.assertEqual(module.select_platform(path, **CONTEXT, component="backend", platform="linux/amd64", built_digest=""), expected)
            with self.assertRaises(ValueError):
                module.select_platform(path, **CONTEXT, component="backend", platform="linux/amd64", built_digest=digest("new"))

    def test_main_build_is_allowed_only_when_all_full_indexes_are_genuinely_absent(self):
        self.registry.indexes = dict.fromkeys(module.COMPONENTS)
        record = self.resolve(ref_type="branch", ref_name="main")
        self.assertFalse(record["reuse"])
        self.assertEqual(set(record["absence"]), set(module.COMPONENTS))
        with self.assertRaises(ValueError):
            self.resolve()
        self.registry.aliases["backend", "sha-" + COMMIT[:7]] = {"digest": digest("orphan")}
        with self.assertRaises(ValueError):
            self.resolve(ref_type="branch", ref_name="main")

    def test_partial_absence_registry_errors_and_bad_indexes_never_trigger_build(self):
        self.registry.indexes["backend"] = None
        with self.assertRaises(ValueError):
            self.resolve(ref_type="branch", ref_name="main")
        self.registry = Registry()
        self.registry.indexes["web"]["document"]["manifests"].pop()
        with self.assertRaises(ValueError):
            self.resolve()
        from unittest.mock import patch
        with patch.object(self.registry, "manifest", side_effect=module.RegistryError("offline")), self.assertRaises(module.RegistryError):
            self.resolve(ref_type="branch", ref_name="main")

    def test_full_short_and_existing_version_alias_conflicts_are_rejected(self):
        for alias in ("sha-" + COMMIT[:7], "v" + VERSION, VERSION):
            self.registry.aliases["backend", alias] = {"digest": digest("conflict")}
            with self.subTest(alias=alias), self.assertRaises(ValueError):
                self.resolve()
            self.registry.aliases.clear()

    def test_wrong_version_revision_component_or_config_is_rejected(self):
        for change in ({"app_version": "2.2.0"}, {"vcs_ref": "b" * 40}, {"component": "redis"},
                       {"platform": "linux/arm64"}, {"config_digest": "mutable"}):
            self.registry.subject_change = change
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.resolve()

    def test_certificate_identity_ids_source_hosted_runner_and_original_main_are_mandatory(self):
        image = module.repository("backend") + "@" + digest("leaf")
        for key, value in (("sourceRepositoryIdentifier", "other"), ("sourceRepositoryOwnerIdentifier", "other"),
                           ("issuer", "https://other.invalid"), ("subjectAlternativeName", module.SIGNER.replace("main", "tag")),
                           ("sourceRepositoryRef", "refs/tags/v2.3.0"), ("buildSignerDigest", "b" * 40),
                           ("sourceRepositoryDigest", "b" * 40), ("runnerEnvironment", "self-hosted")):
            rows = output(image)
            rows[0]["verificationResult"]["signature"]["certificate"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                module.verified_claims(json.dumps(rows).encode(), image, COMMIT)

    def test_verified_statement_subject_predicate_and_source_are_double_checked(self):
        image = module.repository("backend") + "@" + digest("leaf")
        for mutate in (lambda result: result["statement"].update(subject=[]),
                       lambda result: result["statement"].update(predicateType="custom/qualification"),
                       lambda result: result.update(verifiedTimestamps=[]),
                       lambda result: result["statement"]["predicate"]["buildDefinition"].update(resolvedDependencies=[]),
                       lambda result: result["statement"]["predicate"]["buildDefinition"]["externalParameters"]["workflow"].update(ref="refs/tags/v2.3.0")):
            rows = output(image)
            mutate(rows[0]["verificationResult"])
            with self.assertRaises(ValueError):
                module.verified_claims(json.dumps(rows).encode(), image, COMMIT)

    def test_only_agreeing_push_or_manual_main_events_can_be_reused(self):
        image = module.repository("backend") + "@" + digest("leaf")
        for trigger in ("push", "workflow_dispatch"):
            raw = json.dumps(output(image, trigger=trigger)).encode()
            receipt = module.verify_provenance(image, COMMIT, runner=lambda command, raw=raw: raw)
            module.validate_provenance(receipt, image, COMMIT)
        for trigger in ("pull_request", "pull_request_target", "schedule", "release"):
            with self.subTest(trigger=trigger), self.assertRaises(ValueError):
                module.verified_claims(json.dumps(output(image, trigger=trigger)).encode(), image, COMMIT)
        for location in ("certificate", "predicate"):
            rows = output(image)
            result = rows[0]["verificationResult"]
            if location == "certificate":
                result["signature"]["certificate"]["githubWorkflowTrigger"] = "workflow_dispatch"
            else:
                result["statement"]["predicate"]["buildDefinition"]["internalParameters"]["github"]["event_name"] = "workflow_dispatch"
            with self.subTest(location=location), self.assertRaises(ValueError):
                module.verified_claims(json.dumps(rows).encode(), image, COMMIT)
        for rows in ([], {}, [{"attestation": {"unverified": "payload"}}]):
            with self.subTest(rows=rows), self.assertRaises((ValueError, KeyError)):
                module.verified_claims(json.dumps(rows).encode(), image, COMMIT)

    def test_standard_verifier_command_has_all_required_nonconflicting_constraints(self):
        image = module.repository("backend") + "@" + digest("leaf")
        calls = []

        def run(command):
            calls.append(command)
            return json.dumps(output(image)).encode()

        module.verify_provenance(image, COMMIT, runner=run)
        command = calls[0]
        for flag, value in (("--repo", module.REPO), ("--cert-identity", module.SIGNER), ("--cert-oidc-issuer", module.ISSUER),
                            ("--source-ref", module.REF), ("--source-digest", COMMIT), ("--signer-digest", COMMIT),
                            ("--predicate-type", module.PREDICATE), ("--format", "json")):
            self.assertEqual(command[command.index(flag) + 1], value)
        self.assertIn("--bundle-from-oci", command)
        self.assertIn("--deny-self-hosted-runners", command)
        self.assertNotIn("--signer-workflow", command)

    def test_saved_receipt_tampering_and_source_context_cannot_select(self):
        record = self.resolve()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "selection.json"
            for change in (lambda value: value.update(passed=False), lambda value: value.update(commit="b" * 40),
                           lambda value: value["components"].pop("web"),
                           lambda value: value["components"]["backend"]["provenance"]["platforms"].pop("linux/arm64")):
                changed = copy.deepcopy(record)
                change(changed)
                module.write_receipt(path, changed)
                with self.assertRaises(ValueError):
                    module.select_platform(path, **CONTEXT, component="backend", platform="linux/amd64", built_digest="")
            self.registry.indexes = dict.fromkeys(module.COMPONENTS)
            fresh_context = {**CONTEXT, "ref_type": "branch", "ref_name": "main"}
            module.write_receipt(path, self.resolve(ref_type="branch", ref_name="main"))
            self.assertEqual(module.select_platform(path, **fresh_context, component="backend", platform="linux/amd64", built_digest=digest("built")), digest("built"))
            with self.assertRaises(ValueError):
                module.select_platform(path, **fresh_context, component="backend", platform="linux/amd64", built_digest="")

    def test_verifier_failures_timeout_and_excess_output_are_bounded_and_private(self):
        with self.assertRaisesRegex(ValueError, "output withheld") as failure:
            module.bounded_command([sys.executable, "-c", "import sys;print('synthetic-secret',file=sys.stderr);raise SystemExit(1)"])
        self.assertNotIn("synthetic-secret", str(failure.exception))
        with self.assertRaises(TimeoutError):
            module.bounded_command([sys.executable, "-c", "import time;time.sleep(2)"], timeout=.1)
        with self.assertRaisesRegex(ValueError, "output budget"):
            module.bounded_command([sys.executable, "-c", "print('x'*10000)"], limit=128)


if __name__ == "__main__":
    unittest.main()
