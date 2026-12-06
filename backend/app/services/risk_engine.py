from dataclasses import asdict, dataclass

from app.models.device import UserDevice


@dataclass(frozen=True)
class LoginContext:
    device_status: str
    ip_present: bool
    ip_changed: bool
    user_agent_present: bool
    user_agent_changed: bool
    recent_failed_attempts: int | None

    def snapshot(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class RiskAssessment:
    score: int
    level: str
    reason_codes: list[str]


def risk_level(score: int) -> str:
    return "high" if score >= 75 else "medium" if score >= 50 else "low"


def build_login_context(
    device_id: str | None,
    user_agent: str | None,
    ip_address: str | None,
    existing_device: UserDevice | None = None,
    recent_failed_attempts: int | None = None,
    device_trusted: bool = False,
) -> LoginContext:
    if not device_id:
        device_status = "missing"
    elif recent_failed_attempts is None:
        device_status = "unchecked"
    elif existing_device is None:
        device_status = "new"
    else:
        device_status = "trusted" if device_trusted else "recognized_untrusted"

    return LoginContext(
        device_status=device_status,
        ip_present=bool(ip_address),
        ip_changed=bool(
            ip_address and existing_device and existing_device.last_ip_address
            and ip_address != existing_device.last_ip_address
        ),
        user_agent_present=bool(user_agent),
        user_agent_changed=bool(
            user_agent and existing_device and existing_device.user_agent
            and user_agent != existing_device.user_agent
        ),
        recent_failed_attempts=recent_failed_attempts,
    )


def calculate_login_risk(context: LoginContext) -> RiskAssessment:
    rules = (
        (context.device_status == "missing", 15, "device_missing"),
        (context.device_status == "new", 20, "device_new"),
        (context.device_status == "recognized_untrusted", 15, "device_untrusted"),
        (not context.ip_present, 10, "ip_missing"),
        (context.ip_changed, 15, "ip_changed"),
        (not context.user_agent_present, 10, "user_agent_missing"),
        (context.user_agent_changed, 15, "user_agent_changed"),
        (bool(context.recent_failed_attempts),
         15 * min(context.recent_failed_attempts or 0, 3), "recent_credential_failures"),
    )
    score = sum(points for applies, points, _ in rules if applies)
    reasons = [code for applies, _, code in rules if applies]
    return RiskAssessment(score, risk_level(score), reasons)
