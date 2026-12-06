BEGIN;

CREATE TABLE public.mfa_enrollments (
    user_id integer PRIMARY KEY REFERENCES public.users (id) ON DELETE CASCADE,
    secret_ciphertext text NOT NULL,
    expires_at bigint NOT NULL,
    confirmed_at bigint,
    last_used_step bigint,
    failed_attempts integer NOT NULL DEFAULT 0,
    failures_until bigint NOT NULL DEFAULT 0
);

CREATE TABLE public.auth_challenges (
    token_digest varchar(64) PRIMARY KEY,
    user_id integer NOT NULL REFERENCES public.users (id) ON DELETE CASCADE,
    expires_at bigint NOT NULL,
    consumed_at bigint,
    attempts integer NOT NULL DEFAULT 0,
    device_id varchar(255),
    user_agent text,
    ip_address varchar(45),
    risk_score integer NOT NULL,
    context jsonb NOT NULL,
    CONSTRAINT ck_auth_challenges_attempts CHECK (attempts BETWEEN 0 AND 5),
    CONSTRAINT ck_auth_challenges_risk_score CHECK (risk_score BETWEEN 50 AND 74)
);
CREATE INDEX ix_auth_challenges_user_id ON public.auth_challenges (user_id);
CREATE INDEX ix_auth_challenges_expires_at ON public.auth_challenges (expires_at);

ALTER TABLE public.user_devices ADD COLUMN trust_token_digest varchar(64);
ALTER TABLE public.mfa_enrollments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.auth_challenges ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.mfa_enrollments, public.auth_challenges FROM PUBLIC;

COMMIT;
