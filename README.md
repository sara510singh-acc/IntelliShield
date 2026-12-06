# IntelliShield

IntelliShield is a risk-adaptive authentication platform that combines credential verification, device intelligence, contextual risk assessment and behavioral biometrics to protect user accounts.

## Technology Stack

- **Frontend:** React, Vite
- **Backend:** FastAPI, SQLAlchemy, Pydantic
- **Database:** PostgreSQL (Supabase)
- **Security:** bcrypt, JWT, TOTP and Fernet encryption
- **Planned machine learning:** Logistic Regression and Random Forest using scikit-learn

## Current Features

- User registration, login and protected dashboard.
- Secure password hashing and JWT-based authentication.
- Device recognition, IP and browser context, and recent failed-attempt tracking.
- Authentication audit logging and database migrations.
- Behavioral biometric enrollment using 5–10 typing samples, with statistical anomaly scoring.
- Keystroke timing aggregation without storing raw key identities.
- Risk-adaptive TOTP multi-factor authentication (MFA), including existing-account enrollment without re-registration.
- Time-limited, single-use MFA challenges, OTP replay prevention and remembered-device trust after successful MFA.

## Authentication Workflow

1. Verify the submitted credentials.
2. Assess contextual risk using device, network, browser and failed-attempt information.
3. Calculate behavioral anomaly scores when an enrolled profile and typing sample are available.
4. Apply the contextual risk policy.
5. Issue a JWT only after the required authentication checks succeed.

| Risk score | Risk level | Decision |
| --- | --- | --- |
| 0–49 | Low | Allow login |
| 50–74 | Medium | Require MFA; deny if not enrolled |
| 75–100 | High | Deny login |

Behavioral anomaly scoring currently operates in observation mode and does not alter access decisions. Existing users can enroll in MFA from an allowed session.

## Dataset Preparation

Two separate datasets have been prepared for machine learning experiments.

| Dataset | Rows × columns | Training | Validation | Testing |
| --- | --- | --- | --- | --- |
| CMU behavioral comparisons | 35,700 × 19 | 24,500 | 5,600 | 5,600 |
| Synthetic contextual attempts | 10,000 × 11 | 7,000 | 1,500 | 1,500 |

### Behavioral Dataset

The [CMU Keystroke Dynamics benchmark](https://www.cs.cmu.edu/~keystroke/) contains real human typing measurements. The prepared dataset contains 17,850 genuine and 17,850 impostor comparisons derived from 17,850 unique probes.

The six behavioral aggregates are mean dwell time, dwell-time standard deviation, mean flight time, flight-time standard deviation, total typing duration and keystroke count.

### Contextual Dataset

The synthetic dataset contains 8,000 genuine and 2,000 impostor attempts. Its six contextual features represent device status, IP presence and changes, user-agent presence and changes, and recent failed attempts.

Dataset preparation verification reported a matching publisher checksum, byte-identical regeneration and participant/account-disjoint splits.

To reproduce the datasets from the repository root, once the preparation code is available:

```powershell
python -B experiments/prepare_datasets.py
```

Generated CSVs and the manifest are Git-ignored under `experiments/data/`. See `experiments/README.md` for experimental methods and limitations.

## Project Structure

```text
IntelliShield/
├── README.md
├── team_setup.md
├── backend/
│   ├── README.md
│   ├── requirements.txt
│   └── app/
│       ├── config.py
│       ├── database.py
│       ├── main.py
│       ├── security.py
│       ├── models/
│       ├── routers/
│       └── schemas/
├── frontend/
│   ├── README.md
│   ├── package.json
│   └── src/
├── experiments/             # Dataset preparation and ML experiments
└── docs/
    └── docs.md
```

## Local Setup

Configure the backend environment with:

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | PostgreSQL connection string |
| `SECRET_KEY` | JWT signing key, at least 32 characters |
| `MFA_ENCRYPTION_KEY` | Stable, valid Fernet key for TOTP secret encryption |

Keep secrets outside version control. Apply the appropriate database migrations in order. Do not reapply the fresh-database baseline to an existing database.

### Backend

From the repository root, with the Python virtual environment activated:

```powershell
cd backend
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

API documentation: http://127.0.0.1:8000/docs

### Frontend

In a separate terminal, from the repository root:

```powershell
cd frontend
npm install
npm run dev
```

Frontend: http://localhost:5173

## Development Progress

| Milestone | Status |
| --- | --- |
| M1 — Authentication, contextual risk and audit logging | Completed |
| M2 — Behavioral biometrics | Completed |
| M3 — Adaptive TOTP MFA | Completed and pushed |
| M4 — Dataset preparation | Prepared and verified locally |
| M5 — ML training and evaluation | Pending verification |
| M6 — Hybrid risk engine | Planned |
| M7 — Ablation study and security analytics | Planned |
| M8 — Final documentation | Planned |

## Testing and Verification

Milestone 3 verification reported 15 passing backend tests and 7 passing frontend tests, successful frontend lint and build checks, and successful disposable PostgreSQL tests covering existing-account enrollment, adaptive MFA, challenge consumption, OTP replay prevention and remembered-device trust.

Verified checkpoint: `92936752d6e4a6a1a73ec730e61257b595ffdb67` on `intelligence-development`.

## Research Limitations

- CMU uses a fixed password and constant keystroke count; generalization to different passwords requires further evaluation.
- Synthetic contextual data cannot establish real-world attack detection accuracy.
- Behavioral and contextual datasets are independently labeled and cannot simply be merged to train a joint model.
- Behavioral profiles are provisional; production-grade biometric accuracy has not been established.
- Secure account recovery and additional production hardening remain future work.

## Roadmap

Train and compare separate Logistic Regression and Random Forest models, evaluate against existing baselines using held-out data, integrate model outputs into a hybrid risk engine, conduct ablation experiments and extend the security analytics dashboard.
