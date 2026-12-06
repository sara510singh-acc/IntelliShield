from ipaddress import ip_address as parse_ip_address

import jwt

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
    Response,
    status,
)
from fastapi.security import (
    HTTPBearer,
    HTTPAuthorizationCredentials,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.behavior import BehavioralProfile
from app.models.mfa import MFAEnrollment
from app.models.user import User
from app.schemas.behavior import BehavioralEnrollment, EnrollmentStatus
from app.schemas.mfa import ChallengeResponse
from app.schemas.user import (
    LoginResponse,
    UserCreate,
    UserLogin,
    UserResponse,
)
from app.security import (
    create_access_token,
    hash_password,
    verify_password,
    verify_access_token,
)
from app.services.auth_event_service import (
    count_recent_failed_attempts,
    record_auth_event,
)
from app.services.behavior_service import create_profile, enrollment_status
from app.services.device_service import (
    get_user_device,
    has_device_trust,
    record_device,
)
from app.services.hybrid_risk import assess_hybrid_risk
from app.services.mfa_service import create_challenge
from app.services.risk_engine import build_login_context


router = APIRouter()

bearer_scheme = HTTPBearer(auto_error=False)


# ==========================================
# USER REGISTRATION
# ==========================================

@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_user(
    user: UserCreate,
    db: Session = Depends(get_db),
) -> User:

    existing_user = db.query(User).filter(
        User.email == user.email
    ).first()

    if existing_user is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email is already registered",
        )

    new_user = User(
        full_name=user.full_name,
        email=user.email,
        password_hash=hash_password(user.password),
    )

    db.add(new_user)

    try:
        db.commit()

    except IntegrityError:
        db.rollback()

        if db.query(User).filter(
            User.email == user.email
        ).first() is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email is already registered",
            )

        raise

    db.refresh(new_user)

    return new_user


# ==========================================
# RISK-ADAPTIVE USER LOGIN
# ==========================================

@router.post("/login", responses={202: {"model": ChallengeResponse}})
def login_user(
    user: UserLogin,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> LoginResponse | ChallengeResponse:

    device_id = (user.device_id or request.headers.get("x-device-id") or "").strip() or None
    user_agent = (request.headers.get("user-agent") or "").strip() or None
    try:
        ip_address = str(parse_ip_address(request.client.host)) if request.client else None
    except ValueError:
        ip_address = None

    stored_user = db.query(User).filter(User.email == user.email).first()
    if stored_user is None or not verify_password(user.password, stored_user.password_hash):
        record_auth_event(
            db,
            user_id=stored_user.id if stored_user else None,
            outcome="failed",
            context=build_login_context(device_id, user_agent, ip_address).snapshot(),
            reason_codes=["invalid_credentials"],
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    user_id = stored_user.id
    if device_id and (len(device_id) > 255 or not device_id.isprintable()):
        context = build_login_context(device_id, user_agent, ip_address).snapshot()
        context["device_status"] = "invalid"
        record_auth_event(
            db, user_id=user_id, outcome="blocked", context=context,
            reason_codes=["device_identifier_invalid"],
        )
        db.commit()
        raise HTTPException(status_code=422, detail="Invalid device identifier")

    existing_device = get_user_device(db, user_id, device_id) if device_id else None
    context = build_login_context(
        device_id, user_agent, ip_address, existing_device,
        count_recent_failed_attempts(db, user_id),
        device_trusted=has_device_trust(existing_device, user.remember_device_token),
    )
    profile = db.get(BehavioralProfile, user_id)
    hybrid = assess_hybrid_risk(
        context, user.keystroke_features, profile, request.app.state.risk_models, settings,
    )
    risk = hybrid.risk
    behavior = hybrid.behavior
    audit_context = context.snapshot()
    audit_context["behavior"] = behavior.model_dump(exclude={"feature_deviations"})
    audit_context["hybrid_risk"] = hybrid.audit
    outcome = {"low": "success", "medium": "mfa_required", "high": "blocked"}[risk.level]
    reasons = risk.reason_codes
    challenge = None
    if risk.level == "medium":
        enrollment = db.get(MFAEnrollment, user_id)
        if enrollment is None or enrollment.confirmed_at is None:
            outcome = "blocked"
            reasons = [*reasons, "mfa_enrollment_required"]
        else:
            challenge = create_challenge(
                db, user_id=user_id, device_id=device_id, user_agent=user_agent,
                ip_address=ip_address, risk_score=risk.score, context=audit_context,
            )
    record_auth_event(
        db,
        user_id=user_id,
        outcome=outcome,
        context=audit_context,
        risk=risk,
        reason_codes=reasons,
    )

    if risk.level != "low":
        db.commit()
        if challenge is not None:
            response.status_code = status.HTTP_202_ACCEPTED
            response.headers["Cache-Control"] = "no-store"
            return challenge
        if risk.level == "medium":
            raise HTTPException(status_code=403, detail={
                "code": "mfa_enrollment_required",
                "message": "Authenticator enrollment is required. Set it up from an allowed session.",
            })
        raise HTTPException(status_code=403, detail="High-risk login detected. Access denied.")

    if device_id:
        record_device(db, user_id, device_id, user_agent, ip_address)

    result = LoginResponse(
        access_token=create_access_token(user_id, stored_user.email, risk.score, risk.level),
        risk_score=risk.score,
        risk_level=risk.level,
        requires_mfa=False,
        user=UserResponse.model_validate(stored_user),
        behavior=behavior,
    )
    db.commit()
    return result


# ==========================================
# AUTHENTICATED USER PROFILE
# ==========================================

@router.get("/me", response_model=UserResponse)
def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(
        bearer_scheme
    ),
    db: Session = Depends(get_db),
):

    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = verify_access_token(
            credentials.credentials
        )

        user_id = int(payload["sub"])

    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.get(User, user_id)

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User no longer exists",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return user


@router.get("/behavior/enrollment", response_model=EnrollmentStatus)
def get_behavioral_enrollment(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EnrollmentStatus:
    return enrollment_status(db.get(BehavioralProfile, user.id))


@router.post(
    "/behavior/enrollment",
    response_model=EnrollmentStatus,
    status_code=status.HTTP_201_CREATED,
)
def enroll_behavior(
    enrollment: BehavioralEnrollment,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EnrollmentStatus:
    user_id = user.id
    try:
        profile = create_profile(db, user_id, enrollment.samples)
        result = enrollment_status(profile)
        db.commit()
    except IntegrityError:
        db.rollback()
        if db.get(BehavioralProfile, user_id) is not None:
            raise HTTPException(status_code=409, detail="A provisional profile already exists") from None
        raise
    return result
