import unittest
import numpy as np

from autoscaler.kubernetes_env import KubernetesScalingEnv


class KubernetesEnvTests(unittest.TestCase):
    def test_env_observation_and_reset(self):
        env = KubernetesScalingEnv(episode_length=50)
        obs, info = env.reset(seed=42)
        self.assertEqual(obs.shape, (7,))
        self.assertTrue(np.isfinite(obs).all())
        self.assertIn("scenario", info)

    def test_env_step_and_startup_delay(self):
        env = KubernetesScalingEnv(episode_length=20, startup_delay_steps=2)
        env.reset(seed=42)
        # Action 2 = scale up (+1)
        obs, reward, terminated, _, info = env.step(2)
        self.assertEqual(info["provisioned_replicas"], 2)
        # Because of startup delay of 2, active replicas at step 1 is still 1
        self.assertEqual(info["active_replicas"], 1)
        self.assertTrue(np.isfinite(reward))
        self.assertFalse(terminated)

    def test_env_scale_down(self):
        env = KubernetesScalingEnv(episode_length=20, startup_delay_steps=0)
        env.reset(seed=42)
        env.step(2)  # scale up to 2
        obs, reward, _, _, info = env.step(0)  # scale down to 1
        self.assertEqual(info["provisioned_replicas"], 1)
        self.assertEqual(info["active_replicas"], 1)


if __name__ == "__main__":
    unittest.main()
