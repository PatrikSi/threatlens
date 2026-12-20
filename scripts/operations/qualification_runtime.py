"""Owned disposable service/process lifecycle for local topology qualification."""
from __future__ import annotations

import ctypes
import os
import signal
import socket
import subprocess
import threading
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_SUBREAPER_LOCK = threading.Lock()
_SUBREAPER_USERS = 0
_SUBREAPER_PREVIOUS = 0


def _subreaper(acquire: bool) -> None:
    """Adopt/reap owned orphan groups without changing another scope's setting."""
    global _SUBREAPER_USERS, _SUBREAPER_PREVIOUS
    with _SUBREAPER_LOCK:
        libc = ctypes.CDLL(None, use_errno=True)
        if acquire:
            if not _SUBREAPER_USERS:
                previous = ctypes.c_int()
                if (libc.prctl(37, ctypes.byref(previous), 0, 0, 0) != 0
                        or libc.prctl(36, 1, 0, 0, 0) != 0):
                    raise OSError(ctypes.get_errno(), "Cannot supervise owned qualification descendants")
                _SUBREAPER_PREVIOUS = previous.value
            _SUBREAPER_USERS += 1
        else:
            if _SUBREAPER_USERS == 1 and libc.prctl(36, _SUBREAPER_PREVIOUS, 0, 0, 0) != 0:
                raise OSError(ctypes.get_errno(), "Cannot restore qualification supervisor state")
            _SUBREAPER_USERS -= 1


def _leader_exited(process: subprocess.Popen) -> bool:
    # Keep the owned leader unreaped until its group has received the final
    # signal, preventing PID/process-group reuse during descendant cleanup.
    if process.returncode is not None:
        raise RuntimeError("Qualification process ownership was reaped before group cleanup")
    return os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None


def parse_memory_observation(raw: str) -> dict:
    lines = raw.splitlines()
    if len(lines) < 3 or not all(value.isdecimal() for value in lines[:2]):
        raise ValueError("Cgroup memory observations are unavailable or malformed")
    events = {}
    for line in lines[2:]:
        fields = line.split()
        if len(fields) != 2 or not fields[1].isdecimal() or fields[0] in events:
            raise ValueError("Cgroup memory event observations are malformed")
        events[fields[0]] = int(fields[1])
    if not {"oom", "oom_kill"} <= events.keys():
        raise ValueError("Cgroup memory observations lack OOM counters")
    current, peak = map(int, lines[:2])
    if current > peak:
        raise ValueError("Cgroup memory current value exceeds its peak")
    return {"current_bytes": current, "peak_bytes": peak, "events": events}


def clean_environment() -> dict[str, str]:
    allowed = {"PATH", "HOME", "TMPDIR", "LANG", "TZ", "XDG_RUNTIME_DIR"}
    return {key: value for key, value in os.environ.items() if key in allowed or key.startswith(("DOCKER_", "LC_"))}


def require_local_docker() -> dict[str, str]:
    """Resolve context precedence before allowing disposable local creation."""
    environment = clean_environment()
    context = environment.get("DOCKER_CONTEXT")
    host = environment.get("DOCKER_HOST")
    if context or not host:
        arguments = ["docker", "context", "inspect", *([context] if context else []),
                     "--format", "{{.Endpoints.docker.Host}}"]
        result = subprocess.run(arguments, capture_output=True, text=True, timeout=15,
                                check=False, env=environment)
        if result.returncode:
            raise RuntimeError("Unable to establish the qualification Docker endpoint")
        host = result.stdout.strip()
    if not host.startswith("unix://"):
        raise ValueError("Qualification requires a local Docker Unix socket")
    # Bind all later create/inspect/remove calls to the validated socket. A
    # concurrent context switch must not redirect resources or their cleanup.
    environment.pop("DOCKER_CONTEXT", None)
    environment["DOCKER_HOST"] = host
    return environment


def free_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


class DisposableTopology:
    def __init__(self, directory: Path, *, docker_environment: dict[str, str] | None = None):
        self.directory = directory
        self.docker_environment = dict(docker_environment) if docker_environment is not None else clean_environment()
        self.run_id = uuid.uuid4().hex
        self.containers: list[str] = []
        self.processes: dict[str, subprocess.Popen] = {}
        self.logs = []
        self.image_ids: dict[str, str] = {}
        self.cleanup_result: dict = {"status": "not_attempted"}
        self._supervision_enabled = False

    def docker(self, *args: str, timeout: int = 60) -> str:
        result = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout,
                                env=self.docker_environment, check=False)
        if result.returncode:
            raise RuntimeError(f"Disposable Docker operation {args[0]} failed")
        return result.stdout.strip()

    def service(self, service: str, image: str, *args: str, command: list[str] | None = None) -> str:
        name = f"threatlens-qualification-{self.run_id}-{service}"
        self.image_ids[service] = self.docker("image", "inspect", "--format", "{{.Id}}", image)
        self.containers.append(name)
        self.docker("run", "--rm", "--detach", "--name", name, "--label",
                    f"threatlens.qualification.run={self.run_id}",
                    "--label", f"com.docker.compose.project=qualification-{self.run_id}",
                    "--label", f"com.docker.compose.service={service}", *args, image, *(command or []))
        return name

    def start(self, role: str, command: list[str], env: dict[str, str]) -> subprocess.Popen:
        if role in self.processes:
            raise ValueError("An owned qualification role must stop before replacement")
        if not self._supervision_enabled:
            _subreaper(True)
            self._supervision_enabled = True
        log = (self.directory / f"{role}.log").open("a")
        try:
            process = subprocess.Popen(command, cwd=self.directory, env=env, stdout=log,
                                       stderr=subprocess.STDOUT, start_new_session=True)
        except BaseException:
            log.close()
            raise
        self.logs.append(log)
        self.processes[role] = process
        return process

    def stop(self, role: str) -> None:
        process = self.processes.get(role)
        if process is None:
            return
        _leader_exited(process)
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        grace = time.monotonic() + 8
        while not _leader_exited(process) and time.monotonic() < grace:
            time.sleep(.02)
        # A parent exiting is not evidence that prefork children have stopped.
        # Always finish the still-owned group before reaping its leader.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait(timeout=5)
        deadline = time.monotonic() + 5
        while True:
            try:
                child, _status = os.waitpid(-process.pid, os.WNOHANG)
            except ChildProcessError:
                break
            if child == 0:
                if time.monotonic() >= deadline:
                    raise TimeoutError("Owned qualification descendants did not stop")
                time.sleep(.02)
        try:
            os.killpg(process.pid, 0)
        except ProcessLookupError:
            self.processes.pop(role)
        else:
            raise RuntimeError("Owned qualification process group remains after cleanup")

    def memory(self) -> dict[str, int]:
        totals = {}
        for role, process in self.processes.items():
            if _leader_exited(process):
                raise RuntimeError(f"Required qualification process {role} exited")
            waiting, visited, total = [process.pid], set(), 0
            while waiting and len(visited) < 64:
                pid = waiting.pop()
                if pid in visited:
                    continue
                visited.add(pid)
                try:
                    fields = Path(f"/proc/{pid}/status").read_text().splitlines()
                    total += next((int(line.split()[1]) * 1024 for line in fields if line.startswith("VmRSS:")), 0)
                    waiting += [int(value) for value in Path(f"/proc/{pid}/task/{pid}/children").read_text().split()]
                except (OSError, ValueError) as error:
                    if pid == process.pid:
                        raise RuntimeError(f"Required process {role} memory/liveness could not be observed") from error
            totals[role] = total
        return totals

    def container_memory(self) -> dict:
        """Observe only this run's owned services; never enumerate other workloads."""
        result = {}
        for name in self.containers:
            role = name.rsplit("-", 1)[-1]
            raw = self.docker("exec", name, "sh", "-c",
                "cat /sys/fs/cgroup/memory.current /sys/fs/cgroup/memory.peak /sys/fs/cgroup/memory.events", timeout=5)
            result[role] = parse_memory_observation(raw)
        return result

    def close(self) -> None:
        failures = []
        for role in list(self.processes):
            try:
                self.stop(role)
            except (OSError, RuntimeError, subprocess.SubprocessError):
                failures.append(f"process:{role}")
        if self._supervision_enabled:
            try:
                _subreaper(False)
                self._supervision_enabled = False
            except OSError:
                failures.append("process-supervisor-restore")
        label = f"label=threatlens.qualification.run={self.run_id}"
        # Discover actual ownership, including a daemon-accepted create whose
        # client acknowledgement was lost. Never remove by a name alone.
        try:
            containers = self.docker("ps", "--all", "--quiet", "--filter", label, timeout=30).splitlines()
        except (RuntimeError, OSError, subprocess.SubprocessError):
            failures.append("container-discovery")
            containers = []
        remaining = None
        # One additional sweep covers a create completing during the first
        # observation/removal. A failed operation remains a failed gate even if
        # a later attempt succeeds; cleanup still makes bounded best effort.
        for _sweep in range(2):
            for identity in containers:
                try:
                    removed = subprocess.run(["docker", "rm", "--force", "--volumes", identity],
                                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                             timeout=30, check=False, env=self.docker_environment)
                    if removed.returncode:
                        failures.append("container-removal")
                except (OSError, subprocess.SubprocessError):
                    failures.append("container-removal")
            try:
                remaining = None
                remaining = self.docker("ps", "--all", "--quiet", "--filter", label, timeout=30).splitlines()
            except (RuntimeError, OSError, subprocess.SubprocessError):
                failures.append("container-verification")
                break
            if not remaining:
                break
            containers = remaining
        if remaining:
            failures.append("containers-remain")
        for log in self.logs:
            try:
                log.close()
            except OSError:
                failures.append("log-close")
        self.cleanup_result = {"status": "failed" if failures else "passed",
                               "exact_label": label.removeprefix("label="),
                               "remaining_container_ids": remaining,
                               "remaining_process_roles": sorted(self.processes), "errors": failures}
        if failures:
            raise RuntimeError(f"Disposable cleanup could not complete {len(failures)} owned resource operations")


def wait_http(client, path: str, *, timeout: float = 90) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if client.get(path, timeout=1).status_code == 200:
                return
        except Exception:
            pass
        time.sleep(.2)
    raise TimeoutError("Disposable service startup exceeded its deadline")
