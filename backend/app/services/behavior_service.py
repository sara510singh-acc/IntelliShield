from math import isfinite, sqrt
from statistics import mean, stdev

from sqlalchemy.orm import Session

from app.models.behavior import BehavioralProfile, BehavioralSample
from app.schemas.behavior import BehavioralAssessment, EnrollmentStatus, KeystrokeFeatures


STD_FLOORS = {
    "dwell_mean_ms": 15,
    "dwell_std_ms": 15,
    "flight_mean_ms": 25,
    "flight_std_ms": 25,
    "duration_ms": 150,
    "keystroke_count": 1,
}


def enrollment_status(profile: BehavioralProfile | None) -> EnrollmentStatus:
    if profile is None:
        return EnrollmentStatus(status="not_enrolled", sample_count=0)
    return EnrollmentStatus(status="provisional", sample_count=profile.sample_count)


def create_profile(
    db: Session, user_id: int, samples: list[KeystrokeFeatures],
) -> BehavioralProfile:
    vectors = [sample.model_dump() for sample in samples]
    columns = {name: [vector[name] for vector in vectors] for name in STD_FLOORS}
    profile = BehavioralProfile(
        user_id=user_id,
        sample_count=len(vectors),
        feature_means={name: mean(values) for name, values in columns.items()},
        feature_stds={name: stdev(values) for name, values in columns.items()},
    )
    db.add(profile)
    db.flush()
    db.add_all(
        BehavioralSample(user_id=user_id, sample_number=index, features=vector)
        for index, vector in enumerate(vectors, start=1)
    )
    return profile


def assess_behavior(
    sample: KeystrokeFeatures | None, profile: BehavioralProfile | None,
) -> BehavioralAssessment:
    assessment, deviations = measure_behavior(sample, profile)
    return assessment.model_copy(update={
        "feature_deviations": {name: round(value, 2) for name, value in deviations.items()},
    })


def measure_behavior(
    sample: KeystrokeFeatures | None, profile: BehavioralProfile | None,
) -> tuple[BehavioralAssessment, dict[str, float]]:
    """Return a public summary and separate, unrounded features for local inference."""
    enrollment = enrollment_status(profile)
    if sample is None or profile is None or profile.sample_count < 5:
        return BehavioralAssessment(
            enrollment=enrollment,
            status="unavailable",
            reason_code="sample_missing" if sample is None else "profile_unavailable",
        ), {}

    try:
        deviations = {}
        for name, value in sample.model_dump().items():
            center = profile.feature_means[name]
            spread = profile.feature_stds[name]
            if not isfinite(center) or not isfinite(spread) or spread < 0:
                raise ValueError("Invalid profile statistics")
            deviations[name] = abs(value - center) / max(spread, STD_FLOORS[name])
        rms = sqrt(mean(value ** 2 for value in deviations.values()))
    except (KeyError, TypeError, ValueError, OverflowError):
        return BehavioralAssessment(
            enrollment=enrollment, status="unavailable", reason_code="profile_unavailable",
        ), {}
    return BehavioralAssessment(
        enrollment=enrollment,
        status="scored",
        score=round(min(100, 25 * rms), 2),
        reason_code="provisional_profile_comparison",
    ), deviations
