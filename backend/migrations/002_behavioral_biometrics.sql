BEGIN;

CREATE TABLE public.behavioral_profiles (
    user_id integer PRIMARY KEY REFERENCES public.users (id) ON DELETE CASCADE,
    sample_count integer NOT NULL,
    feature_means jsonb NOT NULL,
    feature_stds jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_behavioral_profiles_sample_count CHECK (sample_count BETWEEN 5 AND 10)
);

CREATE TABLE public.behavioral_samples (
    user_id integer NOT NULL REFERENCES public.behavioral_profiles (user_id) ON DELETE CASCADE,
    sample_number integer NOT NULL,
    features jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, sample_number),
    CONSTRAINT ck_behavioral_samples_number CHECK (sample_number BETWEEN 1 AND 10)
);

ALTER TABLE public.behavioral_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.behavioral_samples ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.behavioral_profiles, public.behavioral_samples FROM PUBLIC;

COMMIT;
