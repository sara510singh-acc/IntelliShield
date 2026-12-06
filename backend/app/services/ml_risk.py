"""Load only verified Milestone 5 artifacts and score local features."""

from dataclasses import dataclass
from hashlib import sha256
from importlib.metadata import version
from io import BytesIO
import json
import logging
from math import isfinite
from pathlib import Path

import joblib
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

from app.services.risk_engine import LoginContext


ARTIFACT_ROOT = Path(__file__).resolve().parents[1] / "ml_artifacts"
SKLEARN_VERSION = "1.6.1"
DEVICE_STATUSES = ("missing", "new", "recognized_untrusted", "trusted")
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ModelSpec:
    task: str
    dataset: str
    family: str
    estimator_type: type
    features: tuple[str, ...]
    threshold: float
    digest: str


BEHAVIORAL = ModelSpec(
    "behavioral", "cmu_public", "logistic_regression", LogisticRegression,
    ("z_dwell_mean_ms", "z_dwell_std_ms", "z_flight_mean_ms", "z_flight_std_ms",
     "z_duration_ms"),
    0.5999284352724872,
    "c5e96e128f23a2f64fc2abfb893fa8995b9cf280f79d1c09519c0f1c2383a01c",
)
CONTEXTUAL = ModelSpec(
    "contextual", "synthetic_context", "random_forest", RandomForestClassifier,
    ("device_status", "ip_present", "ip_changed", "user_agent_present",
     "user_agent_changed", "recent_failed_attempts"),
    0.2604105314482113,
    "171ab1ec6ba46112e61065ec4161a0c41c35d5ee35aca64de1ff2ecc98a822c1",
)


@dataclass(frozen=True)
class ModelSignal:
    spec: ModelSpec
    status: str
    score: float | None = None

    @property
    def flagged(self) -> bool:
        return self.score is not None and self.score >= self.spec.threshold

    def snapshot(self, points: int) -> dict:
        return {
            "family": self.spec.family,
            "version": f"sha256:{self.spec.digest}",
            "status": self.status,
            "classifier_score": self.score,
            "threshold": self.spec.threshold,
            "flagged": self.flagged,
            "points": points,
        }


def contextual_inputs(context: LoginContext) -> dict:
    failures = context.recent_failed_attempts
    if context.device_status not in DEVICE_STATUSES or failures is None or failures < 0:
        return {}
    return {
        "device_status": context.device_status,
        "ip_present": int(context.ip_present),
        "ip_changed": int(context.ip_changed),
        "user_agent_present": int(context.user_agent_present),
        "user_agent_changed": int(context.user_agent_changed),
        "recent_failed_attempts": min(failures, 5),
    }


def behavioral_inputs(deviations: dict[str, float]) -> dict:
    if not deviations:
        return {}
    return {name: deviations[name.removeprefix("z_")] for name in BEHAVIORAL.features}


def classifier_score(model: Pipeline, spec: ModelSpec, inputs: dict) -> float:
    frame = pd.DataFrame([inputs], columns=list(spec.features))
    scores = model.predict_proba(frame)
    if scores.shape != (1, 2):
        raise ValueError("Unexpected classifier output shape")
    score = float(scores[0, 1])
    if not isfinite(score) or not 0 <= score <= 1:
        raise ValueError("Invalid classifier score")
    return score


def _load_model(root: Path, spec: ModelSpec, smoke_inputs: dict) -> Pipeline | None:
    try:
        folder = root / spec.task
        schema = json.loads((folder / "feature_schema.json").read_text(encoding="utf-8"))
        if (
            schema["dataset"] != spec.dataset or schema["model"] != spec.family
            or tuple(field["name"] for field in schema["features"]) != spec.features
            or schema["class_order"] != [0, 1] or schema["positive_class"] != 1
            or schema["threshold"] != spec.threshold
            or schema["artifact"] != {"file": "model.joblib", "sha256": spec.digest}
            or version("scikit-learn") != SKLEARN_VERSION
        ):
            raise ValueError("Unexpected schema or runtime")
        payload = (folder / "model.joblib").read_bytes()
        # Joblib deserialization can execute code. Verify the exact bytes before loading them.
        if sha256(payload).hexdigest() != spec.digest:
            raise ValueError("Unexpected model digest")
        model = joblib.load(BytesIO(payload))
        if (
            not isinstance(model, Pipeline) or model.classes_.tolist() != [0, 1]
            or tuple(model.feature_names_in_) != spec.features
            or not isinstance(model.named_steps["model"], spec.estimator_type)
        ):
            raise ValueError("Unexpected model pipeline")
        classifier_score(model, spec, smoke_inputs)
        return model
    except Exception:
        # Startup continues with rules and any independently validated model.
        logger.warning("Risk model unavailable at startup: %s", spec.task)
        return None


@dataclass(frozen=True)
class RiskModels:
    behavioral: Pipeline | None
    contextual: Pipeline | None

    @classmethod
    def load(cls, root: Path = ARTIFACT_ROOT) -> "RiskModels":
        return cls(
            behavioral=_load_model(root, BEHAVIORAL, dict.fromkeys(BEHAVIORAL.features, 0.0)),
            contextual=_load_model(root, CONTEXTUAL, contextual_inputs(
                LoginContext("new", True, False, True, False, 0),
            )),
        )


def evaluate_model(model: Pipeline | None, spec: ModelSpec, inputs: dict) -> ModelSignal:
    if model is None:
        return ModelSignal(spec, "artifact_unavailable")
    if not inputs:
        return ModelSignal(spec, "inputs_unavailable")
    try:
        return ModelSignal(spec, "scored", classifier_score(model, spec, inputs))
    except Exception:
        return ModelSignal(spec, "inference_failed")
