"""Ephemeral Compose topology for local image qualification only."""

from __future__ import annotations

import json
import re
import secrets
import subprocess
import sys
import time
import uuid
from pathlib import Path

from image_capacity_fixture import SCHEMA, SOURCE
from qualification_runtime import parse_memory_observation, require_local_docker
from validate_runtime_metrics import validate_metrics

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from redis_launcher import default_image
from verify_research_workflow import PROVIDER

sys.path.pop(0)

OWNER = "io.threatlens.image-capacity"
PROJECT = "com.docker.compose.project"
ROLES = (
    "db",
    "redis",
    "migrate",
    "api",
    "worker",
    "worker-ai",
    "worker-maintenance",
    "worker-notifications",
    "worker-exports",
    "beat",
    "web",
)
FIXTURES = ("provider", "source")
NETWORKS = ("frontend", "backplane", "ingress")
STORAGE = ("postgres_data", "redis_data")
DATABASE_PROFILES = {"default": (2, 2), "large": (4, 4)}  # CPU quota, GiB


class QualificationFailure(RuntimeError):
    """An expected diagnostics message without credentials or runtime output."""


def require(ok, message):
    if not ok:
        raise QualificationFailure(message)


def validate_config(config, images, project, owner, directory):
    """Refuse extra services, mounts, ports or shared infrastructure."""
    require(config.get("name") == project, "Unexpected project")
    require(set(config["services"]) == set(ROLES + FIXTURES), "Unexpected services")
    for group, names in (("networks", NETWORKS), ("volumes", STORAGE)):
        require(set(config[group]) == set(names), "Unexpected infrastructure")
        for key, spec in config[group].items():
            require(
                not spec.get("external")
                and not spec.get("driver_opts")
                and spec.get("driver") in {None, "bridge" if group == "networks" else "local"}
                and spec["name"] == f"{project}_{key}"
                and spec["labels"].get(OWNER) == owner,
                "Unowned resource",
            )
    for name in ("frontend", "backplane"):
        require(config["networks"][name].get("internal"), "External runtime egress")
    for role, spec in config["services"].items():
        require(
            spec["image"] == images[role]
            and spec.get("pull_policy") == "never"
            and not spec.get("build")
            and spec["labels"].get(OWNER) == owner,
            "Unpinned or unowned service",
        )
        require(
            not any(
                spec.get(k)
                for k in (
                    "privileged",
                    "container_name",
                    "network_mode",
                    "devices",
                    "volumes_from",
                    "env_file",
                    "secrets",
                    "configs",
                    "extra_hosts",
                    "pid",
                    "ipc",
                    "uts",
                    "sysctls",
                    "runtime",
                )
            ),
            "Disallowed host integration",
        )
        require(
            0 < float(spec["cpus"]) <= 4
            and 0 < int(spec["mem_limit"]) <= 4 * 1024**3
            and 0 < int(spec["pids_limit"]) <= 512,
            "Missing resource bounds",
        )
        networks = set(spec["networks"])
        require(
            networks
            == (
                {"frontend", "ingress"}
                if role == "web"
                else {"frontend", "backplane"}
                if role == "api"
                else {"backplane"}
            ),
            "Unexpected external network",
        )
        ports = spec.get("ports", [])
        if role == "web":
            require(
                len(ports) == 1
                and ports[0].get("host_ip") == "127.0.0.1"
                and ports[0].get("target") == 3000
                and not ports[0].get("published"),
                "Web must bind an ephemeral loopback port",
            )
        else:
            require(not ports, "Unexpected published port")
        for mount in spec.get("volumes", []):
            if mount["type"] == "volume":
                require(
                    (role, mount["source"], mount["target"])
                    in {
                        ("db", "postgres_data", "/var/lib/postgresql/data"),
                        ("redis", "redis_data", "/data"),
                    },
                    "Unexpected data volume",
                )
            else:
                target = mount["target"]
                require(
                    mount["type"] == "bind"
                    and mount.get("read_only")
                    and (target == "/provider.pem" or (role == "provider" and target == "/provider-key.pem"))
                    and Path(mount["source"]) == directory / target[1:],
                    "Unexpected source mount",
                )


def image_set(tag):
    require(re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,80}", tag), "Invalid local tag")
    images = dict.fromkeys(ROLES + FIXTURES, f"threatlens-backend:{tag}")
    images.update(db=f"threatlens-postgres:{tag}", web=f"threatlens-web:{tag}", redis=default_image())
    return images


class Stack:
    def __init__(self, path, tag, smoke, database_profile="default"):
        self.path = path
        self.owner = uuid.uuid4().hex
        self.project = "tlcapacity" + self.owner[:16]
        self.env = require_local_docker()
        self.database_profile = database_profile
        if database_profile != "default":
            cpus, gib = DATABASE_PROFILES[database_profile]
            self.env.update(DB_CPUS=str(cpus), DB_MEMORY=f"{gib}g")
        self.images = image_set(tag)
        self.smoke = smoke
        self.ids = {}
        self.started = False

    def execute(self, *args, timeout=30, stdin=None, strip_output=True):
        # Never log rendered Compose environment, command arguments, provider
        # input, generated tokens or container stderr.
        result = subprocess.run(
            args,
            cwd=self.path,
            env=self.env,
            input=stdin,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        require(result.returncode == 0, f"{args[0]} {args[1]} exited {result.returncode}")
        return result.stdout.strip() if strip_output else result.stdout

    def compose(self, *args, **kwargs):
        return self.execute(
            "docker",
            "compose",
            "--project-directory",
            str(self.path),
            "--env-file",
            "empty.env",
            "--project-name",
            self.project,
            "-f",
            "base.yml",
            "-f",
            "capacity.json",
            *args,
            **kwargs,
        )

    def prepare(self):
        image_info = {}
        for ref in sorted(set(self.images.values())):
            details = json.loads(self.execute("docker", "image", "inspect", ref))[0]
            labels = details["Config"].get("Labels") or {}
            image_info[ref] = {
                "id": details["Id"],
                "architecture": details["Architecture"],
                "revision": labels.get("org.opencontainers.image.revision"),
                "version": labels.get("org.opencontainers.image.version"),
            }
        self.ids = {role: image_info[ref]["id"] for role, ref in self.images.items()}
        expected = self.execute("git", "-C", str(ROOT), "rev-parse", "HEAD")
        versions = {r["version"] for ref, r in image_info.items() if ref != self.images["redis"]}
        revisions = {r["revision"] for ref, r in image_info.items() if ref != self.images["redis"]}
        require(
            len(revisions) == len(versions) == 1
            and next(iter(versions))
            and len({image["architecture"] for image in image_info.values()}) == 1
            and re.fullmatch("[a-f0-9]{40}", next(iter(revisions)) or ""),
            "Owned images need matching full revision and version labels",
        )
        if not self.smoke:
            require(
                revisions == {expected} and versions == {(ROOT / "VERSION").read_text().strip()},
                "Images must match the checkout",
            )
        self.execute(
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-keyout",
            "provider-key.pem",
            "-out",
            "provider.pem",
            "-subj",
            "/CN=provider",
            "-addext",
            "subjectAltName=DNS:provider",
            "-addext",
            "basicConstraints=critical,CA:TRUE",
        )
        for name in ("provider-key.pem", "provider.pem"):
            (self.path / name).chmod(0o644)  # Inside the mode 0700 run directory only.
        (self.path / "empty.env").touch()
        (self.path / "base.yml").write_bytes((ROOT / "docker-compose.yml").read_bytes())
        self.env.update(
            {
                key: secrets.token_hex(36)
                for key in (
                    "POSTGRES_PASSWORD",
                    "POSTGRES_RUNTIME_PASSWORD",
                    "POSTGRES_MIGRATION_PASSWORD",
                    "REDIS_PASSWORD",
                    "JWT_SECRET",
                    "APP_DATA_ENCRYPTION_KEY",
                    "ADMIN_PASSWORD",
                    "AI_API_KEY",
                )
            }
        )
        self.env.update(
            AI_ENABLED="true",
            RESEARCH_ENABLED="true",
            ALLOW_PRIVATE_NETWORK_FETCH="true",
            ALLOW_PRIVATE_NETWORK_AI="true",
            AI_API_KEY_BASE_URL="https://provider:9000/v1",
            THREATLENS_WEB_PORT="127.0.0.1:",
            APP_ENV="production",
        )
        labels = {OWNER: self.owner}
        services = {}
        for role, ref in self.images.items():
            service = services[role] = {
                "image": ref,
                "pull_policy": "never",
                "labels": labels,
                "restart": "no",
            }
            if role in FIXTURES:
                service.update(
                    entrypoint=["python", "-c", PROVIDER if role == "provider" else SOURCE],
                    command=[],
                    cpus=0.5,
                    mem_limit="192m",
                    memswap_limit="192m",
                    pids_limit=48,
                    read_only=True,
                    cap_drop=["ALL"],
                    security_opt=["no-new-privileges:true"],
                    networks={"backplane": {"aliases": ["source.example.test"]} if role == "source" else {}},
                )
            if role == "provider":
                service.update(
                    environment={"STUB_KEY": self.env["AI_API_KEY"]},
                    volumes=["./provider.pem:/provider.pem:ro", "./provider-key.pem:/provider-key.pem:ro"],
                )
            elif role == "web":
                service.update(networks=["ingress"])
            elif role in {"api", "beat"} or role.startswith("worker"):
                service.update(
                    environment={"SSL_CERT_FILE": "/provider.pem"},
                    volumes=["./provider.pem:/provider.pem:ro"],
                )
        config = {
            "services": services,
            "volumes": {key: {"labels": labels} for key in STORAGE},
            "networks": {key: {"labels": labels, "internal": key != "ingress"} for key in NETWORKS},
        }
        (self.path / "capacity.json").write_text(json.dumps(config))
        rendered = json.loads(self.compose("config", "--format", "json"))
        validate_config(rendered, self.images, self.project, self.owner, self.path)
        return image_info

    def resources(self):
        owned = {}
        for kind in ("container", "volume", "network"):
            query = ["docker", kind, "ls", "--quiet"]
            if kind == "container":
                query += ["--all", "--no-trunc"]
            ids = set(self.execute(*query, "--filter", f"label={PROJECT}={self.project}").splitlines())
            verified = set(self.execute(*query, "--filter", f"label={OWNER}={self.owner}").splitlines())
            require(ids == verified, "Inconsistent ownership labels, manual review required")
            owned[kind] = sorted(ids)
        return owned

    def start(self):
        require(not any(self.resources().values()), "Project already occupied")
        self.started = True
        self.compose(
            "up", "--detach", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "240", timeout=280
        )
        resources = self.resources()
        require(
            len(resources["volume"]) == 2 and len(resources["network"]) == 3,
            "Missing disposable storage or networks",
        )
        services = {}
        for container in json.loads(self.execute("docker", "inspect", *resources["container"])):
            role = container["Config"]["Labels"]["com.docker.compose.service"]
            require(container["Image"] == self.ids[role] and role not in services, "Runtime image mismatch")
            services[role] = container["Id"]
        require(set(services) == set(self.images), "Missing runtime services")
        self.services = services
        binding = self.compose("port", "web", "3000")
        require(re.fullmatch(r"127\.0\.0\.1:[1-9][0-9]{0,4}", binding), "Wrong web binding")
        self.url = "http://" + binding + "/api/v1"

    def python(self, role, code, *args, timeout=45):
        # Input only the synthetic program over stdin. All imported application
        # modules come from the image. Never execute against a named deployment.
        output = self.execute(
            "docker",
            "exec",
            "-i",
            self.services[role],
            "python",
            "-",
            *map(str, args),
            stdin=code,
            timeout=timeout,
        )
        return json.loads(output.splitlines()[-1])

    def verify_schema(self):
        observed = self.python("api", SCHEMA)
        if not self.smoke:
            latest = max((ROOT / "backend/alembic/versions").glob("[0-9][0-9][0-9][0-9]_*.py"))
            require(latest.stem == observed["migration"], "Unexpected migration revision")
            require(observed["metrics_available"], "Missing operational metrics module")
        return observed

    def analyze_corpus(self):
        # Only the migration role in the verified, isolated database can
        # refresh planner statistics. Never pass the owner password to the API.
        tables = (
            "feeds",
            "items",
            "articles",
            "item_classifications",
            "item_iocs",
            "stats_item_buckets",
        )
        targets = ", ".join("public." + name for name in tables)
        relations = ", ".join(f"'public.{name}'::regclass" for name in tables)
        observed = self.execute(
            "docker",
            "exec",
            self.services["db"],
            "psql",
            "-XwqAt",
            "-U",
            "threatlens_migration",
            "-d",
            "threatlens",
            "-v",
            "ON_ERROR_STOP=1",
            "-c",
            f"ANALYZE {targets}",
            "-c",
            f"SELECT count(*) FROM pg_class WHERE oid IN ({relations}) "
            "AND relowner = current_user::regrole AND reltuples > 0",
            timeout=120,
        )
        require(observed == str(len(tables)), "Incomplete planner statistics")

    def metrics(self):
        raw = self.execute(
            "docker",
            "exec",
            self.services["api"],
            "python",
            "-m",
            "scripts.operational_metrics",
            "--deployment",
            "capacity",
            strip_output=False,
        )
        try:
            return validate_metrics(raw, "capacity")
        except ValueError as exc:
            raise QualificationFailure("Invalid or incomplete operator metrics") from exc

    def verify_database(self, sample):
        cpus, gib = DATABASE_PROFILES[self.database_profile]
        require(
            sample["cpus"] == cpus and sample["memory_limit"] == gib * 1024**3,
            "Database limits differ from the selected profile",
        )

    def snapshot(self):
        result = {}
        for c in json.loads(self.execute("docker", "inspect", *self.services.values())):
            role = c["Config"]["Labels"]["com.docker.compose.service"]
            state, host = c["State"], c["HostConfig"]
            require(c["Id"] == self.services[role], "Runtime changed during test")
            result[role] = {
                "image_id": c["Image"],
                "status": state["Status"],
                "exit": state["ExitCode"],
                "health": state.get("Health", {}).get("Status"),
                "oom": state["OOMKilled"],
                "restarts": c["RestartCount"],
                "memory_limit": host["Memory"],
                "cpus": host["NanoCpus"] / 1e9,
                "pid_limit": host["PidsLimit"],
            }
            if state["Running"]:
                raw = self.execute(
                    "docker",
                    "exec",
                    c["Id"],
                    "cat",
                    "/sys/fs/cgroup/memory.current",
                    "/sys/fs/cgroup/memory.peak",
                    "/sys/fs/cgroup/memory.events",
                )
                result[role]["memory"] = parse_memory_observation(raw)
        self.verify_database(result["db"])
        return result

    def close(self):
        if not self.started:
            return
        for attempt in range(3):
            try:
                if any(self.resources().values()):
                    self.compose("down", "--volumes", "--timeout", "8", timeout=100)
                require(not any(self.resources().values()), "Disposable resources remain")
                return
            except (RuntimeError, subprocess.TimeoutExpired):
                if attempt == 2:
                    raise
                time.sleep(2)
