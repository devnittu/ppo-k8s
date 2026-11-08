"""Shared PPO observation construction for training and live inference."""

import numpy as np


def build_observation(
    cpu_percent: float,
    memory_mb: float,
    request_rate_rps: float,
    predicted_rps: float,
    replicas: int,
    previous_cpu: float,
    previous_rps: float,
    max_replicas: int,
    max_request_rate: float,
) -> np.ndarray:
    return np.array(
        [
            cpu_percent / 100.0,
            memory_mb / 512.0,
            request_rate_rps / max_request_rate,
            predicted_rps / max_request_rate,
            replicas / max_replicas,
            (cpu_percent - previous_cpu) / 100.0,
            (request_rate_rps - previous_rps) / max_request_rate,
        ],
        dtype=float,
    )
