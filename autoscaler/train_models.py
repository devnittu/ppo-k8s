"""Train and evaluate the forecasting and PPO models on Alibaba trace data."""

import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error

from .forecast_model import ForecastModel, LAGS
from .observation import build_observation
from .ppo_agent import PPOAgent
from .scaling_policy import CPU_TARGET_PERCENT, MAX_REPLICAS, MIN_REPLICAS

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "autoscaling_timeseries.csv"
OUT = Path(os.getenv("MODEL_OUTPUT_DIR", ROOT / "results"))
OBS_SIZE = 7
TRAIN_FRACTION = 0.75


def load_data(path=DATA):
    frame = pd.read_csv(path).sort_values("interval").reset_index(drop=True)
    required = {
        "interval", "cpu_mean", "cpu_max", "memory_mean",
        "memory_max", "active_containers",
    }
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"Dataset missing columns: {sorted(missing)}")
    if len(frame) <= LAGS + 8:
        raise ValueError("Dataset is too short for a chronological train/test split")
    if not np.isfinite(frame[list(required)].to_numpy(dtype=float)).all():
        raise ValueError("Training data contains non-finite values")
    return frame


def train_forecaster(frame):
    split = max(LAGS + 1, int(len(frame) * TRAIN_FRACTION))
    train_values = frame.cpu_mean.iloc[:split].to_numpy(dtype=float)
    test_values = frame.cpu_mean.iloc[split - LAGS:].to_numpy(dtype=float)
    model = ForecastModel().fit(train_values)
    predictions = model.predict(test_values, len(frame) - split)
    actual = frame.cpu_mean.iloc[split:].to_numpy(dtype=float)
    return model, {
        "train_points": split,
        "test_points": len(actual),
        "target": "cpu_mean",
        "mae_cpu_percent": float(mean_absolute_error(actual, predictions)),
        "rmse_cpu_percent": float(np.sqrt(mean_squared_error(actual, predictions))),
    }


def make_observation(row, replicas, cpu_mean, cpu_max):
    request_rate = float(row.cpu_mean) * 1.5
    return build_observation(
        float(row.cpu_mean),
        float(row.memory_mean) * 5.12,
        request_rate,
        request_rate,
        replicas,
        cpu_mean,
        cpu_mean * 1.5,
        MAX_REPLICAS,
        250.0,
    )


def run_episode(agent, frame, rng, training):
    observations, actions, log_probs, rewards, values = [], [], [], [], []
    replicas = MIN_REPLICAS
    cpu_mean = float(frame.cpu_mean.iloc[0])
    cpu_max = float(frame.cpu_max.iloc[0])
    for row in frame.itertuples():
        state = make_observation(row, replicas, cpu_mean, cpu_max)
        if training:
            action, log_prob, value = agent.act(state, rng=rng)
        else:
            action, log_prob, value = agent.act(state, deterministic=True)
        next_replicas = int(np.clip(replicas + action - 1, MIN_REPLICAS, MAX_REPLICAS))
        capacity = next_replicas * CPU_TARGET_PERCENT
        overload = max(0.0, float(row.cpu_mean) - capacity) / 100.0
        scaling_cost = 0.01 * abs(next_replicas - replicas)
        reward = -(overload + 0.01 * next_replicas + scaling_cost)
        observations.append(state)
        actions.append(action)
        log_probs.append(log_prob)
        rewards.append(reward)
        values.append(value)
        replicas = next_replicas
        cpu_mean = float(row.cpu_mean)
        cpu_max = float(row.cpu_max)
    if training:
        returns = np.zeros(len(rewards))
        running = 0.0
        for index in range(len(rewards) - 1, -1, -1):
            running = rewards[index] + 0.99 * running
            returns[index] = running
        metrics = agent.update(observations, actions, log_probs, returns,
                              returns - np.asarray(values))
    else:
        metrics = {}
    return float(np.sum(rewards)), metrics


def train(frame, epochs=80, seed=7):
    if epochs < 1:
        raise ValueError("epochs must be positive")
    split = max(LAGS + 1, int(len(frame) * TRAIN_FRACTION))
    train_frame = frame.iloc[:split].reset_index(drop=True)
    test_frame = frame.iloc[split:].reset_index(drop=True)
    agent = PPOAgent(obs_size=OBS_SIZE, hidden=32, seed=seed)
    rng = np.random.default_rng(seed)
    history = []
    for _ in range(epochs):
        reward, losses = run_episode(agent, train_frame, rng, training=True)
        history.append({"reward": reward, **losses})
    train_reward, _ = run_episode(agent, train_frame, rng, training=False)
    test_reward, _ = run_episode(agent, test_frame, rng, training=False)
    return agent, {
        "train_epochs": epochs,
        "train_points": len(train_frame),
        "test_points": len(test_frame),
        "train_reward": train_reward,
        "test_reward": test_reward,
        "last_policy_loss": history[-1]["policy_loss"],
        "last_value_loss": history[-1]["value_loss"],
    }


def main():
    frame = load_data()
    forecast_model, forecast_metrics = train_forecaster(frame)
    agent, ppo_metrics = train(frame)
    OUT.mkdir(parents=True, exist_ok=True)
    agent.save(OUT / "ppo_agent.npz")
    metrics = {"dataset": str(DATA), "forecast": forecast_metrics, "ppo": ppo_metrics}
    (OUT / "training_metrics.json").write_text(json.dumps(metrics, indent=2) + "\n",
                                               encoding="utf-8")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
