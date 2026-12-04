## IntelliShield Backend

This backend is built with FastAPI and SQLAlchemy for user authentication and application data access.

### Current setup

- FastAPI application entry point in [app/main.py](app/main.py)
- SQLAlchemy database configuration and session creation in [app/database.py](app/database.py)
- User model in [app/models/user.py](app/models/user.py)
- Pydantic request/response schemas in [app/schemas/user.py](app/schemas/user.py)
- Password hashing and verification utilities in [app/security.py](app/security.py)
- Auth route module scaffold in [app/routers/auth.py](app/routers/auth.py)
- Project dependencies in [requirements.txt](requirements.txt)

### Included functionality

- Database bootstrap with SQLAlchemy declarative base
- PostgreSQL connection configuration via environment settings
- User table with fields for name, email, and hashed password
- Bcrypt-based password hashing and verification utilities
- Ready-to-fill auth route structure for registration and login flow

### Security notes

- Passwords are not stored in plain text.
- The application uses bcrypt hashing through the security helper functions.
- User authentication logic should be implemented in the auth router and reused with the database session dependency.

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
