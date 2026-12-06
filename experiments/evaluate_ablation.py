"""Evaluate frozen models and controlled policy scenarios without a database connection."""

import argparse
from itertools import product
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

import matplotlib
import numpy as np
from sklearn.metrics import roc_curve

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from prepare_datasets import CONTEXT
from train_models import BEHAVIOR_FEATURES, baseline_scores, digest, evaluate, read_splits, write_json


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))
with patch.dict(os.environ, {
    "DATABASE_URL": "sqlite:///:memory:",
    "SECRET_KEY": "offline-ablation-placeholder".ljust(32, "-"),
    "MFA_ENCRYPTION_KEY": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
    "RISK_STATISTICAL_MAX_POINTS": "25",
    "RISK_BEHAVIORAL_ML_POINTS": "15",
    "RISK_CONTEXTUAL_ML_POINTS": "10",
}):
    from app.config import settings
    from app.models.behavior import BehavioralProfile
    from app.schemas.behavior import KeystrokeFeatures
    from app.services.hybrid_risk import ACTIONS, assess_hybrid_risk
    from app.services.ml_risk import BEHAVIORAL, CONTEXTUAL, DEVICE_STATUSES, RiskModels
    from app.services.risk_engine import LoginContext, calculate_login_risk


WEIGHTS = ("risk_statistical_max_points", "risk_behavioral_ml_points", "risk_contextual_ml_points")
VARIANTS = {
    "Full hybrid": (),
    "No statistical": WEIGHTS[:1],
    "No behavioral ML": WEIGHTS[1:2],
    "No contextual ML": WEIGHTS[2:],
    "No ML": WEIGHTS[1:],
    "Contextual rules only": WEIGHTS,
}
SEVERITY = {"allow": 0, "mfa": 1, "deny": 2}
TIMING = dict(dwell_mean_ms=80, dwell_std_ms=15, flight_mean_ms=40, flight_std_ms=20,
              duration_ms=1000, keystroke_count=12)
PROFILE = BehavioralProfile(sample_count=5, feature_means=TIMING, feature_stds=dict.fromkeys(TIMING, 0))
NORMAL = KeystrokeFeatures(**TIMING)
ANOMALOUS = KeystrokeFeatures(**(TIMING | {"dwell_mean_ms": 600, "duration_ms": 9000}))


def held_out(data, models, output):
    manifest_path = data / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    frozen = json.loads((HERE / "results/metrics.json").read_text(encoding="utf-8"))["tasks"]
    report = {"manifest_sha256": digest(manifest_path), "tasks": {}}
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.4), layout="constrained")
    for axis, (task, key, file, groups, spec, features, baseline) in zip(axes, (
        ("behavioral", "cmu", "cmu_attempts.csv", ("probe_subject", "claimed_subject"),
         BEHAVIORAL, BEHAVIOR_FEATURES, "statistical_baseline"),
        ("contextual", "synthetic_context", "synthetic_context.csv", ("account",),
         CONTEXTUAL, CONTEXT, "contextual_baseline"),
    )):
        test = read_splits(data / file, manifest[key], groups, spec.dataset)["test"]
        contextual = task == "contextual"
        model = getattr(models, task)
        labels = test["label"].to_numpy()
        scores = model.predict_proba(test[list(features)])[:, 1]
        if contextual:
            rules = np.array([calculate_login_risk(LoginContext(*row)).score
                              for row in test[list(CONTEXT)].itertuples(index=False, name=None)])
        else:
            rules = baseline_scores(test, contextual=False)
        cutoff = frozen[task]["models"][baseline]["validation"]["threshold"]
        comparisons = {
            "ML frozen cutoff": evaluate(labels, scores, spec.threshold),
            "Baseline validation cutoff": evaluate(labels, rules, cutoff),
        }
        if contextual:
            comparisons.update({f"Rules at {threshold}": evaluate(labels, rules, threshold)
                                for threshold in (50, 75)})
        for name, values in ((spec.family.replace("_", " ").title(), scores),
                             ("Contextual rules" if contextual else "Statistical baseline", rules)):
            x, y, _ = roc_curve(labels, values)
            axis.plot(x, y, label=name)
        for name, metrics in comparisons.items():
            axis.scatter(metrics["frr"], metrics["recall"], marker="o", s=30, label=name)
        axis.plot([0, 1], [0, 1], linestyle="--", color="0.65")
        axis.set(title=task.capitalize(), xlabel="Genuine flagged rate", ylabel="Impostor flagged rate",
                 xlim=(0, 1), ylim=(0, 1))
        axis.legend(loc="lower right", fontsize=8)
        report["tasks"][task] = {"rows": len(test), "model_sha256": spec.digest, "comparisons": comparisons}
    fig.suptitle("Held-out datasets | Different test populations")
    fig.savefig(output / "held_out_roc.png", dpi=150)
    plt.close(fig)
    return report


def scenarios():
    # Labels describe the scripted claimant. They do not depend on the model output.
    for name, label, device, failures, changed, sample, profile, failure in (
        ("Routine trusted", 0, "trusted", 0, False, NORMAL, PROFILE, False),
        ("New device", 0, "new", 0, False, NORMAL, PROFILE, False),
        ("No timing", 0, "missing", 0, False, None, PROFILE, False),
        ("No profile near MFA cutoff", 0, "recognized_untrusted", 2, False, NORMAL, None, False),
        ("Atypical genuine typing", 0, "new", 0, False, ANOMALOUS, PROFILE, False),
        ("Genuine retry with changed context", 0, "recognized_untrusted", 3, True, NORMAL, PROFILE, False),
        ("Impostor with abnormal typing", 1, "missing", 0, False, ANOMALOUS, PROFILE, False),
        ("Impostor with timing omitted", 1, "new", 0, False, None, PROFILE, False),
        ("Impostor mimics enrolled typing", 1, "trusted", 0, False, NORMAL, PROFILE, False),
        ("Impostor at MFA floor", 1, "new", 2, False, None, PROFILE, False),
        ("Impostor at deny floor", 1, "recognized_untrusted", 3, True, None, PROFILE, False),
        ("Impostor during model outage", 1, "new", 2, False, ANOMALOUS, PROFILE, True),
    ):
        yield name, label, LoginContext(device, True, changed, True, False, failures), sample, profile, failure


def assert_floor(result, rules):
    if result.risk.score < rules.score or SEVERITY[result.audit["action"]] < SEVERITY[ACTIONS[rules.level]]:
        raise AssertionError("Hybrid risk downgraded contextual policy")


def verify_grid(models):
    count = 0
    for device, ip, ua, failures in product((*DEVICE_STATUSES, "unchecked"), range(3), range(3),
                                            (None, 0, 1, 2, 3, 4, 5, 6, 100)):
        recognized = device in ("trusted", "recognized_untrusted")
        if (not recognized and 2 in (ip, ua)) or (
            device != "missing" and (failures is None) != (device == "unchecked")
        ):
            continue
        context = LoginContext(device, ip > 0, ip == 2, ua > 0, ua == 2, failures)
        rules = calculate_login_risk(context)
        for sample, profile, active_models in (
            (None, PROFILE, models), (NORMAL, PROFILE, models), (ANOMALOUS, PROFILE, models),
            (ANOMALOUS, PROFILE, RiskModels(None, None)),
        ):
            assert_floor(assess_hybrid_risk(context, sample, profile, active_models, settings), rules)
            count += 1
    return count


def hybrid(models, output):
    summaries = {}
    rows = []
    for name, label, context, sample, profile, outage in scenarios():
        rules = calculate_login_risk(context)
        variants = {}
        for variant, disabled in VARIANTS.items():
            config = settings.model_copy(update=dict.fromkeys(disabled, 0))
            result = assess_hybrid_risk(context, sample, profile, RiskModels(None, None) if outage else models,
                                        config)
            assert_floor(result, rules)
            variants[variant] = result.audit
        rows.append({"scenario": name, "impostor": label, "context": context.snapshot(),
                     "model_outage": outage, "variants": variants})

    labels = np.array([row["impostor"] for row in rows])
    for variant in VARIANTS:
        scores = np.array([row["variants"][variant]["final_score"] for row in rows])
        summaries[variant] = {
            "actions": {"allow": int(sum(scores < 50)), "mfa": int(sum((scores >= 50) & (scores < 75))),
                        "deny": int(sum(scores >= 75))},
            "flag_at_mfa_or_deny": evaluate(labels, scores, 50),
            "flag_at_deny": evaluate(labels, scores, 75),
        }
    matrix = np.array([[row["variants"][variant]["final_score"] for variant in VARIANTS] for row in rows])
    fig, axis = plt.subplots(figsize=(10.5, 6.5), layout="constrained")
    axis.imshow(np.digitize(matrix, (50, 75)), cmap=matplotlib.colors.ListedColormap(
        ["#bce4cf", "#fde19b", "#f6b1a8"]), aspect="auto", vmin=0, vmax=2)
    for (i, j), score in np.ndenumerate(matrix):
        axis.text(j, i, f"{score} {'DENY' if score >= 75 else 'MFA' if score >= 50 else 'ALLOW'}",
                  ha="center", va="center", fontsize=9)
    axis.set(xticks=range(len(VARIANTS)), xticklabels=list(VARIANTS),
             yticks=range(len(rows)), yticklabels=[row["scenario"] for row in rows],
             title="Controlled authentication scenarios | Hybrid risk ablations")
    axis.tick_params(axis="x", labelrotation=23)
    fig.savefig(output / "scenario_decisions.png", dpi=150)
    plt.close(fig)
    return {"summaries": summaries, "scenarios": rows, "policy_floor_checks": {
        "scenario_configurations": len(rows) * len(VARIANTS),
        "grid_cases": verify_grid(models),
        "downgrades": 0,
    }}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=HERE / "data")
    parser.add_argument("--output", type=Path, default=HERE / "ablation")
    args = parser.parse_args()
    models = RiskModels.load()
    if models.behavioral is None or models.contextual is None:
        raise SystemExit("Both approved model artifacts are required")
    args.output.mkdir(parents=True, exist_ok=True)
    write_json(args.output / "held_out.json", held_out(args.data, models, args.output))
    write_json(args.output / "scenarios.json", hybrid(models, args.output))


if __name__ == "__main__":
    main()
