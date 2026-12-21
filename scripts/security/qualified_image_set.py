#!/usr/bin/env python3
"""Select a complete immutable image cohort only with original main provenance."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import signal
import subprocess
import tempfile
import time

try:
    from .image_registry import COMPONENTS, DIGEST, Registry, RegistryError, repository
    from .promotion_plan import PLATFORMS, index_sources
except ImportError:
    from image_registry import COMPONENTS, DIGEST, Registry, RegistryError, repository
    from promotion_plan import PLATFORMS, index_sources

REPO = "PatrikSi/threatlens"
SOURCE = "https://github.com/" + REPO
REF = "refs/heads/main"
WORKFLOW = ".github/workflows/publish-images.yml"
SIGNER = SOURCE + "/" + WORKFLOW + "@" + REF
ISSUER = "https://token.actions.githubusercontent.com"
PREDICATE = "https://slsa.dev/provenance/v1"
REPO_ID, OWNER_ID = "1167238600", "103253369"
MAX_BYTES = 4 * 1024 * 1024


def sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def context(commit: str, version: str, ref_type: str, ref_name: str) -> dict:
    if (not re.fullmatch(r"[a-f0-9]{40}", commit) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version)
            or (ref_type, ref_name) not in {("branch", "main"), ("tag", "v" + version)}):
        raise ValueError("An exact source/version and matching main or version-tag context are required")
    return dict(commit=commit, version=version, ref_type=ref_type, ref_name=ref_name)


def bounded_command(command: list[str], *, timeout=90, limit=MAX_BYTES) -> bytes:
    deadline, output, total = time.monotonic() + timeout, bytearray(), 0
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True) as process:
        try:
            with selectors.DefaultSelector() as streams:
                streams.register(process.stdout, selectors.EVENT_READ, True)
                streams.register(process.stderr, selectors.EVENT_READ, False)
                while streams.get_map():
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError("Provenance verification exceeded its time budget")
                    for key, _event in streams.select(min(remaining, .2)):
                        data = os.read(key.fileobj.fileno(), 65536)
                        if not data:
                            streams.unregister(key.fileobj)
                            continue
                        total += len(data)
                        if total > limit:
                            raise ValueError("Provenance verifier exceeded its output budget")
                        if key.data:
                            output.extend(data)
            if process.wait(timeout=max(.01, deadline - time.monotonic())) != 0:
                raise ValueError("Original main provenance verification failed; output withheld")
        finally:
            if process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait(timeout=5)
    return bytes(output)


def certificate_policy(commit: str) -> dict:
    return {"issuer": ISSUER, "subjectAlternativeName": SIGNER, "runnerEnvironment": "github-hosted",
            "buildSignerURI": SIGNER, "buildSignerDigest": commit, "buildConfigURI": SIGNER,
            "buildConfigDigest": commit, "sourceRepositoryURI": SOURCE, "sourceRepositoryDigest": commit,
            "sourceRepositoryRef": REF, "sourceRepositoryIdentifier": REPO_ID,
            "sourceRepositoryOwnerURI": "https://github.com/PatrikSi", "sourceRepositoryOwnerIdentifier": OWNER_ID,
            "githubWorkflowSHA": commit, "githubWorkflowRepository": REPO, "githubWorkflowRef": REF}


def statement_policy(image: str, commit: str, trigger="push") -> dict:
    name, digest = image.split("@")
    return {"subject": [{"name": name, "digest": {"sha256": digest.removeprefix("sha256:")}}],
            "workflow": {"path": WORKFLOW, "ref": REF, "repository": SOURCE},
            "dependencies": [{"digest": {"gitCommit": commit}, "uri": "git+" + SOURCE + "@" + REF}],
            "builder": SIGNER, "github": {"event_name": trigger, "repository_id": REPO_ID,
                "repository_owner_id": OWNER_ID, "runner_environment": "github-hosted"}}


def verified_claims(raw: bytes, image: str, commit: str) -> list:
    rows, claims = json.loads(raw), []
    if not isinstance(rows, list) or not 1 <= len(rows) <= 16:
        raise ValueError("A bounded successful original provenance result is required")
    policy = certificate_policy(commit)
    for row in rows:
        result = row["verificationResult"]
        certificate = result["signature"]["certificate"]
        statement, timestamps = result["statement"], result["verifiedTimestamps"]
        invocation = certificate["runInvocationURI"]
        trigger = certificate.get("buildTrigger")
        if (any(certificate.get(key) != value for key, value in policy.items())
                or trigger not in {"push", "workflow_dispatch"} or certificate.get("githubWorkflowTrigger") != trigger
                or not re.fullmatch(re.escape(SOURCE) + r"/actions/runs/[1-9][0-9]*/attempts/[1-9][0-9]*", invocation)
                or not isinstance(timestamps, list) or not 1 <= len(timestamps) <= 16
                or statement.get("_type") != "https://in-toto.io/Statement/v1" or statement.get("predicateType") != PREDICATE):
            raise ValueError("Certificate-derived original main identity or statement type differs")
        definition, details = statement["predicate"]["buildDefinition"], statement["predicate"]["runDetails"]
        actual = {"subject": statement["subject"], "workflow": definition["externalParameters"]["workflow"],
                  "dependencies": definition["resolvedDependencies"], "builder": details["builder"]["id"],
                  "github": definition["internalParameters"]["github"]}
        if (actual != statement_policy(image, commit, trigger) or definition.get("buildType") != "https://actions.github.io/buildtypes/workflow/v1"
                or details["metadata"].get("invocationId") != invocation):
            raise ValueError("Verified statement subject/source does not bind the selected original main image")
        claims.append({"certificate": {**policy, "buildTrigger": trigger, "githubWorkflowTrigger": trigger,
                                      "runInvocationURI": invocation}, "statement": actual,
                       "statement_sha256": sha(json.dumps(statement, sort_keys=True).encode()),
                       "verified_timestamp_count": len(timestamps)})
    return claims


def verify_provenance(image: str, commit: str, *, runner=bounded_command) -> dict:
    command = ["gh", "attestation", "verify", "oci://" + image, "--bundle-from-oci", "--repo", REPO,
        "--cert-identity", SIGNER, "--cert-oidc-issuer", ISSUER, "--signer-digest", commit,
        "--source-digest", commit, "--source-ref", REF, "--deny-self-hosted-runners",
        "--predicate-type", PREDICATE, "--format", "json"]
    raw = runner(command)
    if not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
        raise ValueError("Malformed or excessive provenance verifier output")
    return {"subject": image, "raw_verification_sha256": sha(raw), "claims": verified_claims(raw, image, commit)}


def validate_provenance(proof: dict, image: str, commit: str) -> None:
    if (proof.get("subject") != image or not re.fullmatch(r"[a-f0-9]{64}", proof.get("raw_verification_sha256", ""))
            or not isinstance(proof.get("claims"), list) or not 1 <= len(proof["claims"]) <= 16):
        raise ValueError("Original main provenance receipt is incomplete")
    for claim in proof["claims"]:
        cert = claim["certificate"]
        if (any(cert.get(key) != value for key, value in certificate_policy(commit).items())
                or cert.get("buildTrigger") not in {"push", "workflow_dispatch"}
                or cert.get("githubWorkflowTrigger") != cert["buildTrigger"]
                or not re.fullmatch(re.escape(SOURCE) + r"/actions/runs/[1-9][0-9]*/attempts/[1-9][0-9]*", cert.get("runInvocationURI", ""))
                or claim["statement"] != statement_policy(image, commit, cert["buildTrigger"])
                or not re.fullmatch(r"[a-f0-9]{64}", claim.get("statement_sha256", ""))
                or type(claim.get("verified_timestamp_count")) is not int or not 1 <= claim["verified_timestamp_count"] <= 16):
            raise ValueError("Saved original main provenance identity/source differs")


def resolve(*, commit: str, version: str, ref_type: str, ref_name: str, registry, verifier=verify_provenance) -> dict:
    identity = context(commit, version, ref_type, ref_name)
    indexes = {name: registry.manifest(repository(name), "sha-" + commit) for name in COMPONENTS}
    missing = [name for name, value in indexes.items() if value is None]
    result = {"schema_version": 1, "passed": True, **identity, "reuse": not missing, "components": {}}
    if missing:
        if len(missing) != len(COMPONENTS) or ref_type != "branch":
            raise ValueError("A complete full-commit image cohort is required; partial/error/tag misses cannot build")
        if any(registry.manifest(repository(name), "sha-" + commit[:7]) is not None for name in COMPONENTS):
            raise ValueError("A shorthand image alias exists without the complete full-commit cohort")
        return {**result, "absence": {name: "registry_http_404" for name in COMPONENTS}}
    for component, index in indexes.items():
        image, selected = repository(component), index_sources(index["document"])
        if not DIGEST.fullmatch(index["digest"]):
            raise ValueError("Full-commit index digest is malformed")
        for alias in ["sha-" + commit[:7]] + ([ref_name, version] if ref_type == "tag" else []):
            current = registry.manifest(image, alias)
            if current is not None and current["digest"] != index["digest"]:
                raise ValueError("Existing full/short/version immutable image indexes disagree")
        row = {"image": image, "index_digest": index["digest"], "platforms": {}, "provenance": {"platforms": {}}}
        for platform, digest in selected.items():
            subject = registry.platform_subject(component, digest, platform)
            if (subject.get("app_version") != version or subject.get("vcs_ref") != commit
                    or subject.get("component") != component or subject.get("platform") != platform
                    or subject.get("image") != image + "@" + digest or not DIGEST.fullmatch(subject.get("config_digest", ""))):
                raise ValueError("Selected immutable platform configuration differs from source/version")
            row["platforms"][platform] = {"digest": digest, "config_digest": subject["config_digest"]}
        row["provenance"]["index"] = verifier(image + "@" + index["digest"], commit)
        for platform, subject in row["platforms"].items():
            row["provenance"]["platforms"][platform] = verifier(image + "@" + subject["digest"], commit)
        result["components"][component] = row
    validate_receipt(result, **identity)
    return result


def validate_receipt(record: dict, **identity) -> None:
    if (record.get("schema_version") != 1 or record.get("passed") is not True
            or type(record.get("reuse")) is not bool or any(record.get(key) != value for key, value in identity.items())):
        raise ValueError("Image-selection receipt differs from the requested source context")
    if not record["reuse"]:
        if (identity["ref_type"] != "branch" or record.get("components") != {}
                or record.get("absence") != {name: "registry_http_404" for name in COMPONENTS}):
            raise ValueError("Fresh builds require complete authenticated-registry absence on main")
        return
    if set(record.get("components", {})) != set(COMPONENTS):
        raise ValueError("Image reuse requires all three complete owned families")
    for component, row in record["components"].items():
        image = repository(component)
        if (row.get("image") != image or not DIGEST.fullmatch(row.get("index_digest", ""))
                or set(row.get("platforms", {})) != set(PLATFORMS)
                or set(row["provenance"].get("platforms", {})) != set(PLATFORMS)):
            raise ValueError("Image selection lacks a complete two-platform index")
        validate_provenance(row["provenance"]["index"], image + "@" + row["index_digest"], identity["commit"])
        for platform, selected in row["platforms"].items():
            if any(not DIGEST.fullmatch(selected.get(key, "")) for key in ("digest", "config_digest")):
                raise ValueError("Image selection contains a malformed exact platform/config digest")
            validate_provenance(row["provenance"]["platforms"][platform], image + "@" + selected["digest"], identity["commit"])


def select_platform(receipt: Path, *, commit: str, version: str, ref_type: str, ref_name: str,
                    component: str, platform: str, built_digest: str) -> str:
    if receipt.is_symlink() or not receipt.is_file() or receipt.stat().st_size > MAX_BYTES:
        raise ValueError("A bounded regular image-selection receipt is required")
    record = json.loads(receipt.read_text())
    validate_receipt(record, **context(commit, version, ref_type, ref_name))
    if component not in COMPONENTS or platform not in PLATFORMS:
        raise ValueError("Unsupported selected image lane")
    if record["reuse"]:
        if built_digest:
            raise ValueError("A reused immutable cohort cannot be replaced by newly built bytes")
        return record["components"][component]["platforms"][platform]["digest"]
    if not DIGEST.fullmatch(built_digest):
        raise ValueError("A fresh main build must provide its actual exact platform digest")
    return built_digest


def write_receipt(path: Path, record: dict) -> None:
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise ValueError("Image-selection output cannot traverse symlinks")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(json.dumps(record, indent=2) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("commit", "version", "ref-type", "ref-name"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = vars(parser.parse_args())
    output = args.pop("output")
    try:
        write_receipt(output, {"schema_version": 1, "passed": False, "reuse": False, **args})
        result = resolve(**args, registry=Registry())
        write_receipt(output, result)
        if target := os.environ.get("GITHUB_OUTPUT"):
            with open(target, "a") as stream:
                stream.write("reuse=" + str(result["reuse"]).lower() + "\n")
        print("Qualified image set: " + ("reuse verified original main cohort" if result["reuse"] else "all full-commit indexes absent; fresh main build required"))
        return 0
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RegistryError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Qualified image selection failed: {type(error).__name__}; responses withheld\n")


if __name__ == "__main__":
    main()
