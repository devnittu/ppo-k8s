"""Send reproducible workload patterns to the live demo application."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import random
import time

import requests

from autoscaler.workload_generator import generate_rate


def run(
    target_url: str,
    scenario: str,
    duration_seconds: int,
    seed: int = 42,
    fixed_rate: int | None = None,
) -> None:
    if duration_seconds < 1:
        raise ValueError("duration_seconds must be positive")
    started = time.monotonic()
    interval = 0

    def send_request() -> None:
        response = requests.post(f"{target_url.rstrip('/')}/work", timeout=2)
        response.raise_for_status()

    while time.monotonic() - started < duration_seconds:
        rate = fixed_rate if fixed_rate is not None else max(
            1, round(generate_rate(scenario, interval, random.Random(seed + interval)))
        )
        deadline = time.monotonic() + 1
        with ThreadPoolExecutor(max_workers=min(rate, 600)) as executor:
            futures = [executor.submit(send_request) for _ in range(rate)]
            for future in futures:
                future.result()
        interval += 1
        time.sleep(max(0.0, deadline - time.monotonic()))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target-url", default="http://127.0.0.1:8001")
    parser.add_argument("--scenario", choices=("steady", "spike", "ramp", "periodic"), default="spike")
    parser.add_argument("--duration-seconds", type=int, default=180)
    parser.add_argument("--rate", type=int, default=None, help="Override the scenario rate in requests/second")
    args = parser.parse_args()
    run(args.target_url, args.scenario, args.duration_seconds, fixed_rate=args.rate)


if __name__ == "__main__":
    main()
