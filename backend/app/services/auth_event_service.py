from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.auth_event import AuthEvent
from app.services.risk_engine import RiskAssessment


def count_recent_failed_attempts(db: Session, user_id: int) -> int:
    now = datetime.now(timezone.utc)
    return db.execute(
        select(func.count())
        .select_from(AuthEvent)
        .where(
            AuthEvent.user_id == user_id,
            AuthEvent.outcome == "failed",
            AuthEvent.created_at >= now - timedelta(minutes=15),
            AuthEvent.created_at <= now,
        )
    ).scalar_one()


def record_auth_event(
    db: Session,
    *,
    user_id: int | None,
    outcome: str,
    context: dict,
    reason_codes: list[str],
    risk: RiskAssessment | None = None,
) -> None:
    """Stage an audit row. The caller owns the transaction."""
    db.add(AuthEvent(
        user_id=user_id,
        outcome=outcome,
        context=context,
        reason_codes=reason_codes,
        risk_score=risk.score if risk else None,
        risk_level=risk.level if risk else None,
    ))
