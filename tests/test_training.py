import unittest

import numpy as np

from autoscaler.train_models import load_data, train


class TrainingTests(unittest.TestCase):
    def test_real_dataset_has_chronological_rows(self):
        frame = load_data()
        self.assertGreater(len(frame), 20)
        self.assertTrue(frame.interval.is_monotonic_increasing)
        self.assertTrue(np.isfinite(frame.cpu_mean).all())

    def test_training_is_reproducible_and_evaluates_holdout(self):
        frame = load_data()
        _, first = train(frame, epochs=2, seed=11)
        _, second = train(frame, epochs=2, seed=11)
        self.assertEqual(first, second)
        self.assertGreater(first["train_points"], first["test_points"])
        self.assertGreater(first["test_points"], 0)
        self.assertTrue(np.isfinite(first["test_reward"]))


if __name__ == "__main__":
    unittest.main()
