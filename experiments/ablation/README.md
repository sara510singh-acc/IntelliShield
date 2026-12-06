# Milestone 7 comparative evaluation and ablation

## Held-out comparisons

The evaluator checks the prepared file hashes against the manifest and verifies
group isolation. It scores the preassigned test partitions with the checksum-validated
Milestone 5 pipelines packaged in the backend. It uses the existing contextual
rules implementation and the Milestone 2 statistical scoring formula. Frozen
ML and experimental baseline cutoffs come from Milestones 5 and 6. No fits,
calibration, or threshold searches run in this study.

| Test set and scorer | Flag cutoff | Accuracy | F1 | ROC-AUC | PR-AUC | FAR | FRR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| CMU Logistic Regression | 0.599928 | .798 | .794 | .878 | .862 | .224 | .179 |
| CMU statistical baseline | 40.43 | .514 | .588 | .528 | .512 | .307 | .665 |
| Synthetic contextual Random Forest | 0.260411 | .783 | .562 | .828 | .540 | .303 | .196 |
| Contextual rules, validation cutoff | 20 | .701 | .519 | .788 | .455 | .193 | .326 |
| Contextual rules, MFA or deny | 50 | .817 | .351 | .788 | .455 | .753 | .040 |
| Contextual rules, deny only | 75 | .801 | .026 | .788 | .455 | .987 | .002 |

CMU has 5,600 comparison rows across eight held-out participants. The contextual
test has 1,500 attempts across 30 synthetic accounts. An impostor is the positive
class. FAR is the fraction of impostors below the stated flag cutoff. FRR is
the fraction of genuine rows at or above it. At cutoff 50 a flag includes MFA.
PR-AUC is average precision. The baseline cutoff 20 is experimental. The
existing contextual action cutoffs are 50 and 75. Full precision, precision
and recall, and confusion counts are in [held_out.json](held_out.json). The
[held-out ROC curves](held_out_roc.png) show the operating points.

The behavioral ML model ranked claims better and reduced both error rates at
the evaluated cutoffs. The contextual forest improved ROC-AUC over the rules
by 0.040. It flagged more impostors than the rules at their existing cutoffs.
The rules at the experimental cutoff of 20 flagged more impostors than the
forest and also flagged more genuine attempts.

## Controlled hybrid scenarios

Twelve hand-specified scenarios exercise the actual Milestone 6 scorer after
the password check. Six specify genuine claimants and six specify impostors.
The fixtures cover trusted and new devices, missing typing and profiles, a
simulated outage of both models, and cases near the MFA and deny cutoffs.
Matched inputs with different claimant labels illustrate cases the scorer
cannot distinguish. Each configuration sees the same scenario inputs.
Each ablation sets the named point weight or weights to zero. The rules
remain a policy floor in every configuration. The rules-only variant sets
all three additive weights to zero.

The study measures pre-MFA policy actions. At the score-50 gate, FAR counts
impostors immediately allowed and FRR counts genuine claimants challenged or
denied. The score-75 gate instead measures impostors not immediately denied
and genuine claimants denied. MFA completion is outside the scenario model.
Per-scenario scores, action counts, and both gates' metrics are available in
[scenarios.json](scenarios.json) and the [decision heatmap](scenario_decisions.png).

| Configuration | Allow / MFA / deny | Impostor immediately allowed | Genuine challenged or denied | Impostor not immediately denied | Genuine denied |
| --- | ---: | ---: | ---: | ---: | ---: |
| Full hybrid | 5 / 4 / 3 | 2/6 | 3/6 | 4/6 | 1/6 |
| No statistical behavior | 7 / 3 / 2 | 3/6 | 2/6 | 5/6 | 1/6 |
| No behavioral ML | 6 / 3 / 3 | 3/6 | 3/6 | 4/6 | 1/6 |
| No contextual ML | 6 / 3 / 3 | 2/6 | 2/6 | 4/6 | 1/6 |
| No ML | 8 / 1 / 3 | 3/6 | 1/6 | 4/6 | 1/6 |
| Contextual rules only | 8 / 2 / 2 | 3/6 | 1/6 | 5/6 | 1/6 |

Removing behavioral ML changed the abnormal-typing impostor from MFA
to allow (55 to 40). Removing contextual ML changed the genuine claimant
without a profile from MFA to allow (55 to 45). During the scripted outage
the full policy retained the rules and statistical contributions (50 + 25).

The floor check requires both the hybrid score and action to meet or exceed
the contextual baseline. It checks 72 scenario/configuration combinations
and 864 combinations across a grid of device states, IP and user-agent states,
failure counts including values above the training range, typing inputs and
model availability. No downgrades occurred. The formula also guarantees the
floor for valid application inputs because all additions are nonnegative and
the existing contextual score is at most 100.

The scripted cases are a coverage exercise. Their class balance and changes
in action do not estimate live error rates or the source population's attack
prevalence. CMU uses fixed-password typing and simulated identity claims,
with repeated probes. The contextual data reflect the synthetic generator.
Neither dataset can measure the joint policy. Joint FAR and FRR after MFA
would require real labeled attempts containing both signal types and MFA
outcomes.

## Reproduce

Use Python 3.12 and the prepared Milestone 4 data. From the repository root,
with the backend virtual environment active:

```powershell
python -m pip install -r backend/requirements-test.txt -r experiments/requirements.txt
python -B experiments/evaluate_ablation.py
python -B experiments/evaluate_ablation.py --output experiments/.venv/ablation_repeat
```

Two runs produced byte-identical JSON reports and figures on Windows with
Python 3.12.6. All six held-out operating points exactly matched the saved
Milestone 5 metrics, and all 22 backend tests passed.
The scenario runner supplies isolated settings and uses
no database connection. Existing endpoint and MFA lifecycle coverage can be
rerun from `backend/` with `python -B -m unittest discover -s tests -v`.
