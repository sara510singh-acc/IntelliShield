from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class KeystrokeFeatures(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    dwell_mean_ms: float = Field(gt=0, le=5000)
    dwell_std_ms: float = Field(ge=0, le=5000)
    flight_mean_ms: float = Field(ge=-5000, le=30000)
    flight_std_ms: float = Field(ge=0, le=30000)
    duration_ms: float = Field(gt=0, le=30000)
    keystroke_count: int = Field(ge=8, le=72)

    @model_validator(mode="after")
    def check_duration(self) -> "KeystrokeFeatures":
        if self.dwell_mean_ms > self.duration_ms or abs(self.flight_mean_ms) > self.duration_ms:
            raise ValueError("Mean intervals must fit within the sample duration")
        return self


class BehavioralEnrollment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    samples: list[KeystrokeFeatures] = Field(min_length=5, max_length=10)


class EnrollmentStatus(BaseModel):
    status: Literal["not_enrolled", "provisional"]
    sample_count: int


class BehavioralAssessment(BaseModel):
    enrollment: EnrollmentStatus
    status: Literal["unavailable", "scored"]
    score: float | None = None
    reason_code: Literal[
        "sample_missing", "profile_unavailable", "provisional_profile_comparison",
    ]
    feature_deviations: dict[str, float] = Field(default_factory=dict)
