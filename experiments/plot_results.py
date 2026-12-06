"""Write standalone test-set figures for each experiment."""

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
from sklearn.metrics import ConfusionMatrixDisplay, roc_curve


METRICS = {
    "accuracy": "Accuracy",
    "precision": "Precision",
    "recall": "Recall",
    "f1": "F1",
    "roc_auc": "ROC-AUC",
    "pr_auc": "PR-AUC (AP)",
    "far": "FAR ↓",
    "frr": "FRR ↓",
}
COLORS = ("#2c6da4", "#437b54", "#855b86")


def save(figure, path):
    figure.savefig(path, dpi=150)
    plt.close(figure)


def save_plots(output, title, labels, results):
    figure, axes = plt.subplots(1, len(results), figsize=(11, 3.8), layout="constrained",
                               sharey=True)
    figure.suptitle(f"{title} | Test confusion matrices")
    for axis, (name, (_, metrics)) in zip(axes, results.items()):
        display = ConfusionMatrixDisplay(np.array(metrics["confusion_matrix"]),
                                         display_labels=["Genuine", "Impostor"])
        display.plot(ax=axis, colorbar=False, cmap="Blues", values_format="d")
        axis.set_title(f"{name}\nThreshold ≥ {metrics['threshold']:.4g}", fontsize=10)
    save(figure, output / "confusion_matrices.png")

    figure, axis = plt.subplots(figsize=(6, 5), layout="constrained")
    for (name, (scores, metrics)), color in zip(results.items(), COLORS):
        fpr, tpr, _ = roc_curve(labels, scores)
        axis.plot(fpr, tpr, color=color, label=f"{name} ({metrics['roc_auc']:.3f})")
        axis.scatter(metrics["frr"], 1 - metrics["far"], color=color, zorder=3)
    axis.plot([0, 1], [0, 1], linestyle="--", color="0.6", linewidth=1)
    axis.set(xlabel="Genuine rejection rate (FRR)", ylabel="Impostor detection rate (1 − FAR)",
             title=f"{title} | Test ROC", xlim=(0, 1), ylim=(0, 1))
    axis.legend(loc="lower right", title="Model (ROC-AUC)")
    save(figure, output / "roc_curves.png")

    figure, axis = plt.subplots(figsize=(10, 4.5), layout="constrained")
    positions = np.arange(len(METRICS))
    width = 0.25
    for index, ((name, (_, metrics)), color) in enumerate(zip(results.items(), COLORS)):
        axis.bar(positions + (index - 1) * width, [metrics[key] for key in METRICS],
                 width, color=color, label=name)
    axis.set(xticks=positions, xticklabels=list(METRICS.values()), ylim=(0, 1),
             title=f"{title} | Test model comparison")
    axis.set_axisbelow(True)
    axis.grid(axis="y", color="0.88")
    axis.legend(loc="upper center", bbox_to_anchor=(0.5, -0.08), ncols=3)
    save(figure, output / "model_comparison.png")
