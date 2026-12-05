import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import jwt
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool


TEST_KEY = "isolated-tests-only-signing-key-0000"
DATABASE_URL = "sqlite+pysqlite://"
with patch.dict(os.environ, {"DATABASE_URL": DATABASE_URL, "SECRET_KEY": TEST_KEY}):
    from app.config import Settings
    from app.database import Base, get_db
    from app.main import app
    from app.models.auth_event import AuthEvent
    from app.models.behavior import BehavioralProfile, BehavioralSample
    from app.models.device import UserDevice
    from app.security import create_access_token, verify_access_token
    from app.services.auth_event_service import count_recent_failed_attempts
    from app.services.risk_engine import build_login_context, calculate_login_risk


ACCOUNT = {
    "full_name": "Test User",
    "email": "member@example.com",
    "password": "test-password",
}
ENROLLMENT_URL = "/auth/behavior/enrollment"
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
        anomalous = TIMING | {"dwell_mean_ms": 600, "duration_ms": 9000}
        response = self.login(keystroke_features=anomalous)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["risk_score"], normal["risk_score"])
        self.assertEqual(response.json()["behavior"]["score"], 100)
        self.assertEqual(response.json()["behavior"]["feature_deviations"]["dwell_mean_ms"], 34.67)
        audit = self.events()[-1]
        self.assertEqual(audit.risk_score, normal["risk_score"])
        self.assertEqual(audit.context["behavior"]["score"], 100)
        self.assertEqual(audit.context["behavior"]["features"], anomalous)
        missing = self.login().json()["behavior"]
        self.assertIsNone(missing["score"])
        self.assertEqual(missing["reason_code"], "sample_missing")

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
        self.assertEqual(event.reason_codes, ["device_missing"])
        self.assertEqual(event.context["recent_failed_attempts"], 0)
        self.assertIsNotNone(event.created_at)
        self.assertNotIn(ACCOUNT["password"], str(event.context))
        self.assertNotIn(token, str(event.context))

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
        self.assertEqual(allowed.json()["risk_score"], 20)

        for _ in range(2):
            self.assertEqual(self.login(password="incorrect").status_code, 401)
        challenge = self.login(device_id="new")
        self.assertEqual(challenge.status_code, 403)
        self.assertEqual(challenge.json(), {"detail": "Additional authentication required."})
        self.assertEqual(self.events()[-1].outcome, "mfa_required")
        self.assertEqual(self.events()[-1].risk_score, 50)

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
        self.assertEqual((event.outcome, event.risk_score), ("blocked", 90))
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
        with patch.dict(os.environ, {"DATABASE_URL": DATABASE_URL}, clear=True):
            with self.assertRaises(ValidationError):
                Settings(_env_file=None)
            for invalid_key in ("short", " " * 32):
                with patch.dict(os.environ, {"SECRET_KEY": invalid_key}):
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
