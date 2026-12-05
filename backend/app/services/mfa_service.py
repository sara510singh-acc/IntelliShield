from base64 import b64encode
from io import BytesIO
from secrets import compare_digest, token_urlsafe
from time import time

import pyotp
import qrcode
from cryptography.fernet import Fernet
from qrcode.image.svg import SvgPathImage
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models.mfa import AuthChallenge, MFAEnrollment
from app.schemas.mfa import ChallengeResponse, SetupResponse
from app.security import token_digest

CHALLENGE_SECONDS = 300
SETUP_SECONDS = 600
MAX_ATTEMPTS = 5
OTP_FAILURE_WINDOW_SECONDS = 300


def now_seconds() -> int:
    return int(time())


def locked_enrollment(db: Session, user_id: int) -> MFAEnrollment | None:
    return db.scalar(
        select(MFAEnrollment).where(MFAEnrollment.user_id == user_id).with_for_update()
    )


def enrollment_state(enrollment: MFAEnrollment | None, now: int) -> str:
    if enrollment is None:
        return "not_enrolled"
    if enrollment.confirmed_at is not None:
        return "confirmed"
    return "pending" if enrollment.expires_at > now else "not_enrolled"


def _cipher() -> Fernet:
    return Fernet(settings.mfa_encryption_key.get_secret_value())


def setup_secret(enrollment: MFAEnrollment, email: str, now: int) -> SetupResponse:
    if enrollment.expires_at <= now:
        secret = pyotp.random_base32()
        enrollment.secret_ciphertext = _cipher().encrypt(secret.encode("ascii")).decode("ascii")
        enrollment.expires_at = now + SETUP_SECONDS
    else:
        secret = _cipher().decrypt(enrollment.secret_ciphertext).decode("ascii")

    uri = pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name="IntelliShield")
    qr = qrcode.make(uri, image_factory=SvgPathImage)
    image = BytesIO()
    qr.save(image)
    return SetupResponse(
        setup_key=secret,
        qr_code="data:image/svg+xml;base64," + b64encode(image.getvalue()).decode("ascii"),
        expires_at=enrollment.expires_at,
    )


def check_otp(enrollment: MFAEnrollment, otp: str, now: int) -> str:
    """Check and consume a TOTP step while the enrollment row is locked."""
    if enrollment.failures_until <= now:
        enrollment.failed_attempts = 0
        enrollment.failures_until = 0
    if enrollment.failed_attempts >= MAX_ATTEMPTS:
        return "mfa_rate_limited"

    secret = _cipher().decrypt(enrollment.secret_ciphertext).decode("ascii")
    totp = pyotp.TOTP(secret)
    current = now // totp.interval
    for step in (current, current - 1, current + 1):
        if compare_digest(totp.generate_otp(step), otp):
            if enrollment.last_used_step is None or step > enrollment.last_used_step:
                enrollment.last_used_step = step
                enrollment.failed_attempts = 0
                enrollment.failures_until = 0
                return "mfa_verified"
            failure = "mfa_otp_replayed"
            break
    else:
        failure = "mfa_otp_invalid"

    if not enrollment.failed_attempts:
        enrollment.failures_until = now + OTP_FAILURE_WINDOW_SECONDS
    enrollment.failed_attempts += 1
    return failure


def create_challenge(
    db: Session,
    *,
    user_id: int,
    device_id: str | None,
    user_agent: str | None,
    ip_address: str | None,
    risk_score: int,
    context: dict,
) -> ChallengeResponse:
    token = token_urlsafe(32)
    expires_at = now_seconds() + CHALLENGE_SECONDS
    db.add(AuthChallenge(
        token_digest=token_digest(token), user_id=user_id, expires_at=expires_at,
        device_id=device_id, user_agent=user_agent, ip_address=ip_address,
        risk_score=risk_score, context=context,
    ))
    return ChallengeResponse(
        challenge_token=token, expires_at=expires_at, can_remember_device=bool(device_id),
    )


def locked_challenge(db: Session, token: str) -> AuthChallenge | None:
    return db.scalar(
        select(AuthChallenge)
        .where(AuthChallenge.token_digest == token_digest(token))
        .with_for_update()
    )
