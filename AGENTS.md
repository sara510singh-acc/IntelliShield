# IntelliShield — Project Instructions

## Project objective

Build an academically defensible B.Tech CSE final-year project that implements intelligent, explainable, risk-adaptive authentication using contextual signals, behavioral biometrics, and machine learning.

## Architecture

- Use the existing React/Vite frontend, FastAPI backend, SQLAlchemy ORM, and Supabase PostgreSQL database. Preserve bcrypt password hashing and JWT access-token authentication.
- Keep HTTP orchestration in `backend/app/routers/`, API contracts in `backend/app/schemas/`, persistence models in `backend/app/models/`, and authentication intelligence in `backend/app/services/`. Use `backend/app/security.py` for password and token primitives.
- Build on the existing registration, login, protected profile and dashboard, device recognition, and contextual risk scoring. Use `backend/app/routers/auth.py` and `backend/app/services/risk_engine.py` as the integration points for authentication event logging and adaptive decisions.
- Extend the existing login and dashboard screens in `frontend/src/` for keystroke timing, TOTP step-up, and explainable security analytics. Implement statistical keystroke profiling, scikit-learn risk prediction, and TOTP-based adaptive MFA within the existing stack.

## Development principles

- Work on the `intelligence-development` branch. Commit or push only with explicit approval.
- Inspect relevant code and its callers before editing. Preserve working behavior and existing data except where the milestone explicitly changes them.
- Prefer focused, modular implementations that reuse existing application boundaries. Avoid unnecessary architecture rewrites.
- Implement and verify one milestone at a time.

## Security requirements

- Keep environment secrets out of source control, tool output, and reports. Require an explicitly configured JWT signing key and remove any source-code fallback when implementing this requirement.
- Keep passwords, tokens, OTPs, and MFA secrets out of logs and analytics. Collect numerical keystroke timings without retaining key identities or typed content.
- Use tracked, non-destructive migrations for schema changes. Preserve existing user records and row-level security (RLS). Obtain explicit approval before executing any migration against the live database.
- Issue an access token only after all required authentication steps succeed, including MFA when required. Use expiring, single-use MFA challenges.
- Treat client-supplied device identifiers and behavioral features as untrusted signals. Validate input and define behavior for missing or unusable signals and for users without enough profile history.
- Require verified enrollment before trusting a device or using a behavioral profile as a trusted signal. Record authentication outcomes and reason codes with enough context to explain decisions.

## Academic requirements

- Collect genuine numerical keystroke features such as key dwell time and inter-key latency. Implement user-specific behavioral anomaly detection with a documented enrollment baseline and score.
- Compare Logistic Regression and Random Forest using reproducible experiments. Record dataset provenance, feature definitions, split strategy, seeds, and metrics. Clearly distinguish public, controlled, and synthetic datasets and report only measured results.
- Prevent train/test leakage. Split by participant or session as appropriate to the evaluation question, fit preprocessing on training data only, and keep evaluation samples out of enrollment profiles used to score them.
- Define hybrid risk mathematically. Document component scores, normalization, weights, thresholds, and fallback behavior. Retain component scores and reason codes for explainable decisions.
- Evaluate individual intelligence components through an ablation study using consistent splits and metrics. Document limitations and avoid unsupported production-security claims.

## Testing requirements

- Add automated unit and integration tests as milestones land. Preserve coverage of registration, login, and JWT verification.
- Verify allow, MFA challenge, and deny outcomes, including access-token issuance after successful MFA.
- Test missing inputs, invalid credentials, and expired or reused challenges. Use an isolated test database for tests that write data.
- Report which commands actually ran and their outcomes. Claim a test passed only if it was executed successfully.

## Milestone reporting

After each implementation milestone, report:

- Files created or modified
- Architectural decisions
- Database migrations required and whether they were executed
- Actual test results and any checks skipped
- Manual verification commands
- Known limitations and remaining work
