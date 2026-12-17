-- Z-Brain 011: knowledge debt + gap interviews (capabilities 12, 13)

CREATE TABLE IF NOT EXISTS public.knowledge_gaps (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    title           text NOT NULL CHECK (length(btrim(title)) BETWEEN 1 AND 300),
    description     text,
    topic_id        uuid REFERENCES public.topics (id) ON DELETE SET NULL,
    status          public.work_item_status NOT NULL DEFAULT 'open',
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.knowledge_debt_items (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id              uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    debt_type           public.debt_type NOT NULL,
    title               text NOT NULL,
    details             text,
    severity            public.contradiction_severity NOT NULL DEFAULT 'medium',
    status              public.work_item_status NOT NULL DEFAULT 'open',
    claim_id            uuid REFERENCES public.claims (id) ON DELETE SET NULL,
    contradiction_id    uuid REFERENCES public.contradictions (id) ON DELETE SET NULL,
    document_id         uuid REFERENCES public.documents (id) ON DELETE SET NULL,
    gap_id              uuid REFERENCES public.knowledge_gaps (id) ON DELETE SET NULL,
    detected_at         timestamptz NOT NULL DEFAULT now(),
    resolved_at         timestamptz
);

CREATE TABLE IF NOT EXISTS public.gap_interviews (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id              uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    gap_id              uuid REFERENCES public.knowledge_gaps (id) ON DELETE SET NULL,
    title               text NOT NULL,
    status              public.interview_status NOT NULL DEFAULT 'draft',
    interviewee_id      uuid REFERENCES public.profiles (id),
    interviewer_id      uuid REFERENCES public.profiles (id),
    scheduled_at        timestamptz,
    completed_at        timestamptz,
    created_at          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.interview_questions (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    interview_id    uuid NOT NULL REFERENCES public.gap_interviews (id) ON DELETE CASCADE,
    gap_id          uuid REFERENCES public.knowledge_gaps (id) ON DELETE SET NULL,
    prompt          text NOT NULL CHECK (length(btrim(prompt)) > 0),
    sort_order      integer NOT NULL DEFAULT 0,
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.interview_responses (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    question_id     uuid NOT NULL REFERENCES public.interview_questions (id) ON DELETE CASCADE,
    answer_text     text NOT NULL,
    captured_claim_id uuid REFERENCES public.claims (id) ON DELETE SET NULL,
    responder_id    uuid REFERENCES public.profiles (id),
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS knowledge_debt_org_status_idx
    ON public.knowledge_debt_items (org_id, status, debt_type);
CREATE INDEX IF NOT EXISTS gap_interviews_org_status_idx
    ON public.gap_interviews (org_id, status);
CREATE INDEX IF NOT EXISTS interview_questions_interview_idx
    ON public.interview_questions (interview_id, sort_order);
