#!/usr/bin/env python3
"""Measure a disposable, revision-matched ThreatLens runtime without host app code."""

from __future__ import annotations

import argparse
import json
import math
import os
import signal
import sys
import tempfile
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from image_capacity_fixture import OBSERVE, PROVIDER_OBSERVATION, QUEUE_DEPTH, SEED
from image_capacity_stack import QualificationFailure, Stack, image_set, require

PATHS = {
    "library": "/items/library?page_size=25",
    "search": "/items/library?page_size=25&q=ProductX",
    "detail": "/items/{item_id}",
    "graph": "/items/{item_id}/graph?related_item_limit=16",
    "overview": "/stats/overview?days=30&feed_limit=100",
    "series": "/stats/feed-timeseries?days=30&top_feeds=5",
    "heatmap": "/stats/activity-heatmap?days=30",
    "radar": "/stats/signal-radar?days=30",
}
MIX = (
    "library",
    "overview",
    "search",
    "detail",
    "series",
    "graph",
    "library",
    "heatmap",
    "overview",
    "radar",
)
BATCH_INTERVAL = 20


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class RequestFailure(Exception):
    pass


def api(url, token, path, *, post=False, body=None, expected=200):
    headers = {"Authorization": "Bearer " + token}
    if post:
        headers.update({"Idempotency-Key": str(uuid.uuid4()), "Content-Type": "application/json"})
    request = Request(
        url + path,
        method="POST" if post else "GET",
        headers=headers,
        data=None if body is None else json.dumps(body).encode(),
    )
    try:
        # Never pass credentials to proxy environment variables or redirects.
        with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=15) as response:
            if response.status != expected:
                raise RequestFailure(f"HTTP {response.status}")
            data = response.read(4_000_001)
            if len(data) > 4_000_000:
                raise RequestFailure("Oversized response")
            result = json.loads(data)
            if not isinstance(result, dict):
                raise RequestFailure("Unexpected response")
            return result
    except HTTPError as exc:
        exc.close()
        raise RequestFailure(f"HTTP {exc.code}") from None


def read(stack, seed, token, role):
    path = PATHS[role].format(item_id=seed["item_id"])
    payload = api(stack.url, token, path)
    require(seed["hidden_feed"] not in json.dumps(payload), "Restricted source disclosed")
    if role in {"library", "search"}:
        require(len(payload["items"]) == 25 and payload["next_cursor"], "Incomplete library page")
    elif role == "detail":
        require(payload["id"] == seed["item_id"], "Wrong article detail")
    elif role == "graph":
        items = [n for n in payload["nodes"] if n["id"].startswith("item:")]
        require(len(items) == 17, "Expected root and sixteen related articles")
    elif role == "overview":
        require(
            seed["visible"]
            <= payload["totals"]["items_total"]
            <= seed["visible"] + 4 * len(seed["live_ids"]),
            "Unexpected visible article count",
        )
    else:
        require(
            payload[{"series": "series", "heatmap": "rows", "radar": "total"}[role]], "Missing statistics"
        )
    return payload


def preflight(stack, seed):
    token = seed["tokens"][1]
    require(
        read(stack, seed, token, "overview")["totals"]["items_total"] == seed["visible"],
        "Unexpected initial visible article count",
    )
    first = read(stack, seed, token, "library")
    second = api(stack.url, token, PATHS["library"] + "&cursor=" + quote(first["next_cursor"], safe=""))
    require(
        len({i["id"] for i in first["items"] + second["items"]}) == 50 and first["as_of"] == second["as_of"],
        "Cursor did not preserve the page boundary",
    )
    read(stack, seed, token, "graph")


def pulse(stack, seed, batch):
    token = seed["tokens"][1 + batch % (len(seed["tokens"]) - 1)]
    response = api(
        stack.url, seed["tokens"][0], f"/feeds/{seed['live_ids'][batch]}/refresh", post=True, expected=202
    )
    require(response["status"] == "queued", "Refresh not queued")
    session = api(
        stack.url,
        token,
        "/research/sessions",
        post=True,
        expected=201,
        body={"title": f"Synthetic capacity {batch}"},
    )
    body = {
        "expected_revision": session["revision"],
        "question": f"capacity-{batch}",
        "scope": {"item_ids": [seed["item_id"]]},
        "budget": {"max_steps": 4, "max_sources": 3, "max_tokens": 24000, "max_elapsed_seconds": 180},
    }
    run = api(
        stack.url,
        token,
        f"/research/sessions/{uuid.UUID(session['id'])}/runs",
        post=True,
        body=body,
        expected=202,
    )
    return token, uuid.UUID(run["id"])


def settled(stack, seed, runs, report):
    expected = len(runs) * 4
    terminal = set()
    started = time.monotonic()
    while time.monotonic() - started < 120:
        for token, identifier in runs:
            if identifier in terminal:
                continue
            status = api(stack.url, token, f"/research/runs/{identifier}/status")["status"]
            require(status not in {"error", "blocked", "canceled"}, "Research failed")
            if status == "ready":
                terminal.add(identifier)
        observation = stack.python("api", OBSERVE)
        report["workers"] = dict(
            **observation, research_ready=len(terminal), settle_seconds=round(time.monotonic() - started, 2)
        )
        if observation == {
            "ingested": expected,
            "articles": expected,
            "processed": expected,
            "errors": 0,
        } and len(terminal) == len(runs):
            break
        time.sleep(2)
    else:
        raise QualificationFailure("Workers did not settle")
    calls = stack.python("provider", PROVIDER_OBSERVATION)
    require(calls == {f"capacity-{i}": 2 for i in range(len(runs))}, "Unexpected provider calls")
    report["workers"]["provider_calls"] = sum(calls.values())
    total = read(stack, seed, seed["tokens"][1], "overview")["totals"]["items_total"]
    require(total == seed["visible"] + expected, "Incorrect final statistics")
    report["visible_after"] = total


def summarize(samples):
    if not samples:
        return {"samples": 0}
    ordered = sorted(samples)
    return {
        "samples": len(samples),
        **{f"p{p}": round(ordered[math.ceil(p * len(samples) / 100) - 1], 2) for p in (50, 95, 99)},
        "max": round(ordered[-1], 2),
    }


def timed_read(stack, seed, token, role, due):
    start = time.monotonic()
    try:
        read(stack, seed, token, role)
        error = None
    except RequestFailure as exc:
        error = str(exc)
    except Exception as exc:  # noqa: BLE001 - preserve a bounded error class for each scheduled read
        error = type(exc).__name__
    return (start - due) * 1000, (time.monotonic() - start) * 1000, error


def produce(stack, seed, batch, due):
    start = time.monotonic()
    run = pulse(stack, seed, batch)
    return run, {
        "lag_ms": round((start - due) * 1000, 2),
        "acceptance_ms": round((time.monotonic() - start) * 1000, 2),
        "queue_depth": stack.python("api", QUEUE_DEPTH),
    }


def exercise(stack, seed, options, report):
    # Fixed offer rate and finite concurrency. Keep all misses in the denominator
    # instead of queuing unbounded work or slowing the clock under pressure.
    readers = []
    producers = []
    dropped = Counter()
    active = set()
    tokens = seed["tokens"][1:]
    planned = options.seconds * options.rate
    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=options.readers) as pool, ThreadPoolExecutor(max_workers=1) as writer:
        for i in range(planned):
            due = start + i / options.rate
            time.sleep(max(0, due - time.monotonic()))
            if i % (BATCH_INTERVAL * options.rate) == 0:
                producers.append(writer.submit(produce, stack, seed, len(producers), due))
            role = MIX[i % len(MIX)]
            active = {f for f in active if not f.done()}
            if len(active) >= options.readers or time.monotonic() - due >= 1 / options.rate:
                dropped[role] += 1
                continue
            future = pool.submit(
                timed_read, stack, seed, tokens[(i + i // len(MIX)) % len(tokens)], role, due
            )
            active.add(future)
            readers.append((role, future))
        time.sleep(max(0, start + options.seconds - time.monotonic()))
    elapsed = time.monotonic() - start
    latencies = {role: [] for role in PATHS}
    errors = Counter()
    lag = []
    for role, future in readers:
        delay, elapsed_ms, error = future.result()
        lag.append(delay)
        if error:
            errors[f"{role} {error}"] += 1
        else:
            latencies[role].append(elapsed_ms)
    succeeded = sum(map(len, latencies.values()))
    report.update(
        elapsed_seconds=round(elapsed, 2),
        scheduled_reads=planned,
        successful_reads=succeeded,
        successful_reads_per_second=round(succeeded / elapsed, 2),
        dropped_reads=dict(dropped),
        read_errors=dict(errors),
        start_delay_ms=summarize(lag),
        read_ms={role: summarize(samples) for role, samples in latencies.items()},
        batches=[],
    )
    runs = []
    for producer in producers:
        run, details = producer.result()
        report["batches"].append(details)
        runs.append(run)
    require(len(runs) == len(seed["live_ids"]), "Missing worker batch")
    settled(stack, seed, runs, report)
    require(succeeded == planned and all(latencies.values()), "Missing or unsuccessful reads")


def verify_health(snapshot):
    for role, sample in snapshot.items():
        state = "exited" if role == "migrate" else "running"
        require(
            sample["status"] == state
            and sample["exit"] == 0
            and not sample["oom"]
            and sample["restarts"] == 0,
            f"Unexpected state for {role}",
        )
        require(
            sample["memory_limit"] > 0 and sample["cpus"] > 0 and sample["pid_limit"] > 0,
            f"Missing resource limits for {role}",
        )
        if role == "migrate":
            continue
        events = sample["memory"]["events"]
        require(
            sample["health"] in {None, "healthy"} and not (events["oom"] or events["oom_kill"]),
            f"Unhealthy runtime for {role}",
        )


def run(stack, options, report):
    report["project"] = stack.project
    report["owner"] = stack.owner
    report["phase"] = "prepare"
    report["images"] = stack.prepare()
    report["phase"] = "start"
    stack.start()
    report["phase"] = "schema"
    report["schema"] = stack.verify_schema()
    report["phase"] = "seed"
    started = time.monotonic()
    seed = stack.python(
        "api", SEED, options.items, math.ceil(options.seconds / BATCH_INTERVAL), options.readers, timeout=600
    )
    report["seed_seconds"] = round(time.monotonic() - started, 2)
    report["visible_before"] = seed["visible"]
    report["phase"] = "preflight"
    preflight(stack, seed)
    report["before"] = stack.snapshot()
    verify_health(report["before"])
    report["phase"] = "exercise"
    try:
        exercise(stack, seed, options, report)
    finally:
        report["after"] = stack.snapshot()
        report["remaining_queues"] = stack.python("api", QUEUE_DEPTH)
    verify_health(report["after"])
    if report["schema"]["metrics_available"]:
        report["phase"] = "metrics"
        report["metrics_series"] = stack.metrics()
    report["phase"] = "complete"


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", default=os.environ.get("THREATLENS_DEV_IMAGE_TAG"))
    parser.add_argument(
        "--smoke", action="store_true", help="Small fixtures, permit a different matching local image set"
    )
    parser.add_argument("--items", type=int, required=True)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--readers", type=int, default=8, choices=range(1, 17))
    parser.add_argument(
        "--rate", type=int, default=6, choices=range(1, 21), help="Offered GET requests per second"
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if not args.tag:
        parser.error("--tag or THREATLENS_DEV_IMAGE_TAG is required")
    try:
        image_set(args.tag)
    except QualificationFailure:
        parser.error("Invalid local image tag")
    if args.smoke:
        if not (1000 <= args.items <= 10000 and 5 <= args.seconds <= 60):
            parser.error("Smoke requires 1k–10k articles and 5–60 seconds")
    elif not (100000 <= args.items <= 500000 and 30 <= args.seconds <= 300):
        parser.error("Capacity requires 100k–500k articles and 30–300 seconds")
    if args.seconds * args.rate < len(MIX):
        parser.error("Too few requests for the workload mix")
    return args


def interrupted(*_):
    raise KeyboardInterrupt


def main(argv=None):
    options = arguments(argv)
    report = {
        "schema_version": 1,
        "mode": "smoke" if options.smoke else "measurement",
        "status": "failed",
        "phase": "init",
        "started": datetime.now(UTC).isoformat(),
        "items": options.items,
        "tag": options.tag,
        "seconds": options.seconds,
        "rate": options.rate,
        "readers": options.readers,
        "mix": MIX,
        "cleanup": "not_started",
    }
    # Reserve the output first. Never overwrite another run.
    with options.output.open("x", encoding="utf-8") as output:
        previous = {sig: signal.signal(sig, interrupted) for sig in (signal.SIGTERM, signal.SIGINT)}
        try:
            with tempfile.TemporaryDirectory(prefix="tlcapacity-") as directory:
                stack = Stack(Path(directory), options.tag, options.smoke)
                print(f"Isolated project {stack.project} owner {stack.owner}", flush=True)
                try:
                    run(stack, options, report)
                finally:
                    for sig in previous:
                        signal.signal(sig, signal.SIG_IGN)
                    report["cleanup"] = "failed"
                    stack.close()
                    report["cleanup"] = "verified"
            report["status"] = "completed"
        except (KeyboardInterrupt, Exception) as exc:  # noqa: BLE001 - record cleanup and suppress secret values
            # Do not echo arbitrary subprocess arguments, tracebacks, URLs or response bodies.
            report["error"] = (
                str(exc) if isinstance(exc, (RequestFailure, QualificationFailure)) else type(exc).__name__
            )
        finally:
            report["finished"] = datetime.now(UTC).isoformat()
            json.dump(report, output, indent=2, sort_keys=True)
            output.write("\n")
            for sig, handler in previous.items():
                signal.signal(sig, handler)
    print(f"{report['mode']} {report['status']} ({report['phase']}), cleanup {report['cleanup']}")
    return int(report["status"] != "completed")


if __name__ == "__main__":
    sys.exit(main())
