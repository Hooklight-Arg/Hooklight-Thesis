BEGIN;

-- Commercial attribution never grants access to a client's operational data.
CREATE TABLE partner_commercial_profiles (
    organization_id uuid PRIMARY KEY REFERENCES organizations(id) ON DELETE CASCADE,
    partner_type text CHECK (partner_type IN ('referred','reseller')),
    commission_percent integer GENERATED ALWAYS AS
        (CASE partner_type WHEN 'referred' THEN 30 WHEN 'reseller' THEN 50 END) STORED,
    pays_console boolean GENERATED ALWAYS AS
        (CASE WHEN partner_type IS NULL THEN NULL ELSE partner_type='reseller' END) STORED,
    console_monthly_usd numeric(10,2) GENERATED ALWAYS AS
        (CASE partner_type WHEN 'referred' THEN 0 WHEN 'reseller' THEN 19 END) STORED,
    referral_code text NOT NULL UNIQUE DEFAULT ('HL-' || upper(substr(replace(gen_random_uuid()::text,'-',''),1,20)))
        CHECK (referral_code ~ '^HL-[A-F0-9]{20}$'),
    enabled boolean NOT NULL DEFAULT true,
    updated_at timestamptz NOT NULL DEFAULT now()
);
-- Existing partners need an explicit commercial choice; do not invent a new charge.
INSERT INTO partner_commercial_profiles(organization_id)
SELECT organization_id FROM entitlement_subscribers WHERE kind='partner' ON CONFLICT DO NOTHING;

CREATE FUNCTION hooklight_provision_partner_commercial() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
BEGIN
    IF NEW.kind='partner' THEN
        INSERT INTO public.partner_commercial_profiles(organization_id) VALUES(NEW.organization_id)
        ON CONFLICT(organization_id) DO NOTHING;
    END IF;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION hooklight_provision_partner_commercial() FROM PUBLIC,hooklight_rls_runtime;
CREATE TRIGGER provision_partner_commercial AFTER INSERT OR UPDATE OF kind ON entitlement_subscribers
FOR EACH ROW EXECUTE FUNCTION hooklight_provision_partner_commercial();

CREATE TABLE partner_referral_clients (
    client_user_id uuid PRIMARY KEY REFERENCES app_users(id) ON DELETE CASCADE,
    partner_organization_id uuid NOT NULL,
    referral_code text NOT NULL,
    partner_type text NOT NULL CHECK (partner_type IN ('referred','reseller')),
    commission_percent integer NOT NULL,
    source text NOT NULL CHECK (source IN ('email','google','microsoft','apple','contact')),
    attributed_at timestamptz NOT NULL DEFAULT now(),
    CHECK (commission_percent=CASE partner_type WHEN 'referred' THEN 30 ELSE 50 END)
);
CREATE INDEX partner_referral_clients_partner ON partner_referral_clients(partner_organization_id,attributed_at DESC);

CREATE TABLE partner_referral_leads (
    lead_id uuid PRIMARY KEY REFERENCES public_contact_leads(id) ON DELETE CASCADE,
    partner_organization_id uuid NOT NULL,
    referral_code text NOT NULL,
    partner_type text NOT NULL CHECK (partner_type IN ('referred','reseller')),
    commission_percent integer NOT NULL,
    attributed_at timestamptz NOT NULL DEFAULT now(),
    CHECK (commission_percent=CASE partner_type WHEN 'referred' THEN 30 ELSE 50 END)
);
CREATE INDEX partner_referral_leads_partner ON partner_referral_leads(partner_organization_id,attributed_at DESC);

ALTER TABLE account_email_verifications ADD COLUMN referral_code text;
ALTER TABLE account_oauth_attempts ADD COLUMN referral_code text;
REVOKE ALL ON partner_commercial_profiles,partner_referral_clients,partner_referral_leads FROM PUBLIC,hooklight_rls_runtime;

COMMIT;
