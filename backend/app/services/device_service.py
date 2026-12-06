from datetime import datetime, timezone
from secrets import compare_digest

from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import insert

from app.models.device import UserDevice
from app.security import token_digest


def has_device_trust(device: UserDevice | None, token: str | None) -> bool:
    return bool(
        device and device.is_trusted and device.trust_token_digest and token
        and compare_digest(device.trust_token_digest, token_digest(token))
    )

#Retrieves an existing device belonging to a specific user
def get_user_device(
    db: Session,
    user_id: int,
    device_id: str,
) -> UserDevice | None:

    return (
        db.query(UserDevice)
        .filter(
            UserDevice.user_id == user_id,
            UserDevice.device_id == device_id,
        )
        .first()
    )

#Creates or updates a device record
def record_device(
    db: Session,
    user_id: int,
    device_id: str,
    user_agent: str | None,
    ip_address: str | None,
    trust_token: str | None = None,
) -> UserDevice:

    now = datetime.now(timezone.utc)
    trust = {
        "is_trusted": True,
        "trusted_at": now,
        "trust_token_digest": token_digest(trust_token),
    } if trust_token else {}

    statement = insert(UserDevice).values(
        user_id=user_id,
        device_id=device_id,
        device_name="Browser device",
        user_agent=user_agent,
        last_ip_address=ip_address,
        first_seen_at=now,
        last_seen_at=now,
        **trust,
    )
#Creates or updates a device record
    statement = statement.on_conflict_do_update(
        index_elements=["user_id", "device_id"],
        set_={
            "user_agent": user_agent,
            "last_ip_address": ip_address,
            "last_seen_at": now,
            **trust,
        },
    )

    db.execute(statement)
    #Executes pending database changes within the current transaction
    db.flush()

    return get_user_device(
        db,
        user_id,
        device_id,
    )
