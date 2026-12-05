from datetime import datetime, timezone

from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import insert

from app.models.device import UserDevice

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
) -> UserDevice:

    now = datetime.now(timezone.utc)

    statement = insert(UserDevice).values(
        user_id=user_id,
        device_id=device_id,
        device_name="Browser device",
        user_agent=user_agent,
        last_ip_address=ip_address,
        is_trusted=False,
        first_seen_at=now,
        last_seen_at=now,
    )
#Creates or updates a device record
    statement = statement.on_conflict_do_update(
        index_elements=["user_id", "device_id"],
        set_={
            "user_agent": user_agent,
            "last_ip_address": ip_address,
            "last_seen_at": now,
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