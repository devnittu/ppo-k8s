"""Train Stable-Baselines3 PPO policy on Kubernetes autoscaling dynamics."""

import json
import os
from pathlib import Path
import numpy as np
from stable_baselines3 import PPO

from autoscaler.kubernetes_env import KubernetesScalingEnv

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = Path(os.getenv("SB3_MODEL_PATH", ROOT / "results" / "ppo_sb3"))
METRICS_OUTPUT = ROOT / "results" / "training_metrics.json"


def train(total_timesteps: int = 15_000) -> Path:
    """Train PPO policy across mixed workload traces with pod startup delays."""
    env = KubernetesScalingEnv(
        workload_scenario="mixed",
        episode_length=240,
        startup_delay_steps=1,
        forecast_horizon_steps=3,
        replica_capacity_rps=60.0,
    )

    model = PPO(
        "MlpPolicy",
        env,
        seed=42,
        device="cpu",
        verbose=0,
        n_steps=128,
        batch_size=64,
        learning_rate=3e-4,
        gamma=0.99,
        gae_lambda=0.95,
        clip_range=0.2,
        ent_coef=0.01,
    )

    print(f"Training SB3 PPO agent for {total_timesteps} timesteps...")
    model.learn(total_timesteps=total_timesteps)

    # Evaluate trained model
    eval_env = KubernetesScalingEnv(
        workload_scenario="spike",
        episode_length=240,
        startup_delay_steps=1,
        forecast_horizon_steps=3,
    )
    obs, _ = eval_env.reset(seed=123)
    episode_reward = 0.0
    slo_violations = 0
    scaling_events = 0

    for _ in range(240):
        action, _ = model.predict(obs, deterministic=True)
        obs, reward, terminated, _, info = eval_env.step(int(action))
        episode_reward += reward
        if info["slo_violated"]:
            slo_violations += 1
        if info["action_delta"] != 0:
            scaling_events += 1
        if terminated:
            break

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    model.save(str(OUTPUT))
    model_path = Path(f"{OUTPUT}.zip")

    metrics = {
        "timesteps": total_timesteps,
        "eval_episode_reward": round(float(episode_reward), 2),
        "slo_violations": slo_violations,
        "slo_violation_rate": round(float(slo_violations / 240.0), 4),
        "scaling_events": scaling_events,
        "model_path": str(model_path),
    }

    with open(METRICS_OUTPUT, "w") as f:
        json.dump(metrics, f, indent=2)

    print(f"Saved trained PPO model to {model_path}")
    print(f"Evaluation metrics: {metrics}")
    return model_path


if __name__ == "__main__":
    train(int(os.getenv("SB3_TIMESTEPS", "15000")))
