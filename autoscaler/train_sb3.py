"""Train a small Stable-Baselines3 PPO policy on the reproducible trace."""

import os
from pathlib import Path

import gymnasium as gym
import numpy as np
from gymnasium import spaces
from stable_baselines3 import PPO

from autoscaler.observation import build_observation

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = Path(os.getenv("SB3_MODEL_PATH", ROOT / "results" / "ppo_sb3"))


class TraceEnv(gym.Env):
    """Minimal deterministic environment for the research policy artifact."""

    metadata = {"render_modes": []}

    def __init__(self, frame=None):
        super().__init__()
        self.length = len(frame) if frame is not None else 256
        self.action_space = spaces.Discrete(3)
        self.observation_space = spaces.Box(-np.inf, np.inf, shape=(7,), dtype=np.float32)
        self.index = 0
        self.replicas = 1
        self.previous_cpu = 10.0

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        self.index = 0
        self.replicas = 1
        self.previous_cpu = 10.0
        return self._observation(), {}

    def _observation(self):
        rate = 20.0 if self.index % 80 < 40 else 200.0
        cpu = min(100.0, rate / 2.0)
        return build_observation(
            cpu, 50.0, rate, rate, self.replicas,
            self.previous_cpu, self.previous_cpu * 1.5, 3, 250.0,
        ).astype(np.float32)

    def step(self, action):
        rate = 20.0 if self.index % 80 < 40 else 200.0
        next_replicas = int(np.clip(self.replicas + int(action) - 1, 1, 3))
        overload = max(0.0, rate - next_replicas * 60.0) / 200.0
        reward = -(overload + 0.01 * next_replicas + 0.01 * abs(next_replicas - self.replicas))
        self.replicas = next_replicas
        self.previous_cpu = min(100.0, rate / 2.0)
        self.index += 1
        terminated = self.index >= self.length
        observation = self._observation() if not terminated else np.zeros(7, dtype=np.float32)
        return observation, reward, terminated, False, {}


def train(total_timesteps: int = 2_000) -> Path:
    model = PPO(
        "MlpPolicy", TraceEnv(), seed=7, device="cpu", verbose=0,
        n_steps=64, batch_size=64,
    )
    model.learn(total_timesteps=total_timesteps)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    model.save(str(OUTPUT))
    return Path(f"{OUTPUT}.zip")


if __name__ == "__main__":
    print(train(int(os.getenv("SB3_TIMESTEPS", "20000"))))
