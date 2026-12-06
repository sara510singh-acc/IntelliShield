"""Offline equivalents of the application's scoring functions."""

from math import sqrt
from statistics import mean


def statistical_score(deviations):
    # The app takes the RMS of all six unrounded deviations before capping and rounding.
    return round(min(100, 25 * sqrt(mean(value ** 2 for value in deviations))), 2)


def contextual_score(device_status, ip_present, ip_changed, user_agent_present,
                     user_agent_changed, recent_failed_attempts):
    # Match calculate_login_risk for the prepared LoginContext fields.
    device_points = {"missing": 15, "new": 20, "recognized_untrusted": 15}
    return (
        device_points.get(device_status, 0)
        + 10 * (not ip_present) + 15 * ip_changed
        + 10 * (not user_agent_present) + 15 * user_agent_changed
        + 15 * min(recent_failed_attempts or 0, 3)
    )
