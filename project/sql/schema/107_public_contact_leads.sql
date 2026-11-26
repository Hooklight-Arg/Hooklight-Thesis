SELECT pg_advisory_xact_lock(681102);

CREATE TABLE public_contact_leads (
    id uuid PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT now(),
    name text NOT NULL CHECK (length(name) BETWEEN 2 AND 100),
    email text NOT NULL CHECK (length(email) <= 254),
    need text NOT NULL CHECK (need IN ('plus', 'pro', 'verify', 'guard', 'academy',
        'simulator', 'partner', 'partner_referred', 'partner_reseller', 'privacy', 'other')),
    pro_size integer CHECK (pro_size IS NULL OR (pro_size BETWEEN 1 AND 1000000 AND need = 'pro')),
    message text NOT NULL CHECK (length(message) BETWEEN 10 AND 2000),
    privacy_accepted boolean NOT NULL CHECK (privacy_accepted),
    delivery_status text NOT NULL DEFAULT 'pending' CHECK (delivery_status IN ('pending', 'sent', 'failed')),
    delivered_at timestamptz,
    CHECK ((delivery_status = 'sent') = (delivered_at IS NOT NULL))
);

CREATE INDEX public_contact_leads_created_at_idx ON public_contact_leads (created_at DESC);
REVOKE ALL ON public_contact_leads FROM PUBLIC;
COMMENT ON TABLE public_contact_leads IS 'Consultas públicas con consentimiento y estado de entrega; sin IP ni credenciales.';
