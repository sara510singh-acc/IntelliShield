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
