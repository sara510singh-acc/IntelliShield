"""Train and evaluate the independent Milestone 5 risk models."""

import argparse
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import platform

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score, confusion_matrix, precision_recall_curve, roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from threadpoolctl import threadpool_limits

from baselines import contextual_score, statistical_score
from plot_results import save_plots
from prepare_datasets import CONTEXT, DEVIATIONS, SEED


HERE = Path(__file__).resolve().parent
SPLITS = ("train", "validation", "test")
BEHAVIOR_FEATURES = tuple(name for name in DEVIATIONS if name != "z_keystroke_count")
CONTEXT_CATEGORIES = ("missing", "new", "recognized_untrusted", "trusted")
SEARCH = {
    "logistic_regression": [{"C": c} for c in (0.01, 0.1, 1.0, 10.0)],
    "random_forest": [
        {"n_estimators": 200, "max_depth": depth, "min_samples_leaf": leaf}
        for depth in (4, 8, None) for leaf in (5, 25)
    ],
}
NAMES = {
    "logistic_regression": "Logistic Regression",
    "random_forest": "Random Forest",
    "statistical_baseline": "Statistical baseline",
    "contextual_baseline": "Contextual baseline",
}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def read_splits(path, expected, identities, source):
    if digest(path) != expected["sha256"]:
        raise ValueError(f"{path.name} differs from the prepared manifest")
    frame = pd.read_csv(path, float_precision="round_trip")
    if (
        list(frame.columns) != expected["columns"] or len(frame) != expected["rows"]
        or set(frame["source"]) != {source} or set(frame["split"]) != set(SPLITS)
    ):
        raise ValueError(f"{path.name} has unexpected columns, source, or splits")
    partitions = {}
    seen = set()
    for name in SPLITS:
        part = frame.loc[frame["split"] == name]
        counts = part["label"].value_counts(dropna=False).to_dict()
        expected_counts = {int(label): count for label, count in expected["label_counts"][name].items()}
        groups = set(part.loc[:, list(identities)].to_numpy().ravel())
        if set(counts) != {0, 1} or counts != expected_counts or seen & groups:
            raise ValueError(f"{path.name}: invalid class counts or overlapping identities in {name}")
        if part.loc[:, list(identities)].isna().any().any():
            raise ValueError(f"{path.name}: missing identity in {name}")
        seen.update(groups)
        partitions[name] = part
    return partitions


def inputs(frame, features, contextual):
    values = frame.loc[:, list(features)]
    numeric = list(features)
    if contextual:
        numeric.remove("device_status")
        if not values["device_status"].isin(CONTEXT_CATEGORIES).all():
            raise ValueError("Unexpected prepared device status")
        for flag in numeric[:-1]:
            if not values[flag].isin((0, 1)).all():
                raise ValueError(f"{flag} must be binary")
        if not values["recent_failed_attempts"].isin(range(6)).all():
            raise ValueError("Unexpected prepared failure count")
    if not np.isfinite(values[numeric].to_numpy(dtype=float)).all():
        raise ValueError("Model inputs must be finite")
    if not contextual and (values < 0).any().any():
        raise ValueError("Absolute deviations must be non-negative")
    return values, frame["label"].to_numpy()


def pipeline(family, params, features, contextual):
    logistic = family == "logistic_regression"
    numeric_transform = StandardScaler() if logistic else "passthrough"
    preprocess = ColumnTransformer(
        [("device", OneHotEncoder(handle_unknown="ignore", sparse_output=False), ["device_status"]),
         ("numeric", numeric_transform, list(features[1:]))]
        if contextual else [("numeric", numeric_transform, list(features))]
    )
    estimator = (
        LogisticRegression(**params, solver="lbfgs", max_iter=2000, random_state=SEED)
        if logistic else RandomForestClassifier(**params, random_state=SEED, n_jobs=1)
    )
    return Pipeline([("preprocess", preprocess), ("model", estimator)])


def choose_threshold(labels, scores):
    precision, recall, thresholds = precision_recall_curve(labels, scores)
    # The trailing precision/recall point has no score threshold.
    precision, recall = precision[:-1], recall[:-1]
    f1 = np.divide(
        2 * precision * recall, precision + recall,
        out=np.zeros_like(precision), where=(precision + recall) != 0,
    )
    # Thresholds ascend. The first maximum favors fewer accepted impostors.
    best = np.flatnonzero(np.isclose(f1, f1.max(), rtol=0, atol=1e-12))[0]
    return float(thresholds[best])


def evaluate(labels, scores, threshold):
    tn, fp, fn, tp = map(int, confusion_matrix(labels, scores >= threshold, labels=[0, 1]).ravel())
    return {
        "threshold": threshold,
        "accuracy": (tn + tp) / (tn + fp + fn + tp),
        "precision": tp / (tp + fp) if tp + fp else 0.0,
        "recall": tp / (tp + fn),
        "f1": 2 * tp / (2 * tp + fp + fn),
        "roc_auc": roc_auc_score(labels, scores),
        "pr_auc": average_precision_score(labels, scores),
        "far": fn / (fn + tp),
        "frr": fp / (fp + tn),
        "confusion_matrix": [[tn, fp], [fn, tp]],
    }


def tune(family, features, contextual, train, validation):
    best_model = best_scores = None
    best_ap = -1
    candidates = []
    for params in SEARCH[family]:
        model = pipeline(family, params, features, contextual).fit(*train)
        scores = model.predict_proba(validation[0])[:, 1]
        ap = float(average_precision_score(validation[1], scores))
        candidates.append({"parameters": params, "validation_pr_auc": ap})
        if ap > best_ap:
            best_model, best_scores, best_ap = model, scores, ap
            best_params = params
    return best_model, best_scores, best_params, candidates


def baseline_scores(frame, contextual):
    if contextual:
        rows = frame.loc[:, list(CONTEXT)].itertuples(index=False, name=None)
        return np.array([contextual_score(*row) for row in rows])
    rows = frame.loc[:, list(DEVIATIONS)].itertuples(index=False, name=None)
    return np.array([statistical_score(row) for row in rows])


def run_task(partitions, features, contextual, output, dataset):
    train, validation = (inputs(partitions[name], features, contextual) for name in SPLITS[:2])
    families = {}
    models = {}
    for family in SEARCH:
        model, scores, params, candidates = tune(family, features, contextual, train, validation)
        threshold = choose_threshold(validation[1], scores)
        families[family] = {
            "parameters": params,
            "candidates": candidates,
            "validation": evaluate(validation[1], scores, threshold),
        }
        models[family] = model
    selected = max(families, key=lambda key: families[key]["validation"]["pr_auc"])

    baseline = "contextual_baseline" if contextual else "statistical_baseline"
    scores = baseline_scores(partitions["validation"], contextual)
    threshold = choose_threshold(validation[1], scores)
    families[baseline] = {"validation": evaluate(validation[1], scores, threshold)}

    # All choices are fixed before calculating any test metrics.
    test_x, test_y = inputs(partitions["test"], features, contextual)
    test_scores = {family: model.predict_proba(test_x)[:, 1] for family, model in models.items()}
    test_scores[baseline] = baseline_scores(partitions["test"], contextual)
    for family, scores in test_scores.items():
        families[family]["test"] = evaluate(test_y, scores, families[family]["validation"]["threshold"])

    output.mkdir(parents=True, exist_ok=True)
    selected_threshold = families[selected]["validation"]["threshold"]
    selected_model = models[selected]
    artifact_path = output / "model.joblib"
    joblib.dump(selected_model, artifact_path, compress=3)
    np.testing.assert_array_equal(joblib.load(artifact_path).predict_proba(test_x)[:, 1],
                                  test_scores[selected])
    write_json(output / "feature_schema.json", {
        "dataset": dataset,
        "model": selected,
        "input_format": "pandas DataFrame",
        "features": [
            {"name": name, "type": "number", "minimum": 0, "definition": "absolute standardized deviation"}
            if not contextual else contextual_field(name, selected_model)
            for name in features
        ],
        "class_order": selected_model.classes_.tolist(),
        "positive_class": 1,
        "prediction_rule": "predict_proba for class 1 >= threshold",
        "threshold": selected_threshold,
        "artifact": {"file": artifact_path.name, "sha256": digest(artifact_path)},
    })
    report = {"selected_model": selected, "models": families}
    if contextual:
        report["fixed_contextual_baseline_test"] = {
            "medium_or_high": evaluate(test_y, test_scores[baseline], 50),
            "high": evaluate(test_y, test_scores[baseline], 75),
        }
    save_plots(output, "Contextual risk" if contextual else "Behavioral risk", test_y,
               {NAMES[key]: (test_scores[key], run["test"]) for key, run in families.items()})
    return report


def contextual_field(name, model):
    if name == "device_status":
        encoder = model.named_steps["preprocess"].named_transformers_["device"]
        return {"name": name, "type": "string", "training_categories": encoder.categories_[0].tolist(),
                "unknown_category_encoding": "all zeros"}
    if name == "recent_failed_attempts":
        return {"name": name, "type": "integer", "observed_range": [0, 5]}
    return {"name": name, "type": "integer", "allowed": [0, 1]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=HERE / "data")
    parser.add_argument("--output", type=Path, default=HERE / "results")
    args = parser.parse_args()
    manifest_path = args.data / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    report = {
        "random_seed": SEED,
        "python": platform.python_version(),
        "dependencies": {
            name: version(name) for name in ("scikit-learn", "numpy", "scipy", "pandas", "joblib",
                                             "matplotlib", "threadpoolctl")
        },
        "manifest_sha256": digest(manifest_path),
        "pr_auc_method": "average precision",
        "positive_class": 1,
        "tasks": {},
    }
    with threadpool_limits(limits=1):
        for task, filename, identities, source, features in (
            ("behavioral", "cmu", ("probe_subject", "claimed_subject"), "cmu_public", BEHAVIOR_FEATURES),
            ("contextual", "synthetic_context", ("account",), "synthetic_context", CONTEXT),
        ):
            csv_path = args.data / ("cmu_attempts.csv" if filename == "cmu" else "synthetic_context.csv")
            partitions = read_splits(csv_path, manifest[filename], identities, source)
            results = run_task(partitions, features, task == "contextual", args.output / task, source)
            report["tasks"][task] = {"data": csv_path.name, **manifest[filename], **results}
            print(f"{task}: {NAMES[results['selected_model']]}")
    write_json(args.output / "metrics.json", report)


if __name__ == "__main__":
    main()
