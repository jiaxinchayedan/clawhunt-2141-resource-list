"""HTTP load test for GET /api/mini/resources.

Example::

    python scripts/bench_resources.py --base-url http://127.0.0.1:8014 \
        --requests 1000 --concurrency 50 --json-out docs/bench-raw.json

The primary scenario (``latest``) must satisfy P95 < 300 ms; the script exits
non-zero otherwise. All data is fictional.

A thread pool is used on purpose: on Windows an asyncio httpx client saturates
before the server does, which would report the client's queueing as API latency.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import math
import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import httpx

NAMESPACE = uuid.UUID("9b6c1e2a-2141-4c00-9a00-000000002141")
VERIFIED_MEMBER = str(uuid.uuid5(NAMESPACE, "member-1"))


def match_headers() -> dict[str, str]:
    secret = os.getenv("MEMBER_AUTH_SECRET", "")
    if not secret:
        raise SystemExit("MEMBER_AUTH_SECRET is required for the match scenario")
    signature = hmac.new(
        secret.encode("utf-8"), VERIFIED_MEMBER.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return {"X-Member-Id": VERIFIED_MEMBER, "X-Member-Signature": signature}


SCENARIOS = {
    "latest": {"params": {"sort": "latest", "limit": 20}, "headers": {}},
    "hot": {"params": {"sort": "hot", "limit": 20}, "headers": {}},
    "keyword": {"params": {"keyword": "质检", "limit": 20}, "headers": {}},
    "match": {"params": {"sort": "match", "limit": 20}, "headers": "signed"},
}


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return math.nan
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100.0 * len(ordered)))
    return ordered[rank - 1]


def run_scenario(base_url: str, name: str, requests: int, concurrency: int,
                 warmup: int) -> dict:
    cfg = SCENARIOS[name]
    headers = match_headers() if cfg["headers"] == "signed" else cfg["headers"]
    latencies: list[float] = []
    statuses: dict[int, int] = {}
    lock = threading.Lock()
    local = threading.local()
    clients: list[httpx.Client] = []
    clients_lock = threading.Lock()

    def client_for_thread() -> httpx.Client:
        client = getattr(local, "client", None)
        if client is None:
            client = httpx.Client(
                base_url=base_url,
                timeout=15.0,
                # One keep-alive connection per worker thread: a single shared
                # client serialises on its pool lock on Windows and would show
                # up as fake server latency.
                limits=httpx.Limits(max_connections=1, max_keepalive_connections=1),
                trust_env=False,
            )
            local.client = client
            with clients_lock:
                clients.append(client)
        return client

    with httpx.Client(base_url=base_url, timeout=15.0, trust_env=False) as warm_client:
        for _ in range(warmup):
            resp = warm_client.get("/api/mini/resources", params=cfg["params"],
                                   headers=headers)
            resp.raise_for_status()

        def one() -> None:
            client = client_for_thread()
            started = time.perf_counter()
            try:
                resp = client.get(
                    "/api/mini/resources", params=cfg["params"],
                    headers=headers,
                )
                status = resp.status_code
            except Exception:
                status = -1
            elapsed = (time.perf_counter() - started) * 1000.0
            with lock:
                latencies.append(elapsed)
                statuses[status] = statuses.get(status, 0) + 1

        started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            list(pool.map(lambda _: one(), range(requests)))
        wall = time.perf_counter() - started

    for client in clients:
        client.close()

    errors = sum(count for status, count in statuses.items() if status != 200)
    return {
        "scenario": name,
        "params": cfg["params"],
        "requests": requests,
        "concurrency": concurrency,
        "p50_ms": round(percentile(latencies, 50), 2),
        "p95_ms": round(percentile(latencies, 95), 2),
        "p99_ms": round(percentile(latencies, 99), 2),
        "max_ms": round(max(latencies), 2),
        "mean_ms": round(sum(latencies) / len(latencies), 2),
        "throughput_rps": round(requests / wall, 2),
        "error_rate": round(errors / requests, 4),
        "status_counts": {str(k): v for k, v in sorted(statuses.items())},
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8014")
    parser.add_argument("--requests", type=int, default=1000)
    parser.add_argument("--concurrency", type=int, default=50)
    parser.add_argument("--warmup", type=int, default=50)
    parser.add_argument("--scenario", choices=[*SCENARIOS, "all"], default="all")
    parser.add_argument("--json-out", default="")
    args = parser.parse_args()

    names = list(SCENARIOS) if args.scenario == "all" else [args.scenario]
    results = []
    for name in names:
        print(f"[bench] {name}: {args.requests} requests / {args.concurrency} concurrent")
        results.append(
            run_scenario(
                args.base_url, name, args.requests, args.concurrency, args.warmup
            )
        )

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "base_url": args.base_url,
        "warmup": args.warmup,
        "results": results,
    }
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    header = f"{'scenario':<10}{'P50':>9}{'P95':>9}{'P99':>9}{'max':>9}{'err':>8}{'rps':>9}"
    print(header)
    for row in results:
        print(
            f"{row['scenario']:<10}{row['p50_ms']:>8.1f} {row['p95_ms']:>8.1f} "
            f"{row['p99_ms']:>8.1f} {row['max_ms']:>8.1f} "
            f"{row['error_rate']:>7.2%} {row['throughput_rps']:>8.1f}"
        )

    failures = []
    for row in results:
        if row["error_rate"] > 0:
            failures.append(f"{row['scenario']}: non-2xx rate {row['error_rate']:.2%}")
        if row["p95_ms"] >= 300:
            failures.append(f"{row['scenario']}: P95 {row['p95_ms']} ms >= 300 ms")
    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        return 1
    worst = max(results, key=lambda row: row["p95_ms"])
    print(
        f"PASS: all {len(results)} scenario(s) P95 < 300 ms; "
        f"worst {worst['scenario']} {worst['p95_ms']} ms"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
