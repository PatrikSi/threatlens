#!/usr/bin/env python3
"""Exercise native research through real API, Redis and Celery with a private stub.

Uses only uniquely owned disposable containers and existing local dependency
images. Application source is mounted read-only by default; --image-source
verifies and uses the code baked into the selected image. Deployment .env is
hidden by an empty file. No paid provider, existing deployment, image build or
global configuration is used. This is functional qualification, not a capacity
campaign.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import inspect
import json
from pathlib import Path
import secrets
import signal
import subprocess
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener
import uuid

from operations.qualification_runtime import require_local_docker
from redis_launcher import command as redis_command, default_image as default_redis_image


def artifact_source_fingerprint(backend_root: Path) -> dict:
    """Bind executable source, migrations, runtime scripts and locked inputs."""
    paths = []
    for directory in ("app", "alembic", "scripts", "compliance"):
        root = backend_root / directory
        if not root.is_dir() or root.is_symlink():
            raise RuntimeError(f"Artifact source directory is unavailable: {directory}")
        for path in root.rglob("*"):
            if (
                "__pycache__" in path.parts
                or path.suffix in {".pyc", ".pyo", ".pyd"}
                or path.name.startswith(".env")
                or path.name.endswith(".env")
            ):
                continue
            if path.is_symlink():
                raise RuntimeError("Artifact source fingerprint cannot follow symlinks")
            if path.is_file():
                paths.append(path)
    for name in ("alembic.ini", "requirements.txt", "requirements-lock.txt"):
        path = backend_root / name
        if not path.is_file() or path.is_symlink():
            raise RuntimeError(f"Artifact source file is unavailable: {name}")
        paths.append(path)
    entries = [
        (
            path.relative_to(backend_root).as_posix(),
            hashlib.sha256(path.read_bytes()).hexdigest(),
        )
        for path in sorted(paths)
    ]
    return {
        "sha256": hashlib.sha256(
            json.dumps(entries, separators=(",", ":")).encode()
        ).hexdigest(),
        "files": len(entries),
    }


def verify_image_artifact(*, expected_version, expected_source, version_label, actual):
    if version_label != expected_version or actual.get("version") != expected_version:
        raise RuntimeError(
            "Backend image version does not match the required repository version"
        )
    if actual.get("source") != expected_source:
        raise RuntimeError("Backend image source does not match the current checkout")


PROVIDER = r"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json, os, ssl, threading

lock = threading.Lock()
counts, waiting, releases = {}, set(), {}
class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    def log_message(self, *_args): pass
    def reply(self, value, code=200):
        body=json.dumps(value).encode()
        self.send_response(code)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        with lock:
            self.reply({'counts':dict(counts),'waiting':sorted(waiting)})
    def do_POST(self):
        value=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/release':
            with lock: releases.setdefault(value['question'],threading.Event()).set()
            return self.reply({'released':True})
        if self.path != '/v1/chat/completions' or self.headers.get('Authorization') != 'Bearer '+os.environ['STUB_KEY']:
            return self.reply({'error':'unsupported synthetic request'},403)
        envelope=json.loads(value['messages'][-1]['content'])
        question=envelope['question']
        with lock:
            counts[question]=counts.get(question,0)+1
            barrier=releases.setdefault(question,threading.Event())
            should_wait=('cancel' in question or 'withdraw' in question) and envelope['planner_round']==1
            if should_wait: waiting.add(question)
        if should_wait:
            if not barrier.wait(35): return self.reply({'error':'synthetic barrier expired'},503)
            with lock: waiting.discard(question)
        if envelope['planner_round']==1:
            plan={'action':'tool','tool':'get_article_evidence','arguments':{'item_id':envelope['sources'][0]['item_id'],'text_limit':1000}}
        else:
            plan={'action':'answer','answer_markdown':'The retained synthetic article supports the defensive finding [S1].'}
        self.reply({'id':'synthetic-completion','object':'chat.completion','model':'synthetic-research',
            'choices':[{'index':0,'message':{'role':'assistant','content':json.dumps(plan)},'finish_reason':'stop'}],
            'usage':{'prompt_tokens':80,'completion_tokens':30,'total_tokens':110}})
server=ThreadingHTTPServer(('0.0.0.0',9000),Handler)
context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
context.load_cert_chain('/provider.pem','/provider-key.pem')
server.socket=context.wrap_socket(server.socket,server_side=True)
server.serve_forever()
"""

SEED = r"""
from datetime import datetime, timedelta, timezone
import json
from app.core.security import generate_api_token, get_password_hash
from app.db.session import SessionLocal
from app.models.api_token import ApiToken
from app.models.article import Article
from app.models.data_policy import DataPolicyState, HandlingLabel, UNRESTRICTED_HANDLING_LABEL_ID
from app.models.feed import Feed
from app.models.item import Item
from app.models.user import User
from app.services.ai_config import get_or_create_ai_settings
with SessionLocal() as db:
    admin=User(email='research-smoke-admin@example.test',password_hash=get_password_hash('SyntheticSmokePassword123!'),role='admin',is_active=True,is_approved=True)
    user=User(email='research-smoke@example.test',password_hash='!',role='analyst',is_active=True,is_approved=True)
    restricted=HandlingLabel(key='smoke-restricted',name='Synthetic restricted source',is_active=True,is_unrestricted=False,is_system=False,revision=1)
    feed=Feed(name='Synthetic research source',url='https://source.example.test/feed',enabled=False,handling_label_id=UNRESTRICTED_HANDLING_LABEL_ID)
    db.add_all([admin,user,restricted,feed]); db.flush()
    item=Item(feed_id=feed.id,url='https://source.example.test/article',title='Synthetic defensive evidence',summary='A synthetic defensive source for routine workflow qualification.',dedupe_key='research-smoke',content_hash='a'*64)
    db.add(item); db.flush()
    db.add(Article(item_id=item.id,final_url=item.url,http_status=200,text='Synthetic stored article evidence read by the real Celery research worker.',extraction_method='fixture'))
    active=get_or_create_ai_settings(db)
    active.base_url='https://provider:9000/v1'; active.model='synthetic-research'; active.max_completion_tokens=1536
    active.request_timeout_seconds=45; active.request_max_retries=0; active.auto_enrich_new_items=False
    state=db.get(DataPolicyState,1)
    state.mode='enforced'; state.coverage_version=1; state.revision+=1
    state.enforced_at=datetime.now(timezone.utc); state.enforced_by_user_id=admin.id; state.updated_by_user_id=admin.id
    value,prefix,digest=generate_api_token()
    token=ApiToken(user_id=user.id,name='Owned research smoke',token_prefix=prefix,token_hash=digest,
        scopes=['read:research','write:research','read:items'],expires_at=datetime.now(timezone.utc)+timedelta(hours=1))
    db.add(token); db.commit()
    print(json.dumps({'token':value,'item_id':str(item.id),'feed_id':str(feed.id),'restricted_id':str(restricted.id)}))
"""

DIAGNOSE_CONTEXT = r"""
import json,uuid
from app.main import app
from app.db.session import SessionLocal
from app.models.research import ResearchRun
from app.services.research_access import current_run_context
with SessionLocal() as db:
    for run in db.query(ResearchRun).all():
        try:
            context=current_run_context(db,run)
            print(json.dumps({'run_id':str(run.id),'authority':'valid'}))
        except Exception as error:
            chain=[]
            cause=error
            while cause is not None and len(chain)<8:
                chain.append({'error_type':type(cause).__name__,'error_code':getattr(cause,'error_code',None),'detail':str(cause),'context':getattr(cause,'context',None)})
                cause=cause.__cause__
            print(json.dumps({'run_id':str(run.id),'error_chain':chain}))
"""


class Smoke:
    def __init__(self, args):
        self.args = args
        self.environment = dict(require_local_docker())
        self.suffix = uuid.uuid4().hex[:12]
        self.prefix = f"threatlens-research-smoke-{self.suffix}"
        self.containers: list[str] = []
        self.networks: list[str] = []
        self.summary = {
            "status": "running",
            "provider": "private_synthetic_stub",
            "paid_vendor_calls": 0,
        }

    def docker(self, *args, timeout=60, input_text=None):
        result = subprocess.run(
            ["docker", *args],
            env=self.environment,
            input=input_text,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        if result.returncode:
            raise RuntimeError(
                f"Owned Docker {args[0]} failed: {result.stderr[-1200:]}"
            )
        return (
            (result.stdout + result.stderr).strip()
            if args[0] == "logs"
            else result.stdout.strip()
        )

    def start(self, role, image, options, *command):
        name = f"{self.prefix}-{role}"
        self.containers.append(name)
        self.docker(
            "run",
            "--detach",
            "--name",
            name,
            "--label",
            f"threatlens.qualification.run={self.suffix}",
            *options,
            self.summary.get("images", {}).get(image, image),
            *command,
        )
        if self.args.image_source and role in {"migration", "api", "worker"}:
            mounts = json.loads(
                self.docker("inspect", name, "--format", "{{json .Mounts}}")
            )
            if any(
                mount["Destination"] == "/app"
                or (
                    mount["Destination"].startswith("/app/")
                    and mount["Destination"] != "/app/.env"
                )
                for mount in mounts
            ):
                raise RuntimeError(
                    "Image qualification cannot overlay baked application source"
                )
        return name

    def verify_baked_artifact(self, *, root, scratch):
        expected_version = (root / "VERSION").read_text().strip()
        if self.args.expected_version != expected_version:
            raise RuntimeError("Expected image version must match repository VERSION")
        source = artifact_source_fingerprint(root / "backend")
        version_label = self.docker(
            "image",
            "inspect",
            self.summary["images"][self.args.backend_image],
            "--format",
            '{{index .Config.Labels "org.opencontainers.image.version"}}',
        )
        code = (
            "from pathlib import Path\nimport hashlib,json\n"
            + inspect.getsource(artifact_source_fingerprint)
            + "\nfrom app.version import get_app_version\n"
            + "print(json.dumps({'version':get_app_version(),'source':artifact_source_fingerprint(Path('/app'))}))\n"
        )
        probe = self.start(
            "artifact-probe",
            self.args.backend_image,
            [
                "--network",
                "none",
                "--memory",
                "128m",
                "--cpus",
                "1",
                "-v",
                f"{scratch / 'empty.env'}:/app/.env:ro",
            ],
            "python",
            "-c",
            code,
        )
        if self.docker("wait", probe, timeout=30) != "0":
            raise RuntimeError("Backend image artifact probe failed")
        actual = json.loads(self.docker("logs", probe))
        self.summary["artifact"] = {
            "expected_version": expected_version,
            "version_label": version_label,
            "expected_source": source,
            "actual": actual,
        }
        verify_image_artifact(
            expected_version=expected_version,
            expected_source=source,
            version_label=version_label,
            actual=actual,
        )
        print(
            f"Baked backend {expected_version}: {source['files']} runtime source files match checkout {source['sha256']}",
            flush=True,
        )

    def python(self, code, *, timeout=60):
        return self.docker("exec", self.api, "python", "-c", code, timeout=timeout)

    def stats(self):
        return json.loads(
            self.python(
                "import json,urllib.request; print(urllib.request.urlopen('https://provider:9000/stats',timeout=3).read().decode())"
            )
        )

    def release(self, question):
        self.python(
            "import json,urllib.request; r=urllib.request.Request('https://provider:9000/release',data=json.dumps("
            + repr({"question": question})
            + ").encode(),headers={'Content-Type':'application/json'}); print(urllib.request.urlopen(r,timeout=3).status)"
        )

    def http(self, method, path, body=None, *, key=None, timeout=20):
        headers = {"Authorization": "Bearer " + self.values["token"]}
        if key:
            headers["Idempotency-Key"] = key
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = Request(
            self.url + "/v1/research" + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers=headers,
            method=method,
        )
        try:
            with build_opener(ProxyHandler({})).open(
                request, timeout=timeout
            ) as response:
                value = response.read(2_000_000)
                return response.status, json.loads(value) if value else None
        except HTTPError as error:
            return error.code, json.loads(error.read(65536))

    def wait(self, check, *, seconds=45, label="service"):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            try:
                value = check()
                if value:
                    return value
            except (
                RuntimeError,
                HTTPError,
                URLError,
                TimeoutError,
                ConnectionResetError,
            ):
                pass
            time.sleep(0.25)
        raise RuntimeError(f"Owned research smoke timed out waiting for {label}")

    def accept(self, scenario):
        code, session = self.http(
            "POST",
            "/sessions",
            {"title": "Synthetic " + scenario},
            key=str(uuid.uuid4()),
        )
        assert code == 201, (code, session)
        key = str(uuid.uuid4())
        body = {
            "expected_revision": session["revision"],
            "question": f"{scenario}-{self.suffix}",
            "scope": {"item_ids": [self.values["item_id"]]},
            "budget": {
                "max_steps": 4,
                "max_sources": 3,
                "max_tokens": 24000,
                "max_elapsed_seconds": 180,
            },
        }
        code, run = self.http("POST", f"/sessions/{session['id']}/runs", body, key=key)
        assert code == 202, (code, run)
        return session, body, key, run

    def dispatch(self):
        result = json.loads(
            self.python(
                "import json; from app.services.ai_workflow_publication import dispatch_due_ai_workflows; print(json.dumps(dispatch_due_ai_workflows()))"
            )
        )
        return result

    def status(self, identifier):
        code, value = self.http("GET", f"/runs/{identifier}/status")
        assert code == 200, (code, value)
        return value

    def terminal(self, identifier):
        return self.wait(
            lambda: (
                value
                if (value := self.status(identifier))["status"]
                in {"ready", "blocked", "error", "canceled"}
                else None
            ),
            label="terminal research status",
        )

    def inspect_run(self, identifier):
        return json.loads(
            self.python(
                "import json,uuid; from sqlalchemy import select; from app.db.session import SessionLocal; from app.models.research import ResearchRun,ResearchStep; from app.models.ai_task_event import AITaskEvent; from app.models.ai_task_run import AITaskRun; db=SessionLocal(); r=db.get(ResearchRun,uuid.UUID("
                + repr(identifier)
                + ")); t=db.get(AITaskRun,r.ai_task_run_id); events=[{'event':e.event_type,'message':e.message,'payload':e.payload_json} for e in db.scalars(select(AITaskEvent).where(AITaskEvent.task_run_id==t.id).order_by(AITaskEvent.created_at))]; steps=[{'position':s.position,'status':s.status,'tool':s.tool,'error_code':s.error_code} for s in db.scalars(select(ResearchStep).where(ResearchStep.run_id==r.id))]; print(json.dumps({'task_id':str(t.id),'delivery_id':t.celery_task_id,'status':r.status,'task_status':t.status,'reason':t.reason,'error_code':r.error_code,'events':events,'steps':steps})); db.close()"
            )
        )

    def locked_mutation_waiting(self):
        return (
            int(
                self.python(
                    "from sqlalchemy import text; from app.db.session import SessionLocal; db=SessionLocal(); print(db.scalar(text(\"SELECT count(*) FROM pg_stat_activity WHERE wait_event_type='Lock' AND pid <> pg_backend_pid()\"))); db.close()"
                )
            )
            > 0
        )

    def cleanup(self):
        failures = []
        ownership = f"label=threatlens.qualification.run={self.suffix}"
        # Discover daemon-owned IDs by the exact unique label. This also covers
        # a create accepted by Docker whose client acknowledgement was lost.
        try:
            containers = self.docker(
                "ps", "--all", "--quiet", "--filter", ownership
            ).splitlines()
        except Exception:
            failures.append("container-discovery")
            containers = []
        for identity in containers:
            try:
                self.docker("rm", "--force", "--volumes", identity, timeout=20)
            except Exception as error:
                failures.append(type(error).__name__ + ":container-removal")
        try:
            networks = self.docker(
                "network", "ls", "--quiet", "--filter", ownership
            ).splitlines()
        except Exception:
            failures.append("network-discovery")
            networks = []
        for identity in networks:
            try:
                self.docker("network", "rm", identity, timeout=20)
            except Exception as error:
                failures.append(type(error).__name__ + ":network-removal")
        try:
            remaining_containers = self.docker(
                "ps", "--all", "--quiet", "--filter", ownership
            ).splitlines()
            remaining_networks = self.docker(
                "network", "ls", "--quiet", "--filter", ownership
            ).splitlines()
            if remaining_containers or remaining_networks:
                failures.append("owned-resources-remain")
        except Exception:
            failures.append("cleanup-verification")
        self.summary["cleanup"] = {
            "status": "complete" if not failures else "failed",
            "ownership_label": ownership.removeprefix("label="),
            "failures": failures,
        }
        if failures:
            raise RuntimeError(
                "Owned research smoke cleanup failed: " + ",".join(failures)
            )

    def verify(self):
        error = None
        evidence = Path(self.args.evidence_dir) if self.args.evidence_dir else None
        if evidence:
            evidence.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            self._verify()
        except BaseException as exc:
            error = exc
            self.summary.update(
                status="failed", error_type=type(exc).__name__, error=str(exc)
            )
            raise
        finally:
            try:
                self.cleanup()
            except BaseException as cleanup_error:
                if error is None:
                    self.summary.update(
                        status="failed",
                        error_type=type(cleanup_error).__name__,
                        error=str(cleanup_error),
                    )
                    raise
                error.add_note(str(cleanup_error))
            finally:
                if evidence:
                    (evidence / "research-smoke-summary.json").write_text(
                        json.dumps(self.summary, indent=2) + "\n"
                    )

    def _verify(self):
        root = Path(__file__).resolve().parents[1]
        evidence = Path(self.args.evidence_dir) if self.args.evidence_dir else None
        if evidence:
            evidence.mkdir(mode=0o700, parents=True, exist_ok=True)
        for image in (
            self.args.backend_image,
            self.args.postgres_image,
            self.args.redis_image,
        ):
            self.summary.setdefault("images", {})[image] = self.docker(
                "image", "inspect", image, "--format", "{{.Id}}"
            )
        with tempfile.TemporaryDirectory(prefix=self.prefix + "-") as temporary:
            scratch = Path(temporary)
            (scratch / "empty.env").write_text("")
            (scratch / "empty.env").chmod(0o644)
            self.summary["source_mode"] = (
                "image" if self.args.image_source else "readonly_checkout"
            )
            if self.args.image_source:
                self.verify_baked_artifact(root=root, scratch=scratch)
            (scratch / "provider.py").write_text(PROVIDER)
            subprocess.run(
                [
                    "openssl",
                    "req",
                    "-x509",
                    "-newkey",
                    "rsa:2048",
                    "-nodes",
                    "-keyout",
                    str(scratch / "provider-key.pem"),
                    "-out",
                    str(scratch / "provider.pem"),
                    "-days",
                    "1",
                    "-subj",
                    "/CN=provider",
                    "-addext",
                    "subjectAltName=DNS:provider",
                    "-addext",
                    "basicConstraints=critical,CA:TRUE",
                ],
                check=True,
                capture_output=True,
                timeout=15,
            )
            # Keep the host parent private. Each explicit read-only bind must
            # remain readable by the nonroot app UID even under umask 077.
            for name in ("provider.py", "provider.pem", "provider-key.pem"):
                (scratch / name).chmod(0o644)
            internal, ingress = self.prefix + "-data", self.prefix + "-ingress"
            for name, internal_only in ((internal, True), (ingress, False)):
                self.networks.append(name)
                self.docker(
                    "network",
                    "create",
                    *(["--internal"] if internal_only else []),
                    "--label",
                    f"threatlens.qualification.run={self.suffix}",
                    name,
                )
            password, stub_key = secrets.token_hex(24), secrets.token_hex(24)
            self.environment.update(REDIS_PASSWORD=password, REDISCLI_AUTH=password)
            environment = {
                "APP_ENV": "development",
                "DATABASE_URL": f"postgresql+psycopg://research_smoke:{password}@db:5432/research_smoke",
                "REDIS_URL": f"redis://:{password}@redis:6379/0",
                "RESEARCH_ENABLED": "true",
                "RESEARCH_EXTERNAL_MCP_ENABLED": "false",
                "AI_ENABLED": "true",
                "AI_API_KEY": stub_key,
                "AI_API_KEY_BASE_URL": "https://provider:9000/v1",
                "SSL_CERT_FILE": "/fixture-provider-ca.pem",
                "ALLOW_PRIVATE_NETWORK_AI": "true",
                "JWT_SECRET": secrets.token_hex(32),
                "APP_DATA_ENCRYPTION_KEY": "",
                "REQUIRE_EXPLICIT_DATA_ENCRYPTION_KEY": "false",
                "SEED_ADMIN_ON_STARTUP": "false",
                "RUN_MIGRATIONS_ON_STARTUP": "false",
                "DATABASE_POOL_SIZE": "4",
                "DATABASE_MAX_OVERFLOW": "0",
                "DATABASE_OPERATION_TIMEOUT_SECONDS": "45",
                "DATABASE_LOCK_TIMEOUT_MS": "10000",
                "DATABASE_STATEMENT_TIMEOUT_MS": "30000",
            }
            backend = [
                "--network",
                internal,
                "--memory",
                "384m",
                "--cpus",
                "1",
                "-v",
                f"{scratch / 'empty.env'}:/app/.env:ro",
                "-v",
                f"{scratch / 'provider.pem'}:/fixture-provider-ca.pem:ro",
            ]
            if not self.args.image_source:
                for source in ("app", "alembic", "alembic.ini"):
                    backend += ["-v", f"{root / 'backend' / source}:/app/{source}:ro"]
            for key, value in environment.items():
                backend += ["-e", f"{key}={value}"]
            try:
                db = self.start(
                    "db",
                    self.args.postgres_image,
                    [
                        "--network",
                        internal,
                        "--network-alias",
                        "db",
                        "--memory",
                        "256m",
                        "--tmpfs",
                        "/var/lib/postgresql/data:rw,size=192m",
                        "-e",
                        "POSTGRES_USER=research_smoke",
                        "-e",
                        f"POSTGRES_PASSWORD={password}",
                        "-e",
                        "POSTGRES_DB=research_smoke",
                    ],
                )
                redis = self.start(
                    "redis",
                    self.args.redis_image,
                    [
                        "--network",
                        internal,
                        "--network-alias",
                        "redis",
                        "--memory",
                        "64m",
                        "--read-only",
                        "--cap-drop", "ALL",
                        "--cap-add", "CHOWN", "--cap-add", "FOWNER",
                        "--cap-add", "DAC_OVERRIDE", "--cap-add", "SETGID", "--cap-add", "SETUID",
                        "--security-opt", "no-new-privileges:true",
                        "--tmpfs", "/tmp:rw,noexec,nosuid,size=16m,mode=1777",
                        "--tmpfs", "/data:rw,noexec,nosuid,size=32m,mode=0700",
                        "--env", "REDIS_PASSWORD",
                    ],
                    *redis_command(),
                )
                self.provider = self.start(
                    "provider",
                    self.args.backend_image,
                    [
                        "--network",
                        internal,
                        "--network-alias",
                        "provider",
                        "--memory",
                        "96m",
                        "-v",
                        f"{scratch / 'provider.py'}:/provider.py:ro",
                        "-v",
                        f"{scratch / 'provider.pem'}:/provider.pem:ro",
                        "-v",
                        f"{scratch / 'provider-key.pem'}:/provider-key.pem:ro",
                        "-e",
                        "STUB_KEY=" + stub_key,
                    ],
                    "python",
                    "/provider.py",
                )
                self.wait(
                    lambda: self.docker(
                        "exec",
                        db,
                        "pg_isready",
                        "-U",
                        "research_smoke",
                        "-d",
                        "research_smoke",
                    ).endswith("accepting connections"),
                    label="PostgreSQL",
                )
                self.wait(
                    lambda: self.docker("exec", "--env", "REDISCLI_AUTH", redis, "redis-cli", "ping") == "PONG",
                    label="Redis",
                )
                migration = self.start(
                    "migration",
                    self.args.backend_image,
                    backend,
                    "alembic",
                    "upgrade",
                    "head",
                )
                assert self.docker("wait", migration, timeout=120) == "0", (
                    "Current migrations failed"
                )
                self.api = self.start(
                    "api",
                    self.args.backend_image,
                    [*backend, "--network-alias", "api", "-p", "127.0.0.1::8000"],
                    "python",
                    "-m",
                    "uvicorn",
                    "app.main:app",
                    "--host",
                    "0.0.0.0",
                    "--port",
                    "8000",
                    "--no-access-log",
                )
                self.docker("network", "connect", ingress, self.api)
                address = self.docker("port", self.api, "8000/tcp").splitlines()[0]
                self.url = "http://" + address
                self.wait(
                    lambda: (
                        self.python(
                            "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/openapi.json',timeout=2).status)"
                        )
                        == "200"
                    ),
                    label="API",
                )
                if self.args.image_source:
                    version = self.python(
                        "import json,urllib.request; print(json.load(urllib.request.urlopen('http://127.0.0.1:8000/openapi.json',timeout=3))['info']['version'])"
                    )
                    if version != self.args.expected_version:
                        raise RuntimeError(
                            "Running API does not expose the expected baked image version"
                        )
                self.values = json.loads(self.python(SEED))
                self.worker = self.start(
                    "worker",
                    self.args.backend_image,
                    backend,
                    "celery",
                    "-A",
                    "app.tasks.celery_app:celery_app",
                    "worker",
                    "--pool=solo",
                    "--concurrency=1",
                    "--queues=ai,maintenance",
                    "--without-gossip",
                    "--without-mingle",
                    "--without-heartbeat",
                    "--loglevel=WARNING",
                )
                self.wait(
                    lambda: self.stats()["counts"] == {}, label="private provider"
                )
                self.exercise()
                self.summary["status"] = "passed"
            except BaseException as error:
                self.summary.update(
                    status="failed", error_type=type(error).__name__, error=str(error)
                )
                if evidence and hasattr(self, "api"):
                    try:
                        (
                            evidence / "research-smoke-authority-diagnostics.jsonl"
                        ).write_text(self.python(DIAGNOSE_CONTEXT))
                    except Exception:
                        pass
                raise
            finally:
                if evidence:
                    for name in self.containers:
                        role = name.removeprefix(self.prefix + "-")
                        try:
                            (evidence / f"research-smoke-{role}.log").write_text(
                                self.docker("logs", name, timeout=10)
                            )
                        except Exception:
                            pass

    def exercise(self):
        session, body, key, accepted = self.accept("success")
        self.dispatch()
        assert self.terminal(accepted["id"])["status"] == "ready", self.inspect_run(
            accepted["id"]
        )
        code, ready = self.http("GET", "/runs/" + accepted["id"])
        assert code == 200 and "[S1]" in ready["answer_markdown"], (code, ready)
        assert "Synthetic stored article evidence" in ready["evidence"][0]["quote"]
        assert any(
            step["tool"] == "get_article_evidence" and step["status"] == "complete"
            for step in ready["steps"]
        )
        assert self.stats()["counts"][body["question"]] == 2
        code, repeated = self.http(
            "POST", f"/sessions/{session['id']}/runs", body, key=key
        )
        assert code == 202 and repeated["id"] == accepted["id"]
        logical = self.inspect_run(accepted["id"])
        duplicate = str(uuid.uuid4())
        self.python(
            "from app.tasks.celery_app import celery_app; celery_app.send_task('app.tasks.research_tasks.generate_research',args=["
            + repr(logical["task_id"])
            + "],task_id="
            + repr(duplicate)
            + "); print('duplicate_sent')"
        )
        self.wait(
            # Production deliberately ignores Redis task results. Its normal
            # Celery lifecycle log proves this distinct delivery was consumed.
            lambda: f"[{duplicate}] succeeded" in self.docker("logs", self.worker),
            label="duplicate delivery consumption",
        )
        assert self.stats()["counts"][body["question"]] == 2
        print(
            "Real API + Redis/Celery: stored source read, cited answer, idempotent acceptance and duplicate delivery passed",
            flush=True,
        )

        _, cancel_body, _, cancel_run = self.accept("cancel")
        self.dispatch()
        self.wait(
            lambda: cancel_body["question"] in self.stats()["waiting"],
            label="inflight cancel fixture",
        )
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(
                self.http,
                "POST",
                f"/runs/{cancel_run['id']}/cancel",
                {"expected_revision": cancel_run["revision"]},
                timeout=30,
            )
            self.wait(
                self.locked_mutation_waiting, seconds=6, label="cancel authority lock"
            )
            self.release(cancel_body["question"])
            code, result = future.result(timeout=30)
        assert code == 200, (code, result)
        assert self.terminal(cancel_run["id"])["status"] == "canceled", (
            self.inspect_run(cancel_run["id"])
        )
        assert self.stats()["counts"][cancel_body["question"]] == 1
        print(
            "Real inflight cancellation: durable canceled state and no second provider call passed",
            flush=True,
        )

        _, withdraw_body, _, withdraw_run = self.accept("withdraw")
        self.dispatch()
        self.wait(
            lambda: withdraw_body["question"] in self.stats()["waiting"],
            label="inflight source fixture",
        )
        mutate = (
            "from sqlalchemy import select; import uuid; from app.db.session import SessionLocal; from app.models.data_policy import DataPolicyState; from app.models.feed import Feed; from app.services.data_access_envelopes import taint_data_access_envelopes_for_feed; db=SessionLocal(); state=db.scalar(select(DataPolicyState).where(DataPolicyState.id==1).with_for_update()); feed=db.get(Feed,uuid.UUID("
            + repr(self.values["feed_id"])
            + ")); feed.handling_label_id=uuid.UUID("
            + repr(self.values["restricted_id"])
            + "); state.revision+=1; db.flush(); taint_data_access_envelopes_for_feed(db,feed_id=feed.id,handling_label_id=feed.handling_label_id,policy_revision=state.revision); db.commit(); print('source_withdrawn'); db.close()"
        )
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self.python, mutate, timeout=35)
            self.wait(
                self.locked_mutation_waiting, seconds=6, label="source policy lock"
            )
            self.release(withdraw_body["question"])
            assert future.result(timeout=35) == "source_withdrawn"
        assert self.terminal(withdraw_run["id"])["status"] in {"blocked", "error"}, (
            self.inspect_run(withdraw_run["id"])
        )
        assert self.stats()["counts"][withdraw_body["question"]] == 1
        assert self.http("GET", "/runs/" + withdraw_run["id"])[0] == 403
        print(
            "Real source withdrawal: subsequent evidence denied and no second provider call passed",
            flush=True,
        )
        self.summary.update(
            scenarios=[
                "source_tool_cited_answer",
                "idempotent_acceptance",
                "duplicate_delivery",
                "inflight_cancel",
                "source_withdrawal",
            ],
            synthetic_provider_calls=sum(self.stats()["counts"].values()),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend-image", default="threatlens-backend:dev")
    parser.add_argument("--postgres-image", default="postgres:16.16")
    parser.add_argument("--redis-image", default=default_redis_image())
    parser.add_argument("--evidence-dir")
    parser.add_argument(
        "--image-source",
        action="store_true",
        help="Use and verify baked image source without checkout overlays",
    )
    parser.add_argument(
        "--expected-version",
        help="Required repository/image version when --image-source is selected",
    )

    def stop(_signal, _frame):
        # Let the normal finally path remove only this run's owned resources
        # when the caller's timeout terminates the qualification process.
        raise KeyboardInterrupt("Owned research qualification interrupted")

    signal.signal(signal.SIGTERM, stop)
    args = parser.parse_args()
    if args.image_source and not args.expected_version:
        parser.error("--image-source requires --expected-version")
    Smoke(args).verify()


if __name__ == "__main__":
    main()
