-- Private, unsigned intake drafts. No organization, consent or campaign is created.
CREATE TABLE IF NOT EXISTS intake_draft_keys (
 id boolean PRIMARY KEY DEFAULT true CHECK(id), secret bytea NOT NULL CHECK(octet_length(secret)=32)
);
-- Two cryptographically random UUIDs provide 244 random bits without pgcrypto.
INSERT INTO intake_draft_keys(id,secret)
 VALUES(true,decode(replace(gen_random_uuid()::text||gen_random_uuid()::text,'-',''),'hex')) ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS intake_drafts (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 organization_key text NOT NULL CHECK(length(organization_key) BETWEEN 1 AND 200),
 responsible_email text NOT NULL CHECK(length(responsible_email) BETWEEN 3 AND 254),
 snapshot jsonb NOT NULL CHECK(jsonb_typeof(snapshot)='object' AND octet_length(snapshot::text)<=3000000),
 version integer NOT NULL DEFAULT 1 CHECK(version>0),
 created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
 expires_at timestamptz NOT NULL DEFAULT now()+interval '14 days',
 last_email_at timestamptz, email_state text CHECK(email_state IN ('sending','sent','uncertain','unavailable')),
 UNIQUE(organization_key,responsible_email)
);
CREATE INDEX IF NOT EXISTS intake_drafts_expiry ON intake_drafts(expires_at);
ALTER TABLE intake_drafts ENABLE ROW LEVEL SECURITY;
ALTER TABLE intake_drafts FORCE ROW LEVEL SECURITY;
ALTER TABLE intake_draft_keys ENABLE ROW LEVEL SECURITY;
ALTER TABLE intake_draft_keys FORCE ROW LEVEL SECURITY;
REVOKE ALL ON intake_drafts,intake_draft_keys FROM PUBLIC,hooklight_rls_runtime;
CREATE OR REPLACE FUNCTION hooklight_delete_submitted_draft(request_id uuid) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
 DELETE FROM public.intake_drafts d USING public.institutional_requests r
 WHERE r.id=request_id
 AND d.organization_key=lower(regexp_replace(trim(r.payload->>'organization_name'),'\s+',' ','g'))
 AND d.responsible_email=lower(trim(r.payload->>'contact_email'));
$$;
REVOKE ALL ON FUNCTION hooklight_delete_submitted_draft(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_delete_submitted_draft(uuid) TO hooklight_rls_runtime;
