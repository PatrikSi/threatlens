import importlib.util
import json
import re
import shlex
from pathlib import Path

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def browser_runner():
    spec = importlib.util.spec_from_file_location(
        "browser_server_runner", ROOT / "web/browser/server/run.py"
    )
    assert spec and spec.loader
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    return runner


def test_browser_docker_image_follows_the_exact_playwright_pin(browser_runner, monkeypatch, tmp_path):
    manifest = json.loads((ROOT / "web/package.json").read_text())
    version = manifest["devDependencies"]["@playwright/test"]
    assert browser_runner.playwright_image() == f"mcr.microsoft.com/playwright:v{version}-noble"

    monkeypatch.setattr(browser_runner, "ROOT", tmp_path)
    (tmp_path / "web").mkdir()
    for version in ("1.64.1", "2.0.0"):
        (tmp_path / "web/package.json").write_text(json.dumps({
            "devDependencies": {"@playwright/test": version},
        }))
        assert browser_runner.playwright_image() == f"mcr.microsoft.com/playwright:v{version}-noble"


@pytest.mark.parametrize("version", (None, "^1.64.1", "~1.64.1", "latest", "1.64", "1.64.1-rc.1"))
def test_browser_docker_image_rejects_unpinned_versions(browser_runner, monkeypatch, tmp_path, version):
    monkeypatch.setattr(browser_runner, "ROOT", tmp_path)
    (tmp_path / "web").mkdir()
    (tmp_path / "web/package.json").write_text(json.dumps({
        "devDependencies": {"@playwright/test": version},
    }))

    with pytest.raises(ValueError, match="exact stable version"):
        browser_runner.playwright_image()


def workflow_steps():
    for path in sorted((ROOT / ".github/workflows").glob("*.yml")):
        workflow = yaml.safe_load(path.read_text())
        for job in workflow.get("jobs", {}).values():
            yield from job.get("steps", [])


def test_external_actions_use_immutable_commits():
    actions = [step["uses"] for step in workflow_steps() if "uses" in step]
    assert actions
    for action in actions:
        if action.startswith("./"):
            continue
        _, separator, revision = action.partition("@")
        assert separator and re.fullmatch(r"[0-9a-f]{40}", revision), action


def test_every_image_scan_selects_a_safe_cli_and_preserves_failure_gates():
    scans = []
    for path in sorted((ROOT / ".github/workflows").glob("*.yml")):
        for job in yaml.safe_load(path.read_text()).get("jobs", {}).values():
            steps = job.get("steps", [])
            for index, step in enumerate(steps):
                if step.get("uses", "").startswith("aquasecurity/trivy-action@"):
                    scans.append((step, steps[index + 1:]))
    assert len(scans) >= 3
    blocking = 0
    for step, following in scans:
        options = step["with"]
        version = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", options.get("version", ""))
        assert version, "Select the CLI explicitly; the action's bundled default can be vulnerable."
        assert tuple(map(int, version.groups())) >= (0, 76, 2)
        if options.get("format") in {"json", "spdx-json"}:
            # Inventory/SBOM capture retains every severity; its subsequent
            # validator, tested with vulnerable fixtures, owns the failure gate.
            validators = [s.get("run", "") for s in following
                          if "scripts/security/image_inventory.py" in s.get("run", "")]
            assert validators, "A report-only scan must feed a mandatory policy gate."
            assert any(options["output"] in script for script in validators)
            assert str(options["exit-code"]) == "0"
            assert options["scanners"] == "vuln", "Raw vulnerability evidence must not capture secret scanner matches."
            if options["format"] == "json":
                assert set(options["severity"].split(",")) == {"UNKNOWN", "LOW", "MEDIUM", "HIGH", "CRITICAL"}
                assert options["ignore-unfixed"] is False
                assert options.get("trivyignores") == ""
            continue
        blocking += 1
        assert str(options["exit-code"]) == "1"
        assert set(options["severity"].split(",")) == {"HIGH", "CRITICAL"}
        assert options["ignore-unfixed"] is True
    assert blocking >= 3, "Keep the existing pre-promotion blocking image scans."


def test_registry_attestations_do_not_require_optional_storage_permissions():
    attestations = [
        step for step in workflow_steps()
        if step.get("uses", "").startswith(("actions/attest-build-provenance@", "actions/attest@"))
    ]
    assert attestations
    for step in attestations:
        assert step["with"]["push-to-registry"] is True
        assert step["with"].get("create-storage-record") is False


def test_dependabot_covers_the_actual_docker_build_contexts_and_compose_files():
    config = yaml.safe_load((ROOT / ".github/dependabot.yml").read_text())
    directories = set()
    for update in config["updates"]:
        if update["package-ecosystem"] == "docker":
            directories.update(update.get("directories") or [update["directory"]])
    manifests = [*(ROOT / "docker").glob("*.Dockerfile"), *ROOT.glob("docker-compose*.yml")]
    assert manifests
    for manifest in manifests:
        parent = "/" + manifest.parent.relative_to(ROOT).as_posix().strip(".")
        assert parent in directories, f"Dependabot misses {manifest.relative_to(ROOT)}"


def test_backend_and_sdk_audit_the_installed_tooling_as_well_as_runtime_pins():
    workflow = yaml.safe_load((ROOT / ".github/workflows/quality-gates.yml").read_text())
    for name in ("backend", "mcp-sdk"):
        audits = []
        for step in workflow["jobs"][name]["steps"]:
            for line in step.get("run", "").replace("\\\n", " ").splitlines():
                command = shlex.split(line)
                if "pip_audit" in command:
                    audits.append(command)
        installed = [
            command for command in audits
            if not any(flag in command for flag in ("-r", "--requirement", "--path"))
        ]
        assert installed, f"{name} must include installed pip, pytest and SDK dependencies"
        assert all("--strict" in command and "--ignore-vuln" not in command for command in installed)
