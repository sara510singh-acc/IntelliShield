from math import sqrt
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
    enrollment = enrollment_status(profile)
    if sample is None or profile is None or profile.sample_count < 5:
        return BehavioralAssessment(
            enrollment=enrollment,
            status="unavailable",
            reason_code="sample_missing" if sample is None else "profile_unavailable",
        )

    deviations = {
        name: abs(value - profile.feature_means[name]) / max(profile.feature_stds[name], STD_FLOORS[name])
        for name, value in sample.model_dump().items()
    }
    rms = sqrt(mean(value ** 2 for value in deviations.values()))
    return BehavioralAssessment(
        enrollment=enrollment,
        status="scored",
        score=round(min(100, 25 * rms), 2),
        reason_code="provisional_profile_comparison",
        feature_deviations={name: round(value, 2) for name, value in deviations.items()},
    )
