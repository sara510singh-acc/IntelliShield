# Milestone 6 hybrid risk

Install `backend/requirements.txt` with Python 3.12 and restart the API. FastAPI
loads the two packaged Milestone 5 pipelines in `backend/app/ml_artifacts/` once
per worker. Before deserialization it checks the artifact bytes against a
code-pinned SHA-256 and checks the matching feature schema, model name,
class order, cutoff, and scikit-learn version. It then checks the fitted
pipeline and runs smoke inference. Each invalid or missing model falls back
independently, with a startup warning. The packaged copies correspond to
[the verified experiment results](../experiments/results/metrics.json).

The contextual rules score `C` is the policy floor. Let `S` be the existing
statistical behavioral score on its 0–100 scale, `B` the behavioral Logistic
Regression class-1 score, and `X` the contextual Random Forest class-1 score.
The additive policy is

```text
final = min(100, C + floor(wS * S / 100 + 0.5)
                   + wB * I(B >= 0.5999284352724872)
                   + wX * I(X >= 0.2604105314482113))
```

`I` is one if its condition is true and zero otherwise. An unavailable input
or failed model contributes zero points. The following settings accept
integers from 0 to 100 and apply after restarting the API.

| Environment variable | Formula weight | Default |
| --- | --- | ---: |
| `RISK_STATISTICAL_MAX_POINTS` | `wS` | 25 |
| `RISK_BEHAVIORAL_ML_POINTS` | `wB` | 15 |
| `RISK_CONTEXTUAL_ML_POINTS` | `wX` | 10 |

Set a weight to zero to omit that component's points. All three at zero
reproduce the contextual decision. Final scores of 0–49 allow, 50–74 require
MFA, and 75–100 deny. The two model cutoffs retain their full validation
precision. The learned scores are uncalibrated classifier outputs. They
are used only as threshold flags for adding points. A provisional profile
can add risk and provides no authentication assurance.

Behavioral inference uses the five unrounded absolute timing deviations
from the enrolled mean and the same standard-deviation floors as training. The
statistical score still uses all six deviations, including keystroke count.
A missing sample or unusable profile omits both behavioral contributions.
Contextual inference uses the four known device categories, four presence
and change flags encoded as integers, and recent failed attempts clipped to
the training maximum of five. The contextual rules consume the original
context. Unknown categories or missing failure history omit contextual ML.
The rule assessment and any available components still apply during
fallback. A medium decision requires a valid TOTP challenge before issuing
a JWT. A denied request receives neither a JWT nor a challenge.

For password-verified, scorable requests, `auth_events.context.hybrid_risk`
records the rules and statistical scores, model artifact versions, raw
classifier scores, cutoffs, component status and points, configured
weights, and final decision. The existing fields record the final risk and
decision reason codes. A successful MFA verification retains the challenge's
original risk snapshot. New audit records omit individual typing features
and deviations. This milestone uses the existing JSON audit and challenge
columns and requires no migration.

The default fusion weights are heuristics. In the controlled test fixture
with contextual rules at 20 and both ML flags set, the full score is 70.
Removing the statistical, behavioral ML, or contextual ML contribution alone
yields 45, 55, or 60 respectively. Disabling all three returns 20.
CMU covers fixed-password typing
and simulated impostor claims, and the contextual model was trained on
synthetic accounts. Model output can shift on live browser and account
traffic. Measuring joint detection and false-rejection rates requires labeled
attempts with both modalities. The isolated SQLite suite exercises
escalation, missing and invalid signals, artifact rejection, MFA completion,
and the contextual floor. Run it from `backend/` using
`python -B -m unittest discover -s tests -v`.
