from secrets import token_urlsafe

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.mfa import AuthChallenge, MFAEnrollment
from app.models.user import User
from app.routers.auth import get_current_user
from app.schemas.behavior import BehavioralAssessment
from app.schemas.mfa import MFAStatus, OTPRequest, SetupRequest, SetupResponse, VerifyRequest
from app.schemas.user import LoginResponse, UserResponse
from app.security import create_access_token, verify_password
from app.services.auth_event_service import record_auth_event
from app.services.device_service import record_device
from app.services.mfa_service import (
    MAX_ATTEMPTS, check_otp, enrollment_state, locked_challenge, locked_enrollment,
    now_seconds, setup_secret,
)
from app.services.risk_engine import RiskAssessment

router = APIRouter()


def behavior_summary(context: dict) -> dict:
    # A challenge issued before the hybrid rollout can carry per-feature timing data.
    return {
        key: value for key, value in context["behavior"].items()
        if key in {"enrollment", "status", "score", "reason_code"}
    }


def audit_mfa(
    db: Session, user_id: int | None, phase: str, reason: str,
    *, success: bool = False, challenge: AuthChallenge | None = None,
    device_remembered: bool = False,
) -> None:
    context = dict(challenge.context) if challenge is not None and success else {}
    if "behavior" in context:
        context["behavior"] = behavior_summary(context)
    context.update(phase=phase, device_remembered=device_remembered)
    risk = RiskAssessment(challenge.risk_score, "medium", []) if challenge is not None else None
    record_auth_event(
        db, user_id=user_id, outcome="success" if success else "blocked",
        context=context, reason_codes=[reason], risk=risk,
    )


def reject_mfa(
    db: Session, user_id: int | None, phase: str, code: str, status_code: int,
    challenge: AuthChallenge | None = None,
) -> None:
    audit_mfa(db, user_id, phase, code, challenge=challenge)
    db.commit()
    raise HTTPException(status_code=status_code, detail={"code": code})


@router.get("/status", response_model=MFAStatus)
def mfa_status(
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> MFAStatus:
    return MFAStatus(status=enrollment_state(db.get(MFAEnrollment, user.id), now_seconds()))


@router.post("/enroll", response_model=SetupResponse)
def enroll(
    payload: SetupRequest, response: Response,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> SetupResponse:
    if not verify_password(payload.password, user.password_hash):
        reject_mfa(db, user.id, "mfa_enrollment", "mfa_credentials_invalid", 401)

    # Serialize first-time enrollment without blocking unrelated foreign-key checks.
    db.execute(select(User.id).where(User.id == user.id).with_for_update(key_share=True))
    enrollment = locked_enrollment(db, user.id)
    if enrollment is not None and enrollment.confirmed_at is not None:
        reject_mfa(db, user.id, "mfa_enrollment", "mfa_already_confirmed", 409)
    if enrollment is None:
        enrollment = MFAEnrollment(user_id=user.id, expires_at=0)
        db.add(enrollment)

    try:
        result = setup_secret(enrollment, user.email, now_seconds())
    except InvalidToken:
        reject_mfa(db, user.id, "mfa_enrollment", "mfa_unavailable", 503)
    audit_mfa(db, user.id, "mfa_enrollment", "mfa_setup_started", success=True)
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return result


@router.post("/confirm", response_model=MFAStatus)
def confirm(
    payload: OTPRequest,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> MFAStatus:
    enrollment = locked_enrollment(db, user.id)
    now = now_seconds()
    if enrollment_state(enrollment, now) != "pending":
        reject_mfa(db, user.id, "mfa_confirmation", "mfa_setup_not_pending", 409)

    try:
        reason = check_otp(enrollment, payload.otp, now)
    except InvalidToken:
        reject_mfa(db, user.id, "mfa_confirmation", "mfa_unavailable", 503)
    if reason != "mfa_verified":
        code = 429 if reason == "mfa_rate_limited" else 401
        reject_mfa(db, user.id, "mfa_confirmation", reason, code)

    enrollment.confirmed_at = now
    audit_mfa(db, user.id, "mfa_confirmation", "mfa_enrollment_confirmed", success=True)
    db.commit()
    return MFAStatus(status="confirmed")


@router.post("/verify", response_model=LoginResponse)
def verify(payload: VerifyRequest, response: Response, db: Session = Depends(get_db)) -> LoginResponse:
    phase = "mfa_verification"
    challenge = locked_challenge(db, payload.challenge_token)
    if challenge is None:
        reject_mfa(db, None, phase, "mfa_challenge_invalid", 401)
    user_id = challenge.user_id
    if challenge.consumed_at is not None:
        reject_mfa(db, user_id, phase, "mfa_challenge_used", 409, challenge)
    if challenge.expires_at <= now_seconds():
        reject_mfa(db, user_id, phase, "mfa_challenge_expired", 410, challenge)
    if challenge.attempts >= MAX_ATTEMPTS:
        reject_mfa(db, user_id, phase, "mfa_challenge_attempts_exhausted", 429, challenge)

    enrollment = locked_enrollment(db, user_id)
    now = now_seconds()
    if challenge.expires_at <= now:
        reject_mfa(db, user_id, phase, "mfa_challenge_expired", 410, challenge)
    if enrollment_state(enrollment, now) != "confirmed":
        reject_mfa(db, user_id, phase, "mfa_enrollment_required", 403, challenge)

    try:
        reason = check_otp(enrollment, payload.otp, now)
    except InvalidToken:
        reject_mfa(db, user_id, phase, "mfa_unavailable", 503, challenge)
    if reason == "mfa_rate_limited":
        reject_mfa(db, user_id, phase, reason, 429, challenge)
    if reason != "mfa_verified":
        challenge.attempts += 1
        status_code = 429 if challenge.attempts >= MAX_ATTEMPTS else 401
        reject_mfa(db, user_id, phase, reason, status_code, challenge)

    challenge.consumed_at = now
    user = db.get(User, user_id)
    remember_token = None
    if challenge.device_id:
        if payload.remember_device:
            remember_token = token_urlsafe(32)
        record_device(
            db, user_id, challenge.device_id, challenge.user_agent,
            challenge.ip_address, trust_token=remember_token,
        )
    audit_mfa(
        db, user_id, phase, "mfa_verified", success=True, challenge=challenge,
        device_remembered=bool(remember_token),
    )
    result = LoginResponse(
        access_token=create_access_token(user_id, user.email, challenge.risk_score, "medium"),
        risk_score=challenge.risk_score, risk_level="medium", requires_mfa=True,
        user=UserResponse.model_validate(user),
        behavior=BehavioralAssessment.model_validate(behavior_summary(challenge.context)),
        mfa_verified=True, remember_device_token=remember_token,
    )
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return result
