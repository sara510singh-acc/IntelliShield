from app.models.device import UserDevice


def calculate_login_risk(
    device_id: str | None,
    user_agent: str | None,
    ip_address: str | None,
    existing_device: UserDevice | None,
) -> dict:

    risk_score = 0
    risk_factors = []

    # Device recognition and trust
    if not device_id:
        risk_score += 40
        risk_factors.append("Missing device identifier")

    elif existing_device is None:
        risk_score += 30
        risk_factors.append("New device detected")

    elif not existing_device.is_trusted:
        risk_score += 15
        risk_factors.append("Recognized but unverified device")

    # IP address assessment
    if not ip_address:
        risk_score += 15
        risk_factors.append("Missing IP address")

    elif existing_device is not None:
        if (
            existing_device.last_ip_address
            and existing_device.last_ip_address != ip_address
        ):
            risk_score += 15
            risk_factors.append("IP address changed")

    # Browser and operating system assessment
    if not user_agent:
        risk_score += 10
        risk_factors.append("Missing user agent")

    elif existing_device is not None:
        if (
            existing_device.user_agent
            and existing_device.user_agent != user_agent
        ):
            risk_score += 20
            risk_factors.append("Browser or operating system changed")

    # Restrict score to 0-100
    risk_score = min(100, max(0, risk_score))

    # Risk classification
    if risk_score >= 70:
        risk_level = "high"

    elif risk_score >= 35:
        risk_level = "medium"

    else:
        risk_level = "low"

    return {
        "risk_score": risk_score,
        "risk_level": risk_level,
        "requires_mfa": risk_level == "medium",
        "risk_factors": risk_factors,
    }