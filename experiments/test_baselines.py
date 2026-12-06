"""Check the offline scorers against the existing backend services."""

from itertools import product
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from baselines import contextual_score, statistical_score
from prepare_datasets import FLOORS


class BaselineParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        backend = Path(__file__).resolve().parents[1] / "backend"
        with patch.object(sys, "path", [str(backend), *sys.path]), patch.dict(os.environ, {
            "DATABASE_URL": "sqlite:///:memory:",
            "SECRET_KEY": "offline-test-value".ljust(32, "-"),
            "MFA_ENCRYPTION_KEY": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
        }):
            from app.models.behavior import BehavioralProfile
            from app.schemas.behavior import KeystrokeFeatures
            from app.services.behavior_service import STD_FLOORS, assess_behavior
            from app.services.risk_engine import LoginContext, calculate_login_risk

        cls.profile_type = BehavioralProfile
        cls.feature_type = KeystrokeFeatures
        cls.app_floors = STD_FLOORS
        cls.assess_behavior = staticmethod(assess_behavior)
        cls.context_type = LoginContext
        cls.assess_context = staticmethod(calculate_login_risk)

    def test_statistical_baseline(self):
        self.assertEqual(self.app_floors, FLOORS)
        values = dict(zip(FLOORS, (110.0, 25.0, -15.0, 50.0, 1200.0, 10)))
        sample = self.feature_type(**values)
        for difference, scale in product((0, 0.153, 1.75, 5), (0.5, 2)):
            with self.subTest(difference=difference, scale=scale):
                deviations = [difference * (index + 1) / 3 for index in range(len(FLOORS))]
                stds = {name: floor * scale for name, floor in FLOORS.items()}
                centers = {
                    name: values[name] + deviation * max(stds[name], FLOORS[name])
                    for name, deviation in zip(FLOORS, deviations)
                }
                profile = self.profile_type(sample_count=5, feature_means=centers, feature_stds=stds)
                self.assertEqual(self.assess_behavior(sample, profile).score, statistical_score(deviations))

    def test_contextual_baseline_and_fixed_operating_points(self):
        statuses = ("missing", "unchecked", "new", "recognized_untrusted", "trusted")
        for row in product(statuses, (False, True), (False, True), (False, True),
                           (False, True), (None, 0, 1, 2, 3, 4, 5)):
            with self.subTest(row=row):
                actual = self.assess_context(self.context_type(*row))
                score = contextual_score(*row)
                self.assertEqual(actual.score, score)
                self.assertEqual(actual.level == "high", score >= 75)
                self.assertEqual(actual.level in {"medium", "high"}, score >= 50)


if __name__ == "__main__":
    unittest.main()
