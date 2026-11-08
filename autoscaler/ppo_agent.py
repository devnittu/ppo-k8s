"""Standalone NumPy PPO agent for optional policy-learning experiments."""

import numpy as np


class PPOAgent:
    """Discrete three-action PPO actor/critic kept independent from forecasting."""

    def __init__(self, obs_size=7, hidden=64, seed=7):
        rng = np.random.default_rng(seed)
        self.params = {
            "w1": rng.normal(0, np.sqrt(2 / obs_size), (obs_size, hidden)),
            "b1": np.zeros(hidden), "wa": rng.normal(0, .01, (hidden, 3)),
            "ba": np.zeros(3), "wv": rng.normal(0, .01, (hidden, 1)),
            "bv": np.zeros(1),
        }

    def forward(self, observations):
        params = self.params
        hidden = np.tanh(np.asarray(observations) @ params["w1"] + params["b1"])
        logits = hidden @ params["wa"] + params["ba"]
        logits -= logits.max(axis=-1, keepdims=True)
        probabilities = np.exp(logits)
        probabilities /= probabilities.sum(axis=-1, keepdims=True)
        values = (hidden @ params["wv"] + params["bv"]).squeeze(-1)
        return hidden, probabilities, values

    def act(self, observation, deterministic=False, rng=None):
        _, probabilities, value = self.forward(observation)
        if deterministic:
            action = int(np.argmax(probabilities))
        else:
            generator = rng or np.random.default_rng()
            action = int(generator.choice(3, p=probabilities))
        return action, float(np.log(probabilities[action] + 1e-8)), float(value)

    def update(self, observations, actions, old_log_probs, returns, advantages,
               epochs=4, clip_ratio=0.2, learning_rate=0.0005):
        """Perform clipped on-policy PPO updates over one trajectory batch."""
        observations = np.asarray(observations, dtype=float)
        actions = np.asarray(actions, dtype=int)
        old_log_probs = np.asarray(old_log_probs, dtype=float)
        returns = np.asarray(returns, dtype=float)
        advantages = np.asarray(advantages, dtype=float)
        sizes = {len(observations), len(actions), len(old_log_probs),
                 len(returns), len(advantages)}
        if len(sizes) != 1 or not observations.size:
            raise ValueError("PPO batches must be non-empty and equally sized")
        if epochs < 1 or learning_rate <= 0 or not 0 < clip_ratio < 1:
            raise ValueError("Invalid PPO optimization settings")

        advantages = (advantages - advantages.mean()) / (advantages.std() + 1e-8)
        policy_loss = value_loss = 0.0
        for _ in range(epochs):
            hidden, probabilities, values = self.forward(observations)
            chosen = probabilities[np.arange(len(actions)), actions]
            log_probs = np.log(chosen + 1e-8)
            ratios = np.exp(log_probs - old_log_probs)
            clipped_ratios = np.clip(ratios, 1 - clip_ratio, 1 + clip_ratio)
            objective = np.minimum(ratios * advantages, clipped_ratios * advantages)
            active = ~(((advantages > 0) & (ratios > 1 + clip_ratio))
                       | ((advantages < 0) & (ratios < 1 - clip_ratio)))
            policy_loss = float(-objective.mean())
            value_error = values - returns
            value_loss = float(np.mean(value_error ** 2))

            one_hot = np.zeros_like(probabilities)
            one_hot[np.arange(len(actions)), actions] = 1.0
            dlogits = (-(active * ratios * advantages / len(actions))[:, None]
                       * (one_hot - probabilities))
            dvalues = (2 * value_error / len(actions))[:, None]
            grad_hidden = dlogits @ self.params["wa"].T + dvalues @ self.params["wv"].T
            grad_hidden *= 1 - hidden ** 2

            self.params["w1"] -= learning_rate * (observations.T @ grad_hidden)
            self.params["b1"] -= learning_rate * grad_hidden.sum(axis=0)
            self.params["wa"] -= learning_rate * (hidden.T @ dlogits)
            self.params["ba"] -= learning_rate * dlogits.sum(axis=0)
            self.params["wv"] -= learning_rate * (hidden.T @ dvalues)
            self.params["bv"] -= learning_rate * dvalues.sum(axis=0)
        return {"policy_loss": policy_loss, "value_loss": value_loss}

    def save(self, path):
        from pathlib import Path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        np.savez(path, **self.params)

    @classmethod
    def load(cls, path):
        with np.load(path) as data:
            required = {"w1", "b1", "wa", "ba", "wv", "bv"}
            if set(data.files) != required:
                raise ValueError(f"PPO model must contain exactly {sorted(required)}")
            weights = {key: data[key].copy() for key in required}
        if weights["w1"].ndim != 2 or weights["wa"].ndim != 2:
            raise ValueError("PPO model weight matrices have invalid dimensions")
        agent = cls(obs_size=weights["w1"].shape[0], hidden=weights["w1"].shape[1])
        for key in agent.params:
            if agent.params[key].shape != weights[key].shape:
                raise ValueError(f"PPO model parameter {key} has an invalid shape")
            agent.params[key] = weights[key]
        return agent
