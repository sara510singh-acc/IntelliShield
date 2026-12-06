# Milestone 4 dataset preparation

From the repository root, run `python -B experiments/prepare_datasets.py` with
Python 3.12. The script uses the standard library and seed 42. An optional
`--output` directory lets you regenerate an independent copy. By default,
`experiments/data/` contains the original public CSV, two prepared CSVs, and
`manifest.json` with column names, class counts, and SHA-256 hashes. Data
artifacts are Git-ignored. No application or database access is required.

## CMU public keystroke benchmark

Kevin Killourhy and Roy Maxion released the dataset alongside their DSN 2009
paper *Comparing Anomaly-Detection Algorithms for Keystroke Dynamics*. The
publisher reports 51 subjects with 400 repetitions each across eight sessions.
The raw CSV has 20,400 rows and 34 columns, including 31 timing fields.
The script checks the published MD5 before parsing the CSV.
[Benchmark and data dictionary](https://www.cs.cmu.edu/~keystroke/) ·
[Original CSV](https://www.cs.cmu.edu/~keystroke/DSL-StrongPasswordData.csv)

The six aggregates match the browser feature definitions. The script converts
seconds to milliseconds, uses the ten character hold intervals (`H`) for dwell
mean and population standard deviation, and uses the nine signed keyup-to-next-
keydown intervals (`UD`) for flight mean and population standard deviation.
It reconstructs downs cumulatively from `DD` and takes the maximum release
time relative to the first down. The terminal Return key and transitions into
it are excluded. The modified letter represented by `Shift.r` counts as one
character. Keystroke count is always ten and carries no predictive information
within CMU.

The first five repetitions of session 1 for each person form that person's
enrollment profile. Remaining session-1 samples are unused. Sessions 2–8 supply
probes. Label **0 (genuine)** compares a probe against its own participant's
profile. Label **1 (impostor)** compares the same recorded probe against the
next participant's profile within the same split, wrapping at the end. These
are simulated identity claims built from genuine recorded typing, without
observed takeover attempts. Each row carries six probe aggregates and six
absolute standardized deviations using the Milestone 2 floors. The deviation
columns depend on the claimed profile. Probe aggregates alone are identical
for the two claims.

Assign participants to train/validation/test before pairing. The groups contain
35/8/8 participants, with both probe and claimed identities restricted to their
own group. Held-out profiles use only their own session-1 enrollment data,
representing prior enrollment for new users. Keep identifiers, session,
repetition, source, and split out of model inputs. Fit any model-level
preprocessing using training data only.

## Synthetic contextual risk

The generator creates 200 fictional accounts with 50 attempts each. Each
account gets 40 genuine and 10 impostor labels, shuffled before generating
signals. Here label **0** means a simulated legitimate account owner and
label **1** means a simulated unauthorized claimant. Labels are scenario
inputs. Device status, IP and user-agent presence and changes, and recent
failure counts are then sampled from overlapping class-conditioned
distributions. Change flags are possible only for present signals on a
recognized device. The generator uses no production records, risk scores,
thresholds, or policy outcomes.

Train/validation/test hold 140/30/30 distinct account groups. Use only the six
context fields as predictors and exclude account, attempt, label, source,
and split metadata. Fit categorical encoding on train only. Failure counts
are simulated features, with no chronological event stream behind them.
The 20% impostor prevalence and class-specific probabilities are assumptions,
so metrics on this dataset would describe the simulation.

## Prepared dimensions

| Dataset | Rows × columns | Train genuine / impostor | Validation genuine / impostor | Test genuine / impostor |
| --- | ---: | ---: | ---: | ---: |
| CMU comparison rows | 35,700 × 19 | 12,250 / 12,250 | 2,800 / 2,800 | 2,800 / 2,800 |
| Synthetic contextual rows | 10,000 × 11 | 5,600 / 1,400 | 1,200 / 300 | 1,200 / 300 |

The local run verified that the 17,850 unique CMU probes fall within the
current API's aggregate numeric bounds. Regeneration produced byte-identical
CSV files and manifest. The verification also checked that no CMU probe or
claimed participant and no synthetic account appears in multiple splits.

## Readiness and limitations

The outputs support separate behavioral and contextual model comparisons.
CMU captures a fixed password, one controlled setup, and correct entries;
browser timing, varied passwords, devices, rejected samples, and real attacks
may behave differently. Paired rows share probes within each split, so use
participant-level uncertainty estimates when reporting experiments. CMU has
no contextual data and the synthetic dataset has no behavioral data. A joint
model or full-system assessment needs consistently labeled attempts with both
modalities. Treat both prepared class balances as experimental choices.

## Milestone 5 training and evaluation

Run from the repository root with Python 3.12. The commands below use a
dedicated Windows virtual environment. On Unix, use
`experiments/.venv/bin/python` in place of the Windows executable.

```powershell
python -m venv experiments/.venv
experiments/.venv/Scripts/python.exe -m pip install -r experiments/requirements.txt
experiments/.venv/Scripts/python.exe -B experiments/train_models.py
experiments/.venv/Scripts/python.exe -B experiments/train_models.py --output experiments/results/reproduction
experiments/.venv/Scripts/python.exe -B experiments/verify_reproduction.py experiments/results experiments/results/reproduction
experiments/.venv/Scripts/python.exe -B -m unittest discover -s experiments -p test_training.py
```

Prepare the datasets first if `experiments/data/manifest.json` is missing.
`train_models.py` accepts `--data` and `--output` for independent runs.
It checks the prepared CSVs against the manifest and checks participant and
account isolation across splits. Training itself is offline and uses seed 42
and one numerical worker. The separate baseline parity test can be run with
the existing backend virtual environment using
`.venv/Scripts/python.exe -B -m unittest discover -s experiments -p test_baselines.py`.
It supplies dummy application settings and uses an in-memory SQLite URL.

### Inputs and selection

- Behavioral models use the five nonconstant `z_*` timing deviations. Each
  is the absolute difference from the claimed participant’s enrollment mean
  divided by the larger of the enrollment sample standard deviation and the
  corresponding Milestone 2 floor. Enrollment uses five session-1 samples.
  Raw probe aggregates, the constant count and its deviation, participant
  identities, session, repetition, and dataset metadata are excluded.
- Contextual models use only the six pre-decision context fields listed above.
  Account and attempt identifiers, dataset metadata, labels, risk scores,
  and policy outcomes are excluded from predictors.
- Logistic Regression scales numeric columns, and both contextual models
  one-hot encode device status. Each candidate fits its pipeline on the
  training split. Random Forest uses the original numeric scales.
- Choose hyperparameters and the winning family by validation average
  precision. Grid order breaks exact hyperparameter ties, and Logistic
  Regression wins an exact family tie. Each model and baseline gets its own
  validation threshold that maximizes impostor F1. Ties favor the lower
  threshold, which minimizes false accepts among tied operating points.
  The selected model remains fitted on training data. Test data is scored
  after both the hyperparameters and thresholds are fixed.

### Baselines and metric conventions

The statistical baseline uses the existing rounded, capped score
`round(min(100, 25 × RMS(all six deviations)), 2)`. The contextual baseline
reproduces the existing weighted rules, including the failure-count cap.
Its existing medium-or-high (`>= 50`) and high (`>= 75`) score cutoffs
are reported separately. All three score comparisons use identical test
rows within each task. Cutoffs chosen in this experiment apply to offline
evaluation.

Label 1 means impostor. A score at or above the threshold predicts impostor.
Precision, recall, and F1 refer to this class. PR-AUC uses average precision,
the stepwise area under the precision-recall curve. Confusion matrix rows
are true classes and columns are predicted classes, ordered genuine then
impostor. FAR is the fraction of impostors predicted genuine (`FN / (FN + TP)`).
FRR is the fraction of genuine attempts predicted impostor
(`FP / (FP + TN)`). The ROC plot therefore uses FRR horizontally and
`1 − FAR` vertically.

### Outputs and limitations

`results/metrics.json` records the input hashes, class counts, package
versions, validation searches, per-model validation and test metrics,
confusion counts, and selected model names. Under each of
`results/behavioral/` and `results/contextual/`:

- `model.joblib` contains the selected fitted preprocessing and classifier.
  Load a trusted artifact with the pinned versions using `joblib.load`.
  The binaries are Git-ignored and the training command regenerates them.
- `feature_schema.json` gives the ordered inputs, class order, operating
  threshold, and artifact hash. Feed the named inputs as a pandas DataFrame.
- `confusion_matrices.png`, `roc_curves.png`, and `model_comparison.png`
  show test results for both ML families and the tuned baseline.

Two independent training runs on Windows with Python 3.12.6 and the pinned
dependencies produced byte-identical metrics, schemas, model binaries, and
figures. Each run also reloaded the selected pipelines and checked that their
test probabilities matched exactly.

| Task | Model | Validation PR-AUC | Test F1 | Test ROC-AUC | Test PR-AUC | Test FAR | Test FRR |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Behavioral | **Logistic Regression** | 0.849 | 0.794 | 0.878 | 0.862 | 0.224 | 0.179 |
| Behavioral | Random Forest | 0.848 | 0.797 | 0.865 | 0.803 | 0.181 | 0.237 |
| Behavioral | Statistical baseline | 0.640 | 0.588 | 0.528 | 0.512 | 0.307 | 0.665 |
| Contextual | Logistic Regression | 0.589 | 0.562 | 0.833 | 0.552 | 0.330 | 0.178 |
| Contextual | **Random Forest** | 0.593 | 0.562 | 0.828 | 0.540 | 0.303 | 0.196 |
| Contextual | Contextual baseline | 0.493 | 0.519 | 0.788 | 0.455 | 0.193 | 0.326 |

Bold marks the validation-selected families. The contextual Logistic
Regression scored slightly higher on held-out test average precision.
The tuned contextual baseline achieved a lower FAR than the selected model
at the cost of a higher FRR. At the existing medium-or-high cutoff on the
synthetic test set, the contextual baseline's FAR was 0.753 and FRR was 0.040.
At the existing high cutoff, its FAR was 0.987 and FRR was 0.002.

The behavioral test covers eight held-out participants and a single simulated
impostor pairing per probe. Repeated probes and shared enrollment profiles
make rows dependent. The contextual test covers 30 fictional accounts and
reflects the class-conditioned rules used to create its six features.
The reported metrics are point estimates for these splits. Estimating
uncertainty would require accounting for participant and pairing dependence
in CMU and account clustering in the contextual data. F1 and average
precision depend on class prevalence, and the validation cutoffs do not
encode the costs of real authentication decisions. Both experiments require
complete inputs and do not validate behavior for missing profiles or for
context categories absent from the training sample. These scores have not
been calibrated for production and cannot establish the performance of a
hybrid authentication system.

## Milestone 7 comparative evaluation

See the [comparison tables, ablation results and reproduction commands](ablation/README.md).
The study reports the separate held-out datasets and the controlled hybrid scenarios independently.
