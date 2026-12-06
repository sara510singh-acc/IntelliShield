import unittest

import numpy as np
import pandas as pd

from train_models import choose_threshold, evaluate, inputs, pipeline


class TrainingTests(unittest.TestCase):
    def test_threshold_tie_prefers_fewer_false_accepts(self):
        labels = np.array([1, 0, 0, 1])
        scores = np.array([0.4, 0.3, 0.2, 0.1])
        self.assertEqual(choose_threshold(labels, scores), 0.1)

    def test_false_accept_and_reject_rates_follow_authentication_labels(self):
        labels = np.array([0, 0, 0, 0, 0, 1, 1])
        scores = np.array([0.1, 0.2, 0.3, 0.4, 0.7, 0.5, 0.4])
        metrics = evaluate(labels, scores, 0.5)
        self.assertEqual(metrics["confusion_matrix"], [[4, 1], [1, 1]])
        self.assertEqual(metrics["far"], 0.5)
        self.assertEqual(metrics["frr"], 0.2)

    def test_metadata_is_excluded_and_preprocessing_stays_train_fitted(self):
        frame = pd.DataFrame({"label": [0, 1], "split": ["train", "train"],
                              "probe_subject": ["a", "b"], "z_dwell_mean_ms": [1, 3]})
        features = ("z_dwell_mean_ms",)
        train_x, train_y = inputs(frame, features, contextual=False)
        model = pipeline("logistic_regression", {"C": 1}, features, contextual=False)
        model.fit(train_x, train_y)
        model.predict_proba(pd.DataFrame({"z_dwell_mean_ms": [500]}))
        scaler = model.named_steps["preprocess"].named_transformers_["numeric"]
        self.assertEqual(train_x.columns.tolist(), list(features))
        self.assertEqual(scaler.mean_.tolist(), [2])


if __name__ == "__main__":
    unittest.main()
