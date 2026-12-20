"""Authenticated mixed HTTP load through the real proxy, with bounded samples."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
import hashlib
import json
import math
import statistics
import threading
import time
import uuid

RETAINED_SETTLEMENT_SECONDS = 300


def bind_product_openapi(harness, product) -> None:
    """The outer fixture's schema must describe the mounted source under test."""
    harness.openapi = product.openapi


def product_navigation(schema: dict) -> str:
    paths = schema.get("paths", {})
    if not all("get" in paths.get(path, {}) for path in ("/v1/items", "/v1/stats/overview")):
        raise ValueError("Qualification schema does not describe the product API")
    return "cursor" if "get" in paths.get("/v1/items/library", {}) else "offset"


def require_provider_evidence(calls: list[dict], background: dict) -> None:
    if (not calls or any(call.get("success") is not True for call in calls)
            or not background["ai_runs"] > 0
            or not background["ai_runs"] == background["ai_ready"] == background["ai_receipts"] == background["ai_usage"]):
        raise RuntimeError("Positive controlled provider run/receipt/usage evidence does not reconcile")


def validate_item_navigation(payload: dict, navigation: str, previous_cursor: str | None) -> str | None:
    if not isinstance(payload.get("items"), list) or len(payload["items"]) > 25:
        raise ValueError("Invalid bounded item response")
    if navigation != "cursor":
        return None
    following = payload.get("next_cursor")
    if ("next_cursor" not in payload or not isinstance(payload.get("current_cursor"), str)
            or not payload["current_cursor"] or payload.get("page_size") != 25 or not payload.get("as_of")
            or following is not None and (not isinstance(following, str) or not following or len(following) > 8192
                                         or following == previous_cursor)):
        raise ValueError("Invalid cursor navigation response")
    return following


def run_workload(client, control, topology, *, duration: int, concurrency: int,
                 start_exports, max_rss_bytes: int) -> dict:
    identity = control("users")
    login = client.post("/api/v1/auth/login", json={"email": identity["email"], "password": identity["password"]})
    login.raise_for_status()
    csrf = client.cookies.get("threatlens_csrf")
    if not csrf:
        raise RuntimeError("Real authentication did not issue a CSRF token")
    client.headers["x-csrf-token"] = csrf
    seeded = control("qualification-seed")
    control("qualification-dispatch")
    warmup_deadline = time.monotonic() + 60
    while time.monotonic() < warmup_deadline:
        progress = control("qualification-progress", method="GET")
        if progress["classified"] == progress["total"] and progress["with_iocs"] == progress["total"]:
            break
        time.sleep(.5)
    else:
        raise RuntimeError("Synthetic export source preparation did not complete")
    # Concurrent processing uses another source set: modifying the exact accepted
    # export evidence is intentionally rejected by the application snapshot fence.
    processing = control("qualification-seed?stage=processing")
    queued_at = time.monotonic()
    dispatched = control("qualification-dispatch")
    def admit_exports() -> list[str]:
        identities = []
        for group in (0, 1):
            response = client.post("/api/v1/exports/jobs", json={"format": "jsonl",
                "idempotency_key": str(uuid.uuid4()), "filters": {"q": f"exports-group{group}"},
                "options": {"include_article_text": True}})
            if response.status_code != 202:
                raise RuntimeError(f"Background export admission returned {response.status_code}")
            identities.append(response.json()["id"])
        return identities
    jobs = admit_exports()
    if any(client.get(f"/api/v1/exports/jobs/{job}").json()["status"] != "queued" for job in jobs):
        raise RuntimeError("Paused export worker did not retain accepted durable work")
    # Queue admission and API reads continue before the independent export slot
    # starts. The elapsed recovery metric includes this controlled interruption.
    time.sleep(2)
    start_exports()
    measurements, errors, samples = [], [], []
    lock = threading.Lock()
    stop = threading.Event()
    started = time.monotonic()
    paths = ("/api/v1/items?limit=25", "/api/v1/stats/overview", "/api/v1/exports/jobs")

    def reader(index: int) -> None:
        count = index
        while not stop.is_set() and time.monotonic() - started < duration:
            before = time.monotonic()
            try:
                response = client.get(paths[count % len(paths)])
                status = response.status_code
            except Exception:
                status = 0
            elapsed = (time.monotonic() - before) * 1000
            with lock:
                if len(measurements) < 100_000:
                    measurements.append(elapsed)
                if status != 200 and len(errors) < 100:
                    errors.append({"path_class": count % len(paths), "status": status})
            count += 1
            stop.wait(.15)

    recovered = None
    recoveries, artifacts = [], []
    rounds, next_round = 1, 60
    processing_count = len(processing["item_ids"])
    with ThreadPoolExecutor(max_workers=concurrency) as pool, ExitStack() as cleanup:
        # Signal readers before executor shutdown even when an HTTP/control
        # observation raises, so a failed run does not retain load until duration.
        cleanup.callback(stop.set)
        futures = [pool.submit(reader, index) for index in range(concurrency)]
        while time.monotonic() - started < duration:
            memory = topology.memory()
            if sum(memory.values()) > max_rss_bytes:
                stop.set()
                raise RuntimeError("Disposable process memory exceeded the qualification budget")
            progress = control("qualification-progress", method="GET")
            statuses = [client.get(f"/api/v1/exports/jobs/{job}").json()["status"] for job in jobs]
            if any(status in {"failed", "cancelled", "expired"} for status in statuses):
                stop.set()
                raise RuntimeError("A background export failed during qualification")
            if (all(status == "ready" for status in statuses) and progress["classified"] == progress["total"]
                    and progress["with_iocs"] == progress["total"]
                    and len(progress["queue_execution_fresh"]) == 4 and all(progress["queue_execution_fresh"].values())):
                recovered = recovered or (time.monotonic() - queued_at) * 1000
            elapsed = time.monotonic() - started
            if recovered is not None and elapsed >= next_round and duration - elapsed >= 30 and rounds < 6:
                artifacts.extend(download_exports(client, jobs, seeded, round_number=rounds))
                recoveries.append(recovered)
                processing_count += len(control("qualification-seed?stage=processing")["item_ids"])
                queued_at = time.monotonic()
                control("qualification-dispatch")
                jobs = admit_exports()
                recovered = None
                rounds += 1
                next_round += 60
            samples.append({"elapsed_seconds": round(time.monotonic() - started, 3),
                "memory_bytes_by_process_role": memory, "classification_pending": progress["total"] - progress["classified"],
                "ioc_pending": progress["total"] - progress["with_iocs"], "exports_pending": sum(status != "ready" for status in statuses)})
            stop.wait(1)
        stop.set()
        for future in futures:
            future.result(timeout=20)
    if recovered is None:
        raise RuntimeError("Accepted processing/export backlog did not recover within the qualification interval")
    artifacts.extend(download_exports(client, jobs, seeded, round_number=rounds))
    recoveries.append(recovered)
    ordered = sorted(measurements)
    return {"duration_seconds": round(time.monotonic() - started, 3), "http_requests": len(ordered),
        "http_errors": errors, "latency_p50_ms": statistics.median(ordered),
        "latency_p95_ms": ordered[min(len(ordered) - 1, int(len(ordered) * .95))],
        "backlog_recovery_ms": max(recoveries), "recovery_ms_by_round": recoveries,
        "mixed_workload_rounds": rounds, "round_interval_seconds": 60,
        "memory_peak_bytes": max(sum(sample["memory_bytes_by_process_role"].values()) for sample in samples),
        "samples": samples, "seeded_export_items": len(seeded["item_ids"]),
        "seeded_processing_items": processing_count, "article_chars_each": seeded["article_chars_each"],
        "initial_dispatched": dispatched, "disjoint_export_artifacts": artifacts}


def download_exports(client, jobs: list[str], seeded: dict, *, round_number: int) -> list[dict]:
    artifacts = []
    published_ids = set()
    for group, job in enumerate(jobs):
        response = client.get(f"/api/v1/exports/jobs/{job}/download")
        response.raise_for_status()
        if len(response.content) < 100_000:
            raise RuntimeError("Qualification export did not contain the expected full article workload")
        identities = validate_export(response.content, expected=set(seeded["groups"][str(group)]),
                                     article_chars=seeded["article_chars_each"])
        if identities & published_ids:
            raise RuntimeError("The supposedly disjoint exports overlap")
        published_ids.update(identities)
        artifacts.append({"round": round_number, "source_group": group, "item_count": len(identities),
                          "size_bytes": len(response.content), "sha256": hashlib.sha256(response.content).hexdigest()})
    return artifacts


def validate_export(body: bytes, *, expected: set[str], article_chars: int) -> set[str]:
    if len(body) > 10 * 1024**2:
        raise RuntimeError("Qualification export exceeded its bounded artifact size")
    rows = [json.loads(line) for line in body.splitlines() if line.strip()]
    identities = {row["id"] for row in rows}
    if identities != expected or len(rows) != len(expected):
        raise RuntimeError("Export identities/counts do not match the exact selected source group")
    if any(len((row.get("article") or {}).get("text") or "") != article_chars for row in rows):
        raise RuntimeError("Export did not preserve the complete selected article text")
    return identities


def summarize_requests(rows: list[dict]) -> dict:
    values = sorted(row["elapsed_ms"] for row in rows)
    statuses = {}
    for row in rows:
        key = str(row["status"])
        statuses[key] = statuses.get(key, 0) + 1
    successful = sorted(row["elapsed_ms"] for row in rows if row["status"] == 200)
    return {"attempts": len(rows), "status_counts": statuses,
        "p50_ms": round(statistics.median(values), 3) if values else None,
        "p95_ms": round(values[math.ceil(len(values) * .95) - 1], 3) if values else None,
        "successful_p95_ms": round(successful[math.ceil(len(successful) * .95) - 1], 3) if successful else None,
        "sample_qualification": "at_least_30_samples" if len(rows) >= 30 else "small_sample_inconclusive"}


class CapacityRecoveryError(RuntimeError):
    def __init__(self, message: str, *, observations: dict):
        super().__init__(message)
        self.qualification_observations = observations


@contextmanager
def capture_capacity_failure(rows: list[dict], samples: list[dict], producer_errors: list[dict], *, readers: int):
    """Retain completed attempts even when the observation endpoint is saturated."""
    try:
        yield
    except Exception as error:
        response = getattr(error, "response", None)
        raise CapacityRecoveryError(f"Capacity read or observation failed: {type(error).__name__}",
            observations={"readers": readers, "http": summarize_requests(rows), "requests": list(rows),
                "samples": list(samples), "producer_errors": list(producer_errors),
                "observation_error": {"type": type(error).__name__, "status": getattr(response, "status_code", None)}}) from error


def _accept_processing(client, seeded: dict, stages: set[str]) -> list[str]:
    """Use current revision tokens and real credential-bound durable admission."""
    accepted = []
    for _attempt in range(4):
        selections = []
        for feed_id in seeded["feed_ids"]:
            response = client.get("/api/v1/processing/work", params={"feed_id": feed_id, "limit": 100})
            response.raise_for_status()
            selections.extend({key: row[key] for key in ("item_id", "stage", "revision")}
                for row in response.json()["items"] if row["stage"] in stages and row["can_retry"]
                and row["item_id"] in seeded["item_ids"])
        if not selections:
            return accepted
        if len(selections) > 100:
            raise RuntimeError("Qualification processing admission exceeded its source bound")
        result = client.post("/api/v1/processing/recovery-runs", json={"idempotency_key": str(uuid.uuid4()), "items": selections})
        if result.status_code == 202:
            accepted.append(result.json()["id"])
            return accepted
        if result.status_code != 409 or result.json().get("error", {}).get("code") != "processing_conflict":
            raise RuntimeError(f"Canonical processing admission returned {result.status_code}")
    raise RuntimeError("Canonical processing selection did not stabilize within its retry allowance")


def _capacity_exports(client) -> list[str]:
    jobs = []
    for group in (0, 1):
        response = client.post("/api/v1/exports/jobs", json={"format": "jsonl",
            "idempotency_key": str(uuid.uuid4()), "filters": {"q": f"exports-group{group}"},
            "options": {"include_article_text": True}})
        if response.status_code != 202:
            raise RuntimeError(f"Background export admission returned {response.status_code}")
        jobs.append(response.json()["id"])
    return jobs


def _capacity_recovered(progress: dict, background: dict, statuses: list[str], expected_ingest: int) -> bool:
    return bool(all(status == "ready" for status in statuses)
        and progress["classified"] == progress["total"] == progress["with_iocs"]
        and len(progress["queue_execution_fresh"]) == 4 and all(progress["queue_execution_fresh"].values())
        and background["ingested_items"] == background["ingestion_ready"] == expected_ingest
        and not background["processing_pending"] and not sum(background["queue_lengths"].values())
        and not background["unacked"])


def _start_capacity_exports(client, start_exports, *, first_phase: bool) -> list[str]:
    jobs = _capacity_exports(client)
    if first_phase:
        if any(client.get(f"/api/v1/exports/jobs/{job}").json()["status"] != "queued" for job in jobs):
            raise RuntimeError("Stopped export worker did not retain accepted jobs")
        time.sleep(2)
        start_exports()
    return jobs


def _wake_capacity_dispatch(control, next_dispatch: float) -> float:
    if time.monotonic() >= next_dispatch:
        control("qualification-dispatch")
        return time.monotonic() + 5
    return next_dispatch


def _bounded_capacity_memory(topology, maximum: int) -> dict:
    memory = topology.memory()
    if sum(memory.values()) > maximum:
        raise RuntimeError("Qualification process RSS exceeded its budget")
    return memory


def _read_capacity_phase(client, control, topology, *, readers: int, duration: int,
                         navigation: str, expected_ingest: int, max_rss_bytes: int,
                         start_exports, first_phase: bool) -> dict:
    processing = control("qualification-seed?stage=processing")
    _accept_processing(client, processing, {"classification", "ioc"})
    ingested = control("qualification-ingest")
    _accept_processing(client, ingested, {"article"})
    control("qualification-dispatch")
    queued_at = time.monotonic()
    jobs = _start_capacity_exports(client, start_exports, first_phase=first_phase)
    rows, samples, producer_errors, ai_observations = [], [], [], []
    stop, lock = threading.Event(), threading.Lock()
    began = time.monotonic()
    next_dispatch = began + 5

    def reader(identity: int) -> None:
        index, page, cursor = identity, 1, None
        while not stop.is_set() and time.monotonic() - began < duration:
            kind = ("items", "statistics", "exports")[index % 3]
            if kind == "items":
                path = ("/api/v1/items/library?page_size=25" if navigation == "cursor"
                        else f"/api/v1/items?page_size=25&page={page}")
                if cursor:
                    from urllib.parse import quote
                    path += "&cursor=" + quote(cursor, safe="")
            else:
                path = "/api/v1/stats/overview?feed_limit=100" if kind == "statistics" else "/api/v1/exports/jobs"
            started = time.monotonic()
            continued = bool(cursor)
            status, error, size = 0, None, 0
            try:
                response = client.get(path)
                status, size = response.status_code, len(response.content)
                if status == 200 and kind == "items":
                    payload = response.json()
                    following = validate_item_navigation(payload, navigation, cursor)
                    if navigation == "cursor":
                        cursor = following
                    else:
                        page = page + 1 if page < 100 and payload["items"] else 1
            except Exception as exc:
                status, error = 0, type(exc).__name__
            row = {"kind": kind, "status": status, "elapsed_ms": round((time.monotonic() - started) * 1000, 3),
                   "bytes": size, "reader": identity, "route": path.split("?", 1)[0],
                   "cursor_continuation": kind == "items" and continued}
            if error:
                row["error_type"] = error
            with lock:
                if len(rows) >= 100_000:
                    raise RuntimeError("HTTP measurement sample bound exceeded")
                rows.append(row)
            index += 1
            stop.wait(.15)

    def ai_producer() -> None:
        while not stop.is_set() and time.monotonic() - began < duration:
            started = time.monotonic()
            try:
                outcome = control("qualification-ai", timeout=30)
                ai_observations.append({"success": outcome.get("success") is True,
                    "elapsed_ms": round((time.monotonic() - started) * 1000, 3)})
                if outcome.get("success") is not True:
                    producer_errors.append({"kind": "controlled_provider", "error": "application_rejected"})
                    break
            except Exception as exc:
                producer_errors.append({"kind": "controlled_provider", "error": type(exc).__name__})
                break
            stop.wait(2)

    recovered = None
    with capture_capacity_failure(rows, samples, producer_errors, readers=readers), ThreadPoolExecutor(max_workers=readers + 1) as pool, ExitStack() as cleanup:
        cleanup.callback(stop.set)
        futures = [pool.submit(reader, identity) for identity in range(readers)]
        futures.append(pool.submit(ai_producer))
        while time.monotonic() - began < duration:
            next_dispatch = _wake_capacity_dispatch(control, next_dispatch)
            memory = _bounded_capacity_memory(topology, max_rss_bytes)
            progress = control("qualification-progress", method="GET")
            background = control("qualification-capacity-progress", method="GET")
            statuses = [client.get(f"/api/v1/exports/jobs/{job}").json()["status"] for job in jobs]
            if any(status in {"failed", "cancelled", "expired"} for status in statuses):
                raise RuntimeError("Accepted export did not remain recoverable")
            if recovered is None and _capacity_recovered(progress, background, statuses, expected_ingest):
                recovered = round((time.monotonic() - queued_at) * 1000, 3)
            samples.append({"elapsed_seconds": round(time.monotonic() - began, 3),
                "process_rss_bytes_by_role": memory, **background,
                "classification_pending": progress["total"] - progress["classified"],
                "ioc_pending": progress["total"] - progress["with_iocs"],
                "exports_pending": sum(status != "ready" for status in statuses)})
            stop.wait(1)
        stop.set()
        for future in futures:
            future.result(timeout=35)
    load_elapsed = time.monotonic() - began
    until = time.monotonic() + RETAINED_SETTLEMENT_SECONDS
    next_dispatch = time.monotonic()
    while True:
        next_dispatch = _wake_capacity_dispatch(control, next_dispatch)
        _bounded_capacity_memory(topology, max_rss_bytes)
        progress = control("qualification-progress", method="GET")
        background = control("qualification-capacity-progress", method="GET")
        statuses = [client.get(f"/api/v1/exports/jobs/{job}").json()["status"] for job in jobs]
        if _capacity_recovered(progress, background, statuses, expected_ingest):
            break
        if time.monotonic() >= until:
            raise CapacityRecoveryError("Accepted background work did not settle within the recovery deadline",
                observations={"progress": progress, "background": background, "export_statuses": statuses,
                              "http": summarize_requests(rows), "producer_errors": producer_errors})
        time.sleep(.5)
    require_provider_evidence(ai_observations, background)
    errors = [row for row in rows if row["status"] != 200]
    return {"readers": readers, "duration_seconds": round(load_elapsed, 3), "arrival_model": "paced_closed_loop_150ms",
        "http": summarize_requests(rows), "by_path": {kind: summarize_requests([r for r in rows if r["kind"] == kind])
            for kind in ("items", "statistics", "exports")},
        "http_errors": errors, "requests": rows, "samples": samples,
        "backlog_recovery_ms": recovered or round((time.monotonic() - queued_at) * 1000, 3),
        "recovered_under_read_load": recovered is not None, "final_background": background,
        "controlled_provider_calls": ai_observations, "producer_errors": producer_errors,
        "processing_items": len(processing["item_ids"]),
        "memory_peak_bytes": max(sum(row["process_rss_bytes_by_role"].values()) for row in samples),
        "export_jobs": jobs}


def run_read_capacity_workload(client, control, topology, *, duration: int, reader_phases: list[int],
                               retained_items: int, article_bytes: int, start_exports, max_rss_bytes: int,
                               expected_navigation: str = "auto") -> dict:
    identity = control("users")
    login = client.post("/api/v1/auth/login", json={"email": identity["email"], "password": identity["password"]})
    login.raise_for_status()
    csrf = client.cookies.get("threatlens_csrf")
    if not csrf:
        raise RuntimeError("Real authentication did not issue CSRF authority")
    client.headers["x-csrf-token"] = csrf
    corpus = control(f"qualification-retained?items={retained_items}&article_bytes={article_bytes}&owner_id={identity['id']}", timeout=240)
    seeded = control("qualification-seed")
    _accept_processing(client, seeded, {"classification", "ioc"})
    control("qualification-dispatch")
    until = time.monotonic() + RETAINED_SETTLEMENT_SECONDS
    next_dispatch = time.monotonic() + 5
    while True:
        next_dispatch = _wake_capacity_dispatch(control, next_dispatch)
        _bounded_capacity_memory(topology, max_rss_bytes)
        progress = control("qualification-progress", method="GET")
        if progress["classified"] == progress["total"] == progress["with_iocs"]:
            break
        if time.monotonic() >= until:
            raise CapacityRecoveryError("Synthetic export evidence did not prepare before the load deadline",
                observations={"progress": progress, "background": control("qualification-capacity-progress", method="GET")})
        time.sleep(.5)
    schema = client.get("/api/openapi.json")
    schema.raise_for_status()
    navigation = product_navigation(schema.json())
    if expected_navigation != "auto" and navigation != expected_navigation:
        raise RuntimeError("Product navigation capability did not match the declared source expectation")
    phases, artifacts = [], []
    for index, readers in enumerate(reader_phases):
        phase = _read_capacity_phase(client, control, topology, readers=readers, duration=duration,
            navigation=navigation, expected_ingest=12 * (index + 1), max_rss_bytes=max_rss_bytes,
            start_exports=start_exports, first_phase=index == 0)
        artifacts.extend(download_exports(client, phase.pop("export_jobs"), seeded, round_number=index + 1))
        phases.append(phase)
    rows = [row for phase in phases for row in phase["requests"]]
    overall = summarize_requests(rows)
    return {"measurement_contract": "retained-http-mixed-v3", "navigation": navigation, "corpus": corpus,
        "expected_navigation": expected_navigation,
        "dispatch_contract": "canonical-credential-bound-recovery-API; production dispatcher wake every 5 seconds; normal repair grace",
        "warmup_settlement_ceiling_seconds": RETAINED_SETTLEMENT_SECONDS,
        "reader_phases": phases, "http_requests": len(rows), "http_errors": [r for r in rows if r["status"] != 200],
        "latency_p50_ms": overall["p50_ms"], "latency_p95_ms": overall["p95_ms"],
        "producer_errors": [error for phase in phases for error in phase["producer_errors"]],
        "memory_peak_bytes": max(phase["memory_peak_bytes"] for phase in phases),
        "disjoint_export_artifacts": artifacts,
        "backlog_recovery_ms": max(phase["backlog_recovery_ms"] for phase in phases)}
