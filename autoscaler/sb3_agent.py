"""Stable-Baselines3 PPO adapter with the controller's three-action contract."""

from pathlib import Path

import numpy as np


class SB3PPOAgent:
    """Load a SB3 PPO policy and expose the same action interface as PPOAgent."""

    def __init__(self, model):
        self._model = model

    def act(self, observation, deterministic=False, rng=None):
        del rng
        action, _ = self._model.predict(
            np.asarray(observation, dtype=np.float32), deterministic=deterministic
        )
        action_index = int(np.asarray(action).reshape(-1)[0])
        if action_index not in (0, 1, 2):
            raise ValueError(f"SB3 policy returned invalid action: {action_index}")
        return action_index, 0.0, 0.0

    @classmethod
    def load(cls, path: str | Path) -> "SB3PPOAgent":
        try:
            from stable_baselines3 import PPO
        except ImportError as exc:
            raise RuntimeError("stable-baselines3 is required to load a SB3 PPO model") from exc
        return cls(PPO.load(str(path), device="cpu"))
