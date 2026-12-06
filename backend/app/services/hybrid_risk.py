"""Fuse additive evidence while preserving the existing contextual risk floor."""

from dataclasses import dataclass
from math import floor

from app.config import Settings
from app.models.behavior import BehavioralProfile
from app.schemas.behavior import BehavioralAssessment, KeystrokeFeatures
from app.services.behavior_service import measure_behavior
from app.services.ml_risk import (
    BEHAVIORAL, CONTEXTUAL, RiskModels, behavioral_inputs, contextual_inputs, evaluate_model,
)
from app.services.risk_engine import LoginContext, RiskAssessment, calculate_login_risk, risk_level


FUSION_VERSION = "additive-v1"
ACTIONS = {"low": "allow", "medium": "mfa", "high": "deny"}


@dataclass(frozen=True)
class HybridAssessment:
    risk: RiskAssessment
    behavior: BehavioralAssessment
    audit: dict


def assess_hybrid_risk(
    context: LoginContext,
    sample: KeystrokeFeatures | None,
    profile: BehavioralProfile | None,
    models: RiskModels,
    settings: Settings,
) -> HybridAssessment:
    rules = calculate_login_risk(context)
    behavior, deviations = measure_behavior(sample, profile)
    behavioral_ml = evaluate_model(models.behavioral, BEHAVIORAL, behavioral_inputs(deviations))
    contextual_ml = evaluate_model(models.contextual, CONTEXTUAL, contextual_inputs(context))

    statistical_points = floor(settings.risk_statistical_max_points * (behavior.score or 0) / 100 + 0.5)
    behavioral_points = settings.risk_behavioral_ml_points if behavioral_ml.flagged else 0
    contextual_points = settings.risk_contextual_ml_points if contextual_ml.flagged else 0
    final = min(100, rules.score + statistical_points + behavioral_points + contextual_points)
    level = risk_level(final)
    action = ACTIONS[level]
    reasons = [
        *rules.reason_codes,
        *(code for points, code in (
            (statistical_points, "behavior_statistical_risk"),
            (behavioral_points, "behavior_ml_threshold_met"),
            (contextual_points, "context_ml_threshold_met"),
        ) if points),
        f"risk_decision_{action}",
    ]
    audit = {
        "fusion_version": FUSION_VERSION,
        "contextual_rules": {"score": rules.score, "level": rules.level, "reason_codes": rules.reason_codes},
        "statistical_behavior": {
            "score": behavior.score,
            "status": behavior.status,
            "reason_code": behavior.reason_code,
            "points": statistical_points,
        },
        "behavioral_ml": behavioral_ml.snapshot(behavioral_points),
        "contextual_ml": contextual_ml.snapshot(contextual_points),
        "configured_points": {
            "statistical_max": settings.risk_statistical_max_points,
            "behavioral_ml": settings.risk_behavioral_ml_points,
            "contextual_ml": settings.risk_contextual_ml_points,
        },
        "final_score": final,
        "action": action,
        "reason_codes": reasons,
    }
    return HybridAssessment(RiskAssessment(final, level, reasons), behavior, audit)
