# IntelliShield — Backend

The IntelliShield backend provides secure, risk-adaptive authentication through a REST API. It combines credential verification, device intelligence, contextual risk assessment, behavioral biometrics and adaptive multi-factor authentication.

## Technology Stack

| Technology | Purpose |
| --- | --- |
| FastAPI | REST API framework |
| SQLAlchemy | Database models and persistence |
| PostgreSQL (Supabase) | Persistent storage |
| Pydantic | Request and response validation |
| bcrypt | Password hashing and verification |
| PyJWT | JWT-based authentication |
| PyOTP | Time-based one-time passwords (TOTP) |
| Fernet | Encryption of authenticator secrets |

## Architecture

```text
React frontend
      |
FastAPI authentication routes
      |
Credential verification
      |
Hybrid risk assessment
      |
Allow / Require MFA / Deny
      |
JWT issuance after required checks
      |
Protected API access
```

SQLAlchemy manages persistence for accounts, devices, behavioral profiles, MFA enrollment, challenges and authentication events.

### Core modules

| Module | Responsibility |
| --- | --- |
| `app/main.py` | Application initialization |
| `app/config.py` | Environment configuration |
| `app/database.py` | Database connectivity and sessions |
| `app/security.py` | Credential and token security utilities |
| `app/models/` | SQLAlchemy database models |
| `app/schemas/` | Pydantic validation schemas |
| `app/routers/auth.py` | Authentication routes |
| `app/services/` | Authentication-related business logic |
| `tests/` | Automated backend tests |

## Local Setup

From the repository root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
cd backend
python -m pip install -r requirements.txt
```

If a virtual environment already exists, activate it instead of creating another one.

### Environment configuration

Create or update `backend/.env` with your own values:

```dotenv
DATABASE_URL=<your-postgresql-connection-string>
SECRET_KEY=<your-jwt-signing-key>
MFA_ENCRYPTION_KEY=<your-fernet-key>
```

Generate a JWT signing key (at least 32 characters):

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Generate a Fernet encryption key:

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Never commit `.env` or expose credentials. Preserve the MFA encryption key across restarts; replacing it without a migration can make existing authenticator secrets unreadable.

### Database migrations

Apply the SQL migrations in order using the configured PostgreSQL database. Back up existing data before applying schema changes.

| Migration | Purpose |
| --- | --- |
| `000_baseline.sql` | Initial schema for fresh databases only |
| `001_auth_events.sql` | Authentication audit events |
| `002_behavioral_biometrics.sql` | Behavioral profiles and samples |
| `003_totp_mfa.sql` | MFA enrollments, challenges and device trust token digest |

Do not reapply the baseline to an existing database or rerun already applied migrations blindly. Supabase is used as PostgreSQL storage, not as the authentication provider.

### Start the API

From `backend/` with the virtual environment active:

```powershell
python -m uvicorn app.main:app --reload
```

- API: http://127.0.0.1:8000
- Swagger UI: http://127.0.0.1:8000/docs
- OpenAPI schema: http://127.0.0.1:8000/openapi.json

## Authentication API

| Method | Endpoint | Purpose |
| --- | --- | --- |
| POST | `/auth/register` | Register an account |
| POST | `/auth/login` | Verify credentials and assess risk |
| GET | `/auth/me` | Retrieve the authenticated user's information |

Additional behavioral enrollment and MFA setup, confirmation and verification routes are available through Swagger UI. Consult the generated OpenAPI schema for their exact paths and payloads.

## Security analytics

`GET /auth/analytics` requires the same bearer token as `GET /auth/me`.
It scopes both queries to that authenticated user. The response contains
all-time event counts and risk-level totals, plus the latest 20 events in
descending timestamp and ID order. Counts represent audit rows, including
authenticator setup and verification events. A sign-in may generate multiple
rows. The dashboard charts recent scores in chronological order.

The endpoint returns allowlisted explanations and numeric component scores
and points. Older events and unavailable signals may have null values.
Unassigned events are excluded. Responses are marked `Cache-Control: no-store`.
The dashboard refreshes on demand and uses the existing
`GET /auth/behavior/enrollment` and `GET /auth/mfa/status` endpoints for
enrollment. No database migration is required.

## Hybrid Risk Assessment

The backend assesses device recognition and trust, IP address and browser information, changes in context and recent failed credential attempts.

| Score | Risk level | Decision |
| --- | --- | --- |
| 0–49 | Low | Allow login |
| 50–74 | Medium | Require MFA; deny if not enrolled |
| 75–100 | High | Deny login |

The contextual rules score sets the minimum risk. Statistical behavioral scoring and the two ML models can add points. A recognized device identifier alone does not establish trust. See the [hybrid risk policy](../docs/hybrid-risk.md) for the formula, configuration, startup checks and audit fields.

## Behavioral Biometrics

Authenticated users can enroll a provisional profile using 5–10 typing samples. The frontend captures timing aggregates rather than raw key identities.

| Feature | Description |
| --- | --- |
| `dwell_mean_ms` | Average key-hold duration |
| `dwell_std_ms` | Variation in key-hold duration |
| `flight_mean_ms` | Average interval between keystrokes (release to next press) |
| `flight_std_ms` | Variation in flight time |
| `duration_ms` | Total typing duration |
| `keystroke_count` | Number of recorded keystrokes |

The statistical scorer compares submitted features against enrollment means and standard deviations, using minimum deviation floors. It aggregates normalized deviations into a bounded 0–100 anomaly score. Missing profiles or samples produce an unavailable result rather than a fabricated score. Ordinary logins do not automatically update enrollment profiles.

## Adaptive MFA

- Existing users can enroll from an allowed session without re-registering.
- TOTP secrets are encrypted at rest using Fernet.
- Medium-risk logins require a confirmed authenticator enrollment.
- Challenges expire after five minutes and allow at most five verification attempts.
- Challenges are consumed atomically; previously used OTPs are rejected.
- No JWT is issued for a medium-risk login until successful MFA verification.
- Remembered-device trust requires a token issued after successful MFA.

High-risk logins remain blocked. Secure recovery for users unable to obtain an allowed session is not yet implemented.

## Database Entities

| Table | Purpose |
| --- | --- |
| `users` | Account details and password hashes |
| `user_devices` | Device history and trust information |
| `auth_events` | Authentication outcomes, risk scores and reason codes |
| `behavioral_profiles` | Enrollment statistics |
| `behavioral_samples` | Enrollment feature aggregates |
| `mfa_enrollments` | Encrypted TOTP secrets and verification state |
| `auth_challenges` | Temporary MFA challenge state |

Authentication audit records support security analysis without storing plaintext passwords or authenticator secrets. Database migrations enable row-level security on sensitive tables; backend database privileges must still be managed carefully.

## Testing

From `backend/`, install the test dependencies and run the suite. It creates its own isolated SQLite database:

```powershell
python -m pip install -r requirements-test.txt
python -B -m unittest discover -s tests -v
```

Do not point destructive test fixtures at the live database.

Milestone 3 verification reported 15 passing backend tests and successful disposable PostgreSQL checks covering existing-account MFA enrollment, risk-based decisions, concurrent challenge consumption, OTP replay prevention, remembered-device trust and audit logging. A test-client deprecation warning remains non-blocking.

Verified checkpoint: `92936752d6e4a6a1a73ec730e61257b595ffdb67` on `intelligence-development`.

## Machine Learning Experiments

Milestone 4 prepared 35,700 CMU behavioral comparisons and 10,000 synthetic contextual attempts with separate training, validation and testing splits. [Milestone 5](../experiments/README.md) compared the ML families on held-out splits and selected behavioral Logistic Regression and contextual Random Forest by validation average precision.

Milestone 6 packages the selected models and verifies inference, component contributions, and MFA outcomes with 22 isolated backend tests.

## Known Limitations

- Behavioral profiles are provisional and can only add risk.
- The CMU benchmark uses a fixed password; synthetic contextual results do not establish real-world detection accuracy.
- Secure account recovery, MFA key rotation and expired-challenge cleanup remain future work.
- Device identifiers and client-provided timing features are not independently trustworthy identity proofs.
- Further production security and performance validation is required.
