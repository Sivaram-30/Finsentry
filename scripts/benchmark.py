import argparse
import math
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter
from uuid import uuid4

import httpx

URL = "http://127.0.0.1:8000/transactions/score"
FEATURES = {f"V{i}": 0.0 for i in range(1, 29)}
FEATURES["Amount"] = 50.0


def send_transaction(client):
    return client.post(
        URL,
        json={
            "transaction_id": f"bench-{uuid4().hex}",
            "features": FEATURES,
        },
    )


def run_worker(deadline):
    latencies = []
    errors = 0

    with httpx.Client(timeout=5.0) as client:
        while perf_counter() < deadline:
            started = perf_counter()
            try:
                response = send_transaction(client)
            except httpx.RequestError:
                errors += 1
                continue

            if response.status_code == 200:
                latencies.append((perf_counter() - started) * 1000)
            else:
                errors += 1

    return latencies, errors


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--clients", type=int, required=True)
    parser.add_argument("--seconds", type=int, required=True)
    args = parser.parse_args()

    with httpx.Client(timeout=5.0) as client:
        for _ in range(20):
            send_transaction(client).raise_for_status()

    latencies = []
    errors = 0
    with ThreadPoolExecutor(max_workers=args.clients) as pool:
        started = perf_counter()
        deadline = started + args.seconds
        workers = [pool.submit(run_worker, deadline) for _ in range(args.clients)]

        for worker in workers:
            worker_latencies, worker_errors = worker.result()
            latencies.extend(worker_latencies)
            errors += worker_errors

        elapsed = perf_counter() - started

    print(f"Clients: {args.clients} | Elapsed: {elapsed:.2f} s")
    print(f"Successful requests: {len(latencies):,} | Errors: {errors:,}")
    print(f"Throughput: {len(latencies) / elapsed:.2f} requests/s")

    if latencies:
        latencies.sort()
        p95 = latencies[math.ceil(0.95 * len(latencies)) - 1]
        print(f"p95 latency: {p95:.2f} ms")


if __name__ == "__main__":
    main()