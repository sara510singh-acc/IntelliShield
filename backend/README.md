## IntelliShield Backend

This backend is built with FastAPI and SQLAlchemy for user authentication and application data access.

### Database setup and Milestone 1 verification

The application expects an existing schema. Configure `DATABASE_URL` and a
random `SECRET_KEY` of at least 32 characters through the backend environment
or its local `.env` before starting the API.

Apply the tracked SQL from the `backend` directory. Run each script once.
Use PostgreSQL connection settings for a disposable database through libpq
environment variables or a configured service. Obtain explicit approval
before applying any script to live Supabase.

```powershell
# Fresh database only
psql -X -v ON_ERROR_STOP=1 -f migrations/000_baseline.sql
# Fresh and existing databases with users and user_devices tables
psql -X -v ON_ERROR_STOP=1 -f migrations/001_auth_events.sql
python -m uvicorn app.main:app
```

The audit migration leaves existing tables and RLS policies intact. The
new table has RLS enabled without public policies. Use the table owner or a
backend database role with the required grants and RLS access.

Install test dependencies and run the isolated suite from `backend`.

```powershell
python -m pip install -r requirements-test.txt
python -m unittest discover -s tests -v
```

For a manual check, use the frontend or `http://127.0.0.1:8000/docs` against
the disposable database. Register and sign in to a test account, call
`GET /auth/me` with its bearer token, and submit an incorrect password for
both that account and a nonexistent address. Inspect the committed rows as
the database owner.

To verify both rejection decisions, first sign in with a device ID and a
known User-Agent so the test device is recorded. Send two incorrect
passwords for that account, then use the correct password with a new
device ID and the original User-Agent. Expect HTTP 403 and an
`mfa_required` row with a score of 50. Send one more incorrect password,
then use the correct password with the original device ID and a different
User-Agent. With the same client IP and all three failures inside the
15-minute window, expect HTTP 403 and a `blocked` row with a score of 75.

```sql
SELECT outcome, user_id, context, risk_score, risk_level, reason_codes, created_at
FROM public.auth_events ORDER BY id DESC LIMIT 20;
```

Successful credential checks receive a contextual score. Failed credentials
are logged with a null score and the same HTTP 401 response for known and
unknown accounts. The policy adds 15 points per known-account credential
failure in the last 15 minutes, capped at 45 points. Scores below 50 permit
access, 50–74 require MFA, and scores of 75 or more deny access. MFA-required
responses use HTTP 403 until the TOTP milestone supplies a verification flow.

### Recorded Milestone 1 verification

The project team reported a successful login with a risk score of **20**,
followed by **three failed credential attempts** and an MFA-required login
with a risk score of **60**. The failed credential attempts were separate
audit events. The MFA-required outcome returned HTTP 403.

### Milestone 2 typing profiles

On a disposable database with Milestone 1 applied, run
`psql -X -v ON_ERROR_STOP=1 -f migrations/002_behavioral_biometrics.sql`
from `backend/`. This adds two RLS-enabled tables and leaves existing tables
and policies intact. The authenticated `GET /auth/behavior/enrollment` returns
enrollment status. `POST /auth/behavior/enrollment` accepts a single batch of
5–10 valid samples and creates a provisional profile in one transaction.

For a manual check, start FastAPI with `python -m uvicorn app.main:app` and
Vite with `npm run dev` from `frontend/`. Sign in, collect five samples in
**Typing profile**, and save. Sign out and type the password to sign in
again, once naturally and once with deliberate pauses. Check that the
dashboard shows a comparison while contextual risk still controls access.
Sign out and paste the same password. Authentication should still work
with an unavailable typing score. The login JSON includes a reason code,
per-feature deviations when scored, and enrollment status.

```sql
SELECT outcome, risk_score, context->'behavior' AS behavior
FROM public.auth_events
WHERE context ? 'behavior'
ORDER BY id DESC LIMIT 10;
```

#### Feature and score definitions

- Dwell is keyup time minus that key's keydown time. Flight is the next
  keydown minus the preceding key's keyup in keydown order. Overlapping
  keys can yield negative flight times.
- Each sample includes the mean and population standard deviation of
  dwell and flight intervals, total duration from the first keydown to the
  last keyup, and the number of keystrokes. The browser uses
  `performance.now()` in milliseconds and requires 8–72 paired keystrokes.
- The profile stores the mean `μᵢ` and sample standard deviation `sᵢ`
  of each feature over the enrollment batch. For a login aggregate `xᵢ`,
  the deviation is `zᵢ = |xᵢ − μᵢ| / max(sᵢ, floorᵢ)`. Floors are 15 ms
  for each dwell feature, 25 ms for each flight feature, 150 ms for
  duration, and one keystroke for count.
- The descriptive anomaly score is
  `min(100, 25 × sqrt(sum(zᵢ²) / 6))`. It reaches 100 at four RMS
  standardized deviations. Missing samples or profiles yield a null
  score. These constants are heuristic and require experimental calibration.

Enrollment uses the same typing task as sign-in. The enrollment field sends
aggregates only and cannot verify that the typed text matches the password.
Paste, detected autofill or replacements, held-key repeats, composition, and
incomplete timing sequences are omitted. Some password managers or virtual
keyboards do not emit usable events. Timing varies across devices and
sessions, and aggregate features can be spoofed. Profile status remains
provisional pending MFA-backed verification, with no automatic updates or
replacement flow in this milestone.

Enrollment samples live in `behavioral_samples`. Login comparison features
and results live under `auth_events.context.behavior` after password
verification. A successful password check alone is insufficient to label
an evaluation sample as genuine. Keep enrollment data out of the evaluation
set and use separately collected and labeled attempts for experiments.

#### Live verification results

The project team reported these live observations from a provisional profile
created with five valid enrollment samples.

| Login observation | Behavioral anomaly score |
| --- | --- |
| Normal typing | 13.84 |
| Abnormal typing | 100 |
| Missing timing sample | Unavailable (null) |

These observations verify the enrollment and scoring flow. They do not
establish detection accuracy.

### Current setup

- FastAPI application entry point in [app/main.py](app/main.py)
- SQLAlchemy database configuration and session creation in [app/database.py](app/database.py)
- User model in [app/models/user.py](app/models/user.py)
- Pydantic request/response schemas in [app/schemas/user.py](app/schemas/user.py)
- Password hashing and verification utilities in [app/security.py](app/security.py)
- Registration, login, and profile routes in [app/routers/auth.py](app/routers/auth.py)
- Project dependencies in [requirements.txt](requirements.txt)

### Included functionality

- Database bootstrap with SQLAlchemy declarative base
- PostgreSQL connection configuration via environment settings
- User table with fields for name, email, and hashed password
- Bcrypt-based password hashing and verification utilities
- Persistent audit records and contextual login decisions

### Security notes

- Passwords are not stored in plain text.
- The application uses bcrypt hashing through the security helper functions.

### Project structure

- app/
  - main.py
  - database.py
  - config.py
  - security.py
  - models/
    - user.py
  - schemas/
    - user.py
  - routers/
    - auth.py

### Dependency status

- FastAPI
- SQLAlchemy
- Pydantic + settings
- PostgreSQL driver
- bcrypt


## Proposed risk scoring rules


-Risk factor	Risk points
-Missing device identifier	+40
-New device	+30
-Recognized but unverified device	+15
-Previously verified device	+0
-Changed IP address	+15
-Changed user agent	+20
-Missing user agent	+10
-Missing IP address	+15


We'll retain our existing thresholds:


<img width="1062" height="335" alt="image" src="https://github.com/user-attachments/assets/a8abc5cb-6230-4a64-bb30-e85a4aca2689" />
