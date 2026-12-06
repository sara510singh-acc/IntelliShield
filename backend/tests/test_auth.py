import json
import os
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import jwt
import numpy as np
import pyotp
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool


TEST_KEY = "isolated-tests-only-signing-key-0000"
TEST_MFA_KEY = Fernet.generate_key().decode("ascii")
DATABASE_URL = "sqlite+pysqlite://"
with patch.dict(os.environ, {
    "DATABASE_URL": DATABASE_URL, "SECRET_KEY": TEST_KEY, "MFA_ENCRYPTION_KEY": TEST_MFA_KEY,
    "RISK_STATISTICAL_MAX_POINTS": "25", "RISK_BEHAVIORAL_ML_POINTS": "15", "RISK_CONTEXTUAL_ML_POINTS": "10",
}):
    from app.config import Settings, settings
    from app.database import Base, get_db
    from app.main import app
    from app.models.auth_event import AuthEvent
    from app.models.behavior import BehavioralProfile, BehavioralSample
    from app.models.device import UserDevice
    from app.models.mfa import AuthChallenge, MFAEnrollment
    from app.schemas.behavior import KeystrokeFeatures
    from app.security import create_access_token, token_digest, verify_access_token
    from app.services.auth_event_service import count_recent_failed_attempts
    from app.services.hybrid_risk import assess_hybrid_risk
    from app.services.ml_risk import (
        ARTIFACT_ROOT, BEHAVIORAL, CONTEXTUAL, RiskModels, contextual_inputs, evaluate_model,
    )
    from app.services.risk_engine import LoginContext, build_login_context, calculate_login_risk, risk_level


ACCOUNT = {
    "full_name": "Test User",
    "email": "member@example.com",
    "password": "test-password",
}
ENROLLMENT_URL = "/auth/behavior/enrollment"
MFA_URL = "/auth/mfa"
OTP_TIME = 1_800_000_000
TIMING = {
    "dwell_mean_ms": 80, "dwell_std_ms": 15, "flight_mean_ms": 40,
    "flight_std_ms": 20, "duration_ms": 1000, "keystroke_count": 12,
}


class AuthenticationTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            DATABASE_URL, poolclass=StaticPool, connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(self.engine)

        def override_db():
            with Session(self.engine) as db:
                yield db

        app.dependency_overrides[get_db] = override_db
        self.addCleanup(app.dependency_overrides.clear)
        self.addCleanup(self.engine.dispose)
        self.client = self.enterContext(TestClient(app, client=("192.0.2.1", 50000)))

    def register(self):
        response = self.client.post("/auth/register", json=ACCOUNT)
        self.assertEqual(response.status_code, 201)
        return response.json()["id"]

    def login(self, **overrides):
        credentials = {"email": ACCOUNT["email"], "password": ACCOUNT["password"]}
        return self.client.post("/auth/login", json=credentials | overrides)

    def events(self):
        with Session(self.engine) as db:
            return db.scalars(select(AuthEvent).order_by(AuthEvent.id)).all()

    def start_totp_setup(self):
        self.clock = self.enterContext(patch("app.routers.mfa.now_seconds", return_value=OTP_TIME))
        self.enterContext(patch("app.services.mfa_service.now_seconds", return_value=OTP_TIME))
        user_id = self.register()
        token = self.login().json()["access_token"]
        self.headers = {"Authorization": f"Bearer {token}"}
        self.assertEqual(self.client.get(f"{MFA_URL}/status").status_code, 401)
        self.assertEqual(
            self.client.get(f"{MFA_URL}/status", headers=self.headers).json(),
            {"status": "not_enrolled"},
        )
        request = {"password": ACCOUNT["password"]}
        self.assertEqual(self.client.post(f"{MFA_URL}/enroll", json=request).status_code, 401)
        bad = self.client.post(f"{MFA_URL}/enroll", json={"password": "incorrect"}, headers=self.headers)
        self.assertEqual(bad.status_code, 401)
        response = self.client.post(f"{MFA_URL}/enroll", json=request, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        setup = response.json()
        self.assertTrue(setup["qr_code"].startswith("data:image/svg+xml;base64,"))
        with Session(self.engine) as db:
            stored = db.get(MFAEnrollment, user_id)
            self.assertNotEqual(stored.secret_ciphertext, setup["setup_key"])
            decrypted = Fernet(TEST_MFA_KEY).decrypt(stored.secret_ciphertext).decode("ascii")
            self.assertTrue(decrypted == setup["setup_key"])
        self.totp = pyotp.TOTP(setup["setup_key"])
        return user_id

    def confirm_totp(self, credential_failures=2):
        self.assertEqual(self.client.get(f"{MFA_URL}/status", headers=self.headers).json()["status"], "pending")
        wrong = self.client.post(f"{MFA_URL}/confirm", json={"otp": self.invalid_otp()}, headers=self.headers)
        self.assertEqual(wrong.status_code, 401)
        result = self.client.post(
            f"{MFA_URL}/confirm", json={"otp": self.totp.at(OTP_TIME)}, headers=self.headers,
        )
        self.assertEqual(result.json(), {"status": "confirmed"})
        self.assertEqual(self.client.get(f"{MFA_URL}/status", headers=self.headers).json(), result.json())
        response = self.client.post(
            f"{MFA_URL}/enroll", json={"password": ACCOUNT["password"]}, headers=self.headers,
        )
        self.assertEqual(response.status_code, 409)
        self.assertNotIn("setup_key", response.json())
        for _ in range(credential_failures):
            self.assertEqual(self.login(password="incorrect").status_code, 401)

    def invalid_otp(self):
        used = {self.totp.at(self.clock.return_value + offset) for offset in (-30, 0, 30)}
        return next(f"{value:06d}" for value in range(4) if f"{value:06d}" not in used)

    def challenge(self, device_id="new"):
        response = self.login(device_id=device_id, keystroke_features=TIMING)
        self.assertEqual(response.status_code, 202)
        info = response.json()
        self.assertNotIn("access_token", info)
        self.assertEqual(self.events()[-1].outcome, "mfa_required")
        return info["challenge_token"]

    def verify(self, token, otp, **options):
        return self.client.post(
            f"{MFA_URL}/verify", json={"challenge_token": token, "otp": otp, **options},
        )

    def test_totp_setup_challenge_token_and_trusted_device(self):
        user_id = self.start_totp_setup()
        self.confirm_totp()
        token = self.challenge()
        reused_confirmation = self.verify(token, self.totp.at(OTP_TIME))
        self.assertEqual(reused_confirmation.json()["detail"]["code"], "mfa_otp_replayed")
        self.clock.return_value = OTP_TIME + 30
        otp = self.totp.at(self.clock.return_value)
        verified = self.verify(token, otp, remember_device=True)
        self.assertEqual(verified.status_code, 200)
        data = verified.json()
        self.assertTrue(data["mfa_verified"])
        self.assertEqual(data["behavior"]["reason_code"], "profile_unavailable")
        self.assertEqual(verify_access_token(data["access_token"])["sub"], str(user_id))
        remembered = data["remember_device_token"]
        with Session(self.engine) as db:
            self.assertIsNotNone(db.get(AuthChallenge, token_digest(token)).consumed_at)
            device = db.scalar(select(UserDevice).where(UserDevice.device_id == "new"))
            self.assertTrue(device.is_trusted)
            self.assertEqual(device.trust_token_digest, token_digest(remembered))
        self.assertEqual(self.events()[-1].reason_codes, ["mfa_verified"])
        self.assertEqual(self.verify(token, otp).json()["detail"]["code"], "mfa_challenge_used")
        second = self.challenge("other")
        self.assertEqual(self.verify(second, otp).json()["detail"]["code"], "mfa_otp_replayed")
        unremembered = self.login(device_id="new")
        self.assertEqual(unremembered.status_code, 202)
        self.assertNotIn("access_token", unremembered.json())
        self.assertEqual(self.events()[-1].risk_score, 55)
        self.assertEqual(self.events()[-1].context["hybrid_risk"]["contextual_rules"]["score"], 45)
        self.assertEqual(self.login(device_id="new", remember_device_token=remembered).json()["risk_score"], 30)

    def test_totp_attempt_limits_across_challenges_and_expiry(self):
        self.start_totp_setup()
        self.confirm_totp()
        first = self.challenge()
        second = self.challenge()
        for index in range(5):
            response = self.verify(first, self.invalid_otp())
            self.assertEqual(response.status_code, 429 if index == 4 else 401)
            self.assertNotIn("access_token", response.json())
        exhausted = self.verify(first, self.totp.at(OTP_TIME + 30))
        self.assertEqual(exhausted.json()["detail"]["code"], "mfa_challenge_attempts_exhausted")
        limited = self.verify(second, self.totp.at(OTP_TIME + 30))
        self.assertEqual(limited.json()["detail"]["code"], "mfa_rate_limited")
        self.clock.return_value = OTP_TIME + 301
        expired = self.verify(second, self.totp.at(self.clock.return_value))
        self.assertEqual(expired.status_code, 410)
        self.assertEqual(expired.json()["detail"]["code"], "mfa_challenge_expired")
        self.assertEqual(self.events()[-1].reason_codes, ["mfa_challenge_expired"])

    def test_audit_rejects_unknown_risk_level(self):
        with Session(self.engine) as db:
            db.add(AuthEvent(outcome="success", context={}, reason_codes=[], risk_level="unknown"))
            with self.assertRaises(IntegrityError):
                db.commit()

    def test_behavioral_enrollment_is_validated_and_account_scoped(self):
        self.register()
        self.assertEqual(self.client.get(ENROLLMENT_URL).status_code, 401)
        self.assertEqual(self.client.post(ENROLLMENT_URL, json={"samples": [TIMING] * 5}).status_code, 401)
        credentials = self.login().json()
        headers = {"Authorization": f"Bearer {credentials['access_token']}"}
        self.assertEqual(self.client.get(ENROLLMENT_URL, headers=headers).json()["status"], "not_enrolled")
        for samples in ([TIMING] * 4, [TIMING] * 11, [TIMING | {"raw_key": "Secret"}] * 5,
                        [TIMING | {"duration_ms": -1}] * 5,
                        [TIMING | {"keystroke_count": "12"}] * 5):
            response = self.client.post(ENROLLMENT_URL, json={"samples": samples}, headers=headers)
            self.assertEqual(response.status_code, 422)
            self.assertNotIn("Secret", response.text)
        unprofiled = self.login(keystroke_features=TIMING).json()["behavior"]
        self.assertEqual(unprofiled["reason_code"], "profile_unavailable")
        self.assertIsNone(unprofiled["score"])

    def test_behavioral_profile_scoring_and_enrollment_is_immutable(self):
        user_id = self.register()
        credentials = self.login().json()
        headers = {"Authorization": f"Bearer {credentials['access_token']}"}
        enrollment = [TIMING | {"dwell_mean_ms": 80 + offset} for offset in (-2, -1, 0, 1, 2)]
        result = self.client.post(ENROLLMENT_URL, json={"samples": enrollment}, headers=headers)
        self.assertEqual(result.status_code, 201)
        self.assertEqual(result.json(), {"status": "provisional", "sample_count": 5})
        self.assertEqual(self.client.get(ENROLLMENT_URL, headers=headers).json(), result.json())
        duplicate = self.client.post(ENROLLMENT_URL, json={"samples": enrollment}, headers=headers)
        self.assertEqual(duplicate.status_code, 409)

        normal = self.login(keystroke_features=TIMING).json()
        self.assertEqual(normal["behavior"]["score"], 0)
        self.assertEqual(normal["behavior"]["feature_deviations"], {})
        anomalous = TIMING | {"dwell_mean_ms": 600, "duration_ms": 9000}
        response = self.login(keystroke_features=anomalous)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["detail"]["code"], "mfa_enrollment_required")
        self.assertNotIn("access_token", response.json())
        audit = self.events()[-1]
        self.assertEqual(audit.risk_score, 55)
        self.assertEqual(audit.context["hybrid_risk"]["contextual_rules"]["score"], normal["risk_score"])
        self.assertEqual(audit.context["behavior"]["score"], 100)
        self.assertNotIn("features", audit.context["behavior"])
        self.assertNotIn("feature_deviations", audit.context["behavior"])
        self.assertNotIn("dwell_mean_ms", str(audit.context))
        missing = self.login().json()["behavior"]
        self.assertIsNone(missing["score"])
        self.assertEqual(missing["reason_code"], "sample_missing")
        self.assertEqual(self.events()[-1].context["hybrid_risk"]["behavioral_ml"]["status"],
                         "inputs_unavailable")

        self.assertEqual(self.login(password="wrong", keystroke_features=TIMING).status_code, 401)
        self.assertNotIn("behavior", self.events()[-1].context)
        with Session(self.engine) as db:
            profile = db.get(BehavioralProfile, user_id)
            self.assertEqual(profile.feature_means["dwell_mean_ms"], 80)
            self.assertAlmostEqual(profile.feature_stds["dwell_mean_ms"], 1.58113883)
            self.assertEqual(len(db.scalars(select(BehavioralSample)).all()), 5)

    def test_registration_login_and_protected_profile(self):
        user_id = self.register()
        duplicate = self.client.post("/auth/register", json=ACCOUNT)
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(self.client.get("/auth/me").status_code, 401)

        response = self.login()
        self.assertEqual(response.status_code, 200)
        token = response.json()["access_token"]
        profile = self.client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(profile.status_code, 200)
        self.assertEqual(profile.json()["id"], user_id)
        self.assertNotIn("password_hash", profile.json())
        event, = self.events()
        self.assertEqual((event.user_id, event.outcome, event.risk_level), (user_id, "success", "low"))
        self.assertEqual(event.reason_codes, ["device_missing", "risk_decision_allow"])
        self.assertEqual(event.context["recent_failed_attempts"], 0)
        self.assertIsNotNone(event.created_at)
        self.assertNotIn(ACCOUNT["password"], str(event.context))
        self.assertNotIn(token, str(event.context))

    def test_analytics_requires_authentication_and_only_returns_owned_safe_data(self):
        user_id = self.register()
        token = create_access_token(user_id, ACCOUNT["email"], 0, "low")
        url = "/auth/analytics"
        headers = {"Authorization": f"Bearer {token}"}
        self.assertEqual(self.client.get(url).status_code, 401)
        self.assertEqual(self.client.get(url, headers={"Authorization": "Bearer invalid"}).status_code, 401)
        self.assertEqual(self.client.get(url, headers=headers).json()["recent"], [])
        other = self.client.post("/auth/register", json=ACCOUNT | {"email": "other@example.com"}).json()["id"]
        with Session(self.engine) as db:
            db.add_all([
                AuthEvent(user_id=user_id, outcome="failed", context={}, reason_codes=["invalid_credentials"])
                for _ in range(20)
            ])
            db.add_all([
                AuthEvent(user_id=other, outcome="blocked", context={}, reason_codes=[]),
                AuthEvent(outcome="failed", context={}, reason_codes=[]),
                AuthEvent(user_id=user_id, outcome="success", context={"behavior": {"score": 12, "features": TIMING}},
                          reason_codes=[], risk_score=15, risk_level="low"),
                AuthEvent(user_id=user_id, outcome="mfa_required", risk_score=60, risk_level="medium",
                          reason_codes=["risk_decision_mfa", "private-value"],
                          context={"private": "private-value", "hybrid_risk": {
                              "contextual_rules": {"score": 50}, "contextual_ml": {"classifier_score": 0.6, "points": 10},
                          }}),
            ])
            db.commit()

        response = self.client.get(f"{url}?user_id={other}", headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        data = response.json()
        self.assertEqual(data["counts"], {"total": 22, "success": 1, "failed": 20, "blocked": 0, "mfa_required": 1})
        self.assertEqual(data["risk_distribution"], {"low": 1, "medium": 1, "high": 0, "unscored": 20})
        self.assertEqual(len(data["recent"]), 20)
        latest, legacy, failed = data["recent"][:3]
        self.assertEqual(latest["explanations"], ["The risk score required an authenticator check."])
        self.assertEqual(latest["components"]["contextual_ml"], {"score": 0.6, "points": 10})
        self.assertEqual(legacy["components"]["statistical_behavior"], {"score": 12, "points": None})
        self.assertIsNone(failed["risk_score"])
        self.assertNotIn("private-value", response.text)
        self.assertNotIn("dwell_mean_ms", response.text)

    def test_registration_enforces_bcrypt_limit_and_redacts_invalid_input(self):
        for password in ("z8$Q", "é" * 37, "a" * 73):
            with self.subTest(password_length=len(password)):
                response = self.client.post("/auth/register", json=ACCOUNT | {"password": password})
                self.assertEqual(response.status_code, 422)
                self.assertNotIn(password, response.text)
                self.assertNotIn("input", response.json()["detail"][0])
        response = self.client.post("/auth/register", json=ACCOUNT | {"password": "é" * 36})
        self.assertEqual(response.status_code, 201)

    def test_known_and_unknown_failures_are_committed_with_generic_response(self):
        user_id = self.register()
        known = self.login(password="incorrect")
        unknown = self.login(email="unknown@example.com", password="incorrect")
        self.assertEqual(known.status_code, 401)
        self.assertEqual(unknown.status_code, 401)
        self.assertEqual(known.json(), unknown.json())
        events = self.events()
        self.assertEqual([event.user_id for event in events], [user_id, None])
        for event in events:
            self.assertEqual(event.outcome, "failed")
            self.assertEqual(event.reason_codes, ["invalid_credentials"])
            self.assertIsNone(event.risk_score)
            self.assertNotIn("unknown@example.com", str(event.context))
        with Session(self.engine) as db:
            self.assertEqual(count_recent_failed_attempts(db, user_id), 1)

    def test_new_device_is_allowed_then_history_makes_challenge_and_deny_reachable(self):
        user_id = self.register()
        with patch("app.routers.auth.record_device") as record_device:
            allowed = self.login(device_id="new")
            self.assertEqual(allowed.status_code, 200)
            record_device.assert_called_once()
        self.assertEqual(allowed.json()["risk_score"], 30)
        self.assertEqual(self.events()[-1].context["hybrid_risk"]["contextual_rules"]["score"], 20)

        for _ in range(2):
            self.assertEqual(self.login(password="incorrect").status_code, 401)
        challenge = self.login(device_id="new")
        self.assertEqual(challenge.status_code, 403)
        self.assertEqual(challenge.json()["detail"]["code"], "mfa_enrollment_required")
        self.assertEqual(self.events()[-1].outcome, "blocked")
        self.assertEqual(self.events()[-1].risk_score, 60)
        self.assertEqual(self.events()[-1].context["hybrid_risk"]["contextual_rules"]["score"], 50)

        self.assertEqual(self.login(password="incorrect").status_code, 401)
        with Session(self.engine) as db:
            db.add(UserDevice(
                id=1, user_id=user_id, device_id="existing", user_agent="prior-agent",
                last_ip_address="192.0.2.2",
            ))
            db.commit()
        denied = self.login(device_id="existing")
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.json(), {"detail": "High-risk login detected. Access denied."})
        event = self.events()[-1]
        self.assertEqual((event.outcome, event.risk_score), ("blocked", 100))
        self.assertEqual(event.context["hybrid_risk"]["contextual_rules"]["score"], 90)
        self.assertEqual(event.context["recent_failed_attempts"], 3)
        self.assertTrue(event.context["ip_changed"])
        self.assertTrue(event.context["user_agent_changed"])

    def test_invalid_device_is_audited_without_raw_identifier(self):
        self.register()
        response = self.login(device_id="a" * 256)
        self.assertEqual(response.status_code, 422)
        event, = self.events()
        self.assertEqual(event.outcome, "blocked")
        self.assertEqual(event.reason_codes, ["device_identifier_invalid"])
        self.assertEqual(event.context["device_status"], "invalid")
        self.assertIsNone(event.risk_score)

    def test_hybrid_models_escalate_and_mfa_preserves_the_audited_decision(self):
        self.start_totp_setup()
        self.confirm_totp(credential_failures=0)
        response = self.client.post(ENROLLMENT_URL, headers=self.headers, json={"samples": [TIMING] * 5})
        self.assertEqual(response.status_code, 201)
        models = app.state.risk_models
        self.assertIsNotNone(models.behavioral)
        self.assertIsNotNone(models.contextual)
        sample = TIMING | {"dwell_mean_ms": 600, "duration_ms": 9000}
        with (
            patch.object(models.behavioral, "predict_proba", wraps=models.behavioral.predict_proba) as behavior,
            patch.object(models.contextual, "predict_proba", wraps=models.contextual.predict_proba) as context,
        ):
            response = self.login(device_id="hybrid-new", keystroke_features=sample)
        self.assertEqual(response.status_code, 202)
        self.assertNotIn("access_token", response.json())
        behavior_frame = behavior.call_args.args[0]
        self.assertEqual(tuple(behavior_frame.columns), BEHAVIORAL.features)
        self.assertEqual(behavior_frame.iloc[0].tolist(), [520 / 15, 0, 0, 0, 8000 / 150])
        context_frame = context.call_args.args[0]
        self.assertEqual(tuple(context_frame.columns), CONTEXTUAL.features)
        self.assertEqual(context_frame.iloc[0].tolist(), ["new", 1, 0, 1, 0, 0])

        event = self.events()[-1]
        audit = event.context["hybrid_risk"]
        self.assertEqual((event.outcome, event.risk_score, audit["action"]), ("mfa_required", 70, "mfa"))
        self.assertEqual(audit["contextual_rules"]["score"], 20)
        self.assertEqual((audit["statistical_behavior"]["score"], audit["statistical_behavior"]["points"]),
                         (100, 25))
        for spec, points in ((BEHAVIORAL, 15), (CONTEXTUAL, 10)):
            signal = audit[f"{spec.task}_ml"]
            self.assertTrue(signal["flagged"])
            self.assertEqual(signal["points"], points)
            self.assertEqual(signal["version"], f"sha256:{spec.digest}")
            self.assertEqual(signal["threshold"], spec.threshold)
        self.assertIn("context_ml_threshold_met", event.reason_codes)
        self.assertIn("behavior_ml_threshold_met", event.reason_codes)
        self.assertNotIn("dwell_mean_ms", str(event.context))
        token = response.json()["challenge_token"]
        self.assertNotIn(token, str(event.context))

        self.clock.return_value = OTP_TIME + 30
        confirmed = self.verify(token, self.totp.at(self.clock.return_value))
        self.assertEqual(confirmed.status_code, 200)
        self.assertEqual(verify_access_token(confirmed.json()["access_token"])["risk_score"], 70)
        self.assertEqual(self.events()[-1].context["hybrid_risk"], audit)
        self.assertNotIn("hybrid_risk", confirmed.json())

    def test_hybrid_fallbacks_keep_existing_challenge_and_deny(self):
        user_id = self.start_totp_setup()
        self.confirm_totp()
        models = app.state.risk_models
        with patch.object(app.state, "risk_models", RiskModels(None, None)):
            token = self.challenge()
        event = self.events()[-1]
        self.assertEqual(event.risk_score, 50)
        self.assertEqual(event.context["hybrid_risk"]["contextual_ml"]["status"], "artifact_unavailable")
        self.assertNotIn(token, str(event.context))

        self.assertEqual(self.login(password="incorrect").status_code, 401)
        with Session(self.engine) as db:
            db.add(UserDevice(user_id=user_id, device_id="old", user_agent="old-agent",
                              last_ip_address="192.0.2.2"))
            db.commit()
        with patch.object(models.contextual, "predict_proba", side_effect=RuntimeError("private input")):
            denied = self.login(device_id="old")
        self.assertEqual(denied.status_code, 403)
        self.assertNotIn("access_token", denied.json())
        event = self.events()[-1]
        self.assertEqual(event.risk_score, 90)
        self.assertEqual(event.context["hybrid_risk"]["contextual_ml"]["status"], "inference_failed")
        self.assertNotIn("private input", str(event.context))
        with patch.object(models.contextual, "predict_proba", return_value=np.array([[1.0, 0.0]])):
            denied = self.login(device_id="old")
        self.assertEqual(denied.status_code, 403)
        self.assertNotIn("access_token", denied.json())
        event = self.events()[-1]
        self.assertEqual(event.risk_score, 90)
        self.assertFalse(event.context["hybrid_risk"]["contextual_ml"]["flagged"])

    def test_mfa_challenge_created_before_rollout_keeps_score_and_redacts_features(self):
        self.start_totp_setup()
        self.confirm_totp()
        token = self.challenge()
        with Session(self.engine) as db:
            challenge = db.get(AuthChallenge, token_digest(token))
            challenge.risk_score = 50
            prior = dict(challenge.context)
            prior.pop("hybrid_risk")
            prior["behavior"] = prior["behavior"] | {
                "features": TIMING,
                "feature_deviations": {"dwell_mean_ms": 0},
            }
            challenge.context = prior
            db.commit()

        self.clock.return_value = OTP_TIME + 30
        verified = self.verify(token, self.totp.at(self.clock.return_value))
        self.assertEqual(verified.status_code, 200)
        self.assertEqual(verify_access_token(verified.json()["access_token"])["risk_score"], 50)
        self.assertEqual(verified.json()["behavior"]["feature_deviations"], {})
        self.assertNotIn("dwell_mean_ms", str(self.events()[-1].context))

    def test_disabled_components_preserve_baseline_and_bad_profile_falls_back(self):
        user_id = self.register()
        with Session(self.engine) as db:
            db.add(BehavioralProfile(user_id=user_id, sample_count=5, feature_means={}, feature_stds={}))
            db.commit()
        with patch.object(settings, "risk_contextual_ml_points", 0):
            response = self.login(device_id="new", keystroke_features=TIMING)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["risk_score"], 20)
        audit = self.events()[-1].context["hybrid_risk"]
        self.assertEqual(audit["statistical_behavior"]["reason_code"], "profile_unavailable")
        self.assertEqual(audit["behavioral_ml"]["status"], "inputs_unavailable")
        self.assertTrue(audit["contextual_ml"]["flagged"])
        self.assertEqual(audit["contextual_ml"]["points"], 0)

    def test_failure_count_excludes_old_events_and_other_outcomes(self):
        user_id = self.register()
        now = datetime.now(timezone.utc)
        with Session(self.engine) as db:
            for outcome, age, owner in (
                ("failed", 16, user_id), ("failed", 1, user_id),
                ("failed", 1, None), ("blocked", 1, user_id),
                ("mfa_required", 1, user_id), ("success", 1, user_id),
            ):
                db.add(AuthEvent(
                    user_id=owner, outcome=outcome, context={}, reason_codes=[],
                    created_at=now - timedelta(minutes=age),
                ))
            db.commit()
            self.assertEqual(count_recent_failed_attempts(db, user_id), 1)


class RiskAndTokenTests(unittest.TestCase):
    def test_each_weight_changes_only_its_contribution_on_the_same_input(self):
        models = RiskModels.load()
        context = LoginContext("new", True, False, True, False, 0)
        profile = BehavioralProfile(sample_count=5, feature_means=TIMING, feature_stds=dict.fromkeys(TIMING, 0))
        sample = KeystrokeFeatures(**(TIMING | {"dwell_mean_ms": 600, "duration_ms": 9000}))
        variants = (
            ({}, 70),
            ({"risk_statistical_max_points": 0}, 45),
            ({"risk_behavioral_ml_points": 0}, 55),
            ({"risk_contextual_ml_points": 0}, 60),
            ({"risk_statistical_max_points": 0, "risk_behavioral_ml_points": 0,
              "risk_contextual_ml_points": 0}, 20),
        )
        for overrides, expected in variants:
            with self.subTest(overrides=overrides):
                result = assess_hybrid_risk(context, sample, profile, models, settings.model_copy(update=overrides))
                self.assertEqual(result.risk.score, expected)
                self.assertEqual(result.audit["contextual_rules"]["score"], 20)

    def test_model_cutoffs_and_application_boundary_values(self):
        for spec in (BEHAVIORAL, CONTEXTUAL):
            model = Mock()
            for score, flagged in ((np.nextafter(spec.threshold, 0), False), (spec.threshold, True)):
                model.predict_proba.return_value = np.array([[1 - score, score]])
                self.assertEqual(evaluate_model(model, spec, dict.fromkeys(spec.features, 0)).flagged, flagged)
            model.predict_proba.return_value = np.array([[0, np.nan]])
            self.assertEqual(evaluate_model(model, spec, dict.fromkeys(spec.features, 0)).status,
                             "inference_failed")
        self.assertEqual([risk_level(x) for x in (0, 49, 50, 74, 75, 100)],
                         ["low", "low", "medium", "medium", "high", "high"])
        self.assertEqual(contextual_inputs(LoginContext("trusted", True, False, True, False, 100))
                         ["recent_failed_attempts"], 5)
        self.assertEqual(contextual_inputs(LoginContext("unchecked", True, False, True, False, None)), {})

    def test_startup_rejects_altered_model_and_schema_before_deserializing(self):
        with TemporaryDirectory() as directory:
            root = Path(directory) / "artifacts"
            copytree(ARTIFACT_ROOT, root)
            (root / "behavioral" / "model.joblib").write_bytes(b"untrusted")
            contextual_schema = root / "contextual" / "feature_schema.json"
            schema = json.loads(contextual_schema.read_text(encoding="utf-8"))
            schema["threshold"] = 0.5
            contextual_schema.write_text(json.dumps(schema), encoding="utf-8")
            with patch("app.services.ml_risk.joblib.load") as load, self.assertLogs(
                "app.services.ml_risk", level="WARNING",
            ) as messages:
                self.assertEqual(RiskModels.load(root), RiskModels(None, None))
            load.assert_not_called()
            self.assertEqual(len(messages.records), 2)

    def test_missing_context_and_bounded_history(self):
        missing = build_login_context(None, None, None, recent_failed_attempts=0)
        result = calculate_login_risk(missing)
        self.assertEqual((result.score, result.level), (35, "low"))
        self.assertEqual(
            result.reason_codes, ["device_missing", "ip_missing", "user_agent_missing"],
        )
        noisy = build_login_context(None, None, None, recent_failed_attempts=100)
        result = calculate_login_risk(noisy)
        self.assertEqual((result.score, result.level), (80, "high"))

    def test_jwt_signing_key_is_required_and_must_be_valid(self):
        with patch.dict(os.environ, {"DATABASE_URL": DATABASE_URL, "MFA_ENCRYPTION_KEY": TEST_MFA_KEY}, clear=True):
            with self.assertRaises(ValidationError):
                Settings(_env_file=None)
            for invalid_key in ("short", " " * 32):
                with patch.dict(os.environ, {"SECRET_KEY": invalid_key}):
                    with self.assertRaises(ValidationError):
                        Settings(_env_file=None)

    def test_mfa_encryption_key_is_required_and_validated(self):
        with patch.dict(os.environ, {"DATABASE_URL": DATABASE_URL, "SECRET_KEY": TEST_KEY}, clear=True):
            with self.assertRaises(ValidationError):
                Settings(_env_file=None)
            with patch.dict(os.environ, {"MFA_ENCRYPTION_KEY": "invalid"}):
                with self.assertRaises(ValidationError):
                    Settings(_env_file=None)

    def test_jwt_verification(self):
        token = create_access_token(1, ACCOUNT["email"], 20, "low")
        claims = verify_access_token(token)
        self.assertEqual(claims["sub"], "1")
        self.assertEqual(claims["exp"] - claims["iat"], 30 * 60)
        bad_token = jwt.encode({"sub": "1"}, "other-test-key".ljust(32, "-"), algorithm="HS256")
        with self.assertRaises(jwt.InvalidSignatureError):
            verify_access_token(bad_token)
        expired = jwt.encode({"sub": "1", "exp": 1}, TEST_KEY, algorithm="HS256")
        with self.assertRaises(jwt.ExpiredSignatureError):
            verify_access_token(expired)
