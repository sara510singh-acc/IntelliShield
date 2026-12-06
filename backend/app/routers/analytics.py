from datetime import timezone

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.auth_event import AuthEvent
from app.models.user import User
from app.routers.auth import get_current_user


router = APIRouter()
OUTCOMES = ("success", "failed", "blocked", "mfa_required")
LEVELS = ("low", "medium", "high", "unscored")
REASONS = {
    "invalid_credentials": "Credentials were rejected.",
    "device_identifier_invalid": "The device identifier was invalid.",
    "device_missing": "No device identifier was provided.",
    "device_new": "The device had not been seen before.",
    "device_untrusted": "The recognized device was not verified as trusted.",
    "ip_missing": "Network information was unavailable.",
    "ip_changed": "The network address changed since this device was seen.",
    "user_agent_missing": "Browser information was unavailable.",
    "user_agent_changed": "Browser information changed for this device.",
    "recent_credential_failures": "Recent failed credential checks increased risk.",
    "behavior_statistical_risk": "Typing differed from the enrolled profile.",
    "behavior_ml_threshold_met": "The behavioral model flagged the typing comparison.",
    "context_ml_threshold_met": "The contextual model flagged the sign-in context.",
    "risk_decision_allow": "The risk score permitted sign-in.",
    "risk_decision_mfa": "The risk score required an authenticator check.",
    "risk_decision_deny": "The risk score reached the denial threshold.",
    "mfa_enrollment_required": "A confirmed authenticator was required.",
    "mfa_setup_started": "Authenticator setup started.",
    "mfa_enrollment_confirmed": "Authenticator enrollment was confirmed.",
    "mfa_verified": "The authenticator check succeeded.",
    "mfa_challenge_expired": "The authenticator challenge expired.",
    "mfa_challenge_used": "The authenticator challenge had already been used.",
    "mfa_otp_replayed": "The authenticator code had already been used.",
    "mfa_otp_invalid": "The authenticator code was rejected.",
    "mfa_rate_limited": "Too many authenticator checks were attempted.",
    "mfa_credentials_invalid": "The password check for authenticator setup failed.",
    "mfa_already_confirmed": "An authenticator was already confirmed.",
    "mfa_unavailable": "The authenticator check was unavailable.",
    "mfa_setup_not_pending": "There was no pending authenticator setup.",
    "mfa_challenge_invalid": "The authenticator challenge was invalid.",
    "mfa_challenge_attempts_exhausted": "The authenticator challenge reached its attempt limit.",
}
COMPONENTS = ("contextual_rules", "statistical_behavior", "behavioral_ml", "contextual_ml")


def object_or_empty(value):
    return value if isinstance(value, dict) else {}


def number(value, maximum):
    return value if type(value) in (int, float) and 0 <= value <= maximum else None


def event_summary(event):
    context = object_or_empty(event.context)
    hybrid = object_or_empty(context.get("hybrid_risk"))
    components = {}
    for name in COMPONENTS:
        component = object_or_empty(hybrid.get(name))
        ml = name.endswith("_ml")
        score = number(component.get("classifier_score" if ml else "score"), 1 if ml else 100)
        points = score if name == "contextual_rules" else number(component.get("points"), 100)
        if name == "statistical_behavior" and not component:
            score = number(object_or_empty(context.get("behavior")).get("score"), 100)
        components[name] = {"score": score, "points": points}

    codes = event.reason_codes if isinstance(event.reason_codes, list) else []
    explanations = [REASONS[code] for code in codes if isinstance(code, str) and code in REASONS]
    created = event.created_at
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return {
        "id": event.id, "created_at": created.isoformat(), "outcome": event.outcome,
        "risk_score": event.risk_score, "risk_level": event.risk_level,
        "explanations": explanations, "components": components,
    }


@router.get("/analytics")
def authentication_analytics(
    response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    owned = AuthEvent.user_id == user.id
    counts = dict.fromkeys(OUTCOMES, 0)
    distribution = dict.fromkeys(LEVELS, 0)
    level = AuthEvent.risk_level
    for outcome, risk_level, count in db.execute(
        select(AuthEvent.outcome, level, func.count()).where(owned).group_by(AuthEvent.outcome, level)
    ):
        counts[outcome] += count
        distribution[risk_level or "unscored"] += count
    recent = db.scalars(select(AuthEvent).where(owned)
                         .order_by(AuthEvent.created_at.desc(), AuthEvent.id.desc()).limit(20))
    return {
        "counts": {"total": sum(counts.values()), **counts},
        "risk_distribution": distribution,
        "recent": [event_summary(event) for event in recent],
    }
