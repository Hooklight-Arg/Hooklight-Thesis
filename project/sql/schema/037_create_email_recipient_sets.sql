-- B06: frozen Email recipient scopes; no approval, agenda or delivery effects.
CREATE TABLE IF NOT EXISTS campaign_email_recipient_sets (
  id UUID NOT NULL,
  version INTEGER NOT NULL CHECK(version>0),
  organization_id UUID NOT NULL,
  campaign_id TEXT NOT NULL,
  email_id UUID NOT NULL,
  basis TEXT NOT NULL CHECK(basis IN ('explicit','all_authorized_snapshot')),
  content_hash TEXT NOT NULL CHECK(content_hash ~ '^[a-f0-9]{64}$'),
  document JSONB NOT NULL,
  created_by UUID REFERENCES app_users(id) ON DELETE RESTRICT,
  provenance TEXT NOT NULL CHECK(provenance IN ('explicit_selection','legacy_draft_snapshot')),
  legacy_draft_id UUID,
  captured_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY(id,version),
  UNIQUE(email_id,version),
  UNIQUE(organization_id,campaign_id,email_id,id,version),
  FOREIGN KEY(organization_id,campaign_id,email_id) REFERENCES campaign_emails(organization_id,campaign_id,id) ON DELETE RESTRICT,
  FOREIGN KEY(organization_id,campaign_id,legacy_draft_id) REFERENCES ai_campaign_drafts(organization_id,campaign_id,id) ON DELETE RESTRICT,
  CHECK((provenance='legacy_draft_snapshot')=(legacy_draft_id IS NOT NULL)),
  CHECK(provenance<>'legacy_draft_snapshot' OR (basis='explicit' AND version=1))
);
CREATE TABLE IF NOT EXISTS campaign_email_recipient_members (
  set_id UUID NOT NULL,
  set_version INTEGER NOT NULL,
  organization_id UUID NOT NULL,
  campaign_id TEXT NOT NULL,
  email_id UUID NOT NULL,
  participant_id UUID NOT NULL,
  position INTEGER NOT NULL CHECK(position>0),
  address TEXT NOT NULL,
  recipient_type TEXT NOT NULL CHECK(recipient_type IN ('individual','shared_mailbox')),
  document JSONB NOT NULL,
  PRIMARY KEY(set_id,set_version,participant_id),
  UNIQUE(set_id,set_version,position),
  FOREIGN KEY(organization_id,campaign_id,email_id,set_id,set_version)
    REFERENCES campaign_email_recipient_sets(organization_id,campaign_id,email_id,id,version) ON DELETE RESTRICT,
  FOREIGN KEY(organization_id,participant_id) REFERENCES participants(organization_id,id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX IF NOT EXISTS recipient_member_address_unique
  ON campaign_email_recipient_members(set_id,set_version,lower(address));
CREATE TABLE IF NOT EXISTS campaign_revision_recipient_sets (
  organization_id UUID NOT NULL,
  campaign_id TEXT NOT NULL,
  email_id UUID NOT NULL,
  revision_id UUID PRIMARY KEY,
  set_id UUID NOT NULL,
  set_version INTEGER NOT NULL,
  FOREIGN KEY(organization_id,campaign_id,email_id,revision_id)
    REFERENCES campaign_email_revisions(organization_id,campaign_id,email_id,id) ON DELETE RESTRICT,
  FOREIGN KEY(organization_id,campaign_id,email_id,set_id,set_version)
    REFERENCES campaign_email_recipient_sets(organization_id,campaign_id,email_id,id,version) ON DELETE RESTRICT
);
CREATE TABLE IF NOT EXISTS campaign_recipient_requests (
  organization_id UUID NOT NULL,
  campaign_id TEXT NOT NULL,
  email_id UUID NOT NULL,
  idempotency_key UUID NOT NULL,
  actor_user_id UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
  request_hash TEXT NOT NULL CHECK(request_hash ~ '^[a-f0-9]{64}$'),
  set_id UUID NOT NULL,
  set_version INTEGER NOT NULL,
  result JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY(organization_id,campaign_id,idempotency_key),
  FOREIGN KEY(organization_id,campaign_id,email_id,set_id,set_version)
    REFERENCES campaign_email_recipient_sets(organization_id,campaign_id,email_id,id,version) ON DELETE RESTRICT
);
DO $$ DECLARE t TEXT; BEGIN
  FOREACH t IN ARRAY ARRAY['campaign_email_recipient_sets','campaign_email_recipient_members','campaign_revision_recipient_sets','campaign_recipient_requests'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',t);
    EXECUTE format('DROP POLICY IF EXISTS recipient_read ON %I',t);
    EXECUTE format('DROP POLICY IF EXISTS recipient_insert ON %I',t);
    EXECUTE format('CREATE POLICY recipient_read ON %I FOR SELECT USING (organization_id=hooklight_current_organization_id())',t);
    EXECUTE format('CREATE POLICY recipient_insert ON %I FOR INSERT WITH CHECK (organization_id=hooklight_current_organization_id())',t);
    EXECUTE format('REVOKE ALL ON %I FROM PUBLIC,hooklight_rls_runtime',t);
    EXECUTE format('GRANT SELECT,INSERT ON %I TO hooklight_rls_runtime',t);
    EXECUTE format('DROP TRIGGER IF EXISTS recipient_immutable ON %I',t);
    EXECUTE format('CREATE TRIGGER recipient_immutable BEFORE UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION hooklight_revision_immutable()',t);
  END LOOP;
END $$;

CREATE OR REPLACE FUNCTION hooklight_recipient_scope() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE s JSONB; provenance TEXT; draft UUID; actual JSONB;
BEGIN
  IF current_user='hooklight_rls_runtime' AND NEW.organization_id IS DISTINCT FROM public.hooklight_current_organization_id() THEN
    RAISE EXCEPTION 'Organización no autorizada.' USING ERRCODE='42501';
  END IF;
  IF TG_TABLE_NAME='campaign_email_recipient_sets' THEN
    PERFORM id FROM public.campaign_emails WHERE id=NEW.email_id FOR UPDATE;
    IF NEW.version<>(SELECT COALESCE(max(version),0)+1 FROM public.campaign_email_recipient_sets WHERE email_id=NEW.email_id)
       OR EXISTS(SELECT 1 FROM public.campaign_email_recipient_sets WHERE email_id=NEW.email_id AND id<>NEW.id)
       OR NEW.document->>'organization_id' IS DISTINCT FROM NEW.organization_id::text
       OR NEW.document->>'campaign_id' IS DISTINCT FROM NEW.campaign_id
       OR NEW.document->>'email_id' IS DISTINCT FROM NEW.email_id::text
       OR NEW.document->>'recipient_set_id' IS DISTINCT FROM NEW.id::text
       OR (NEW.document->>'version')::integer IS DISTINCT FROM NEW.version
       OR NEW.document->>'basis' IS DISTINCT FROM NEW.basis
       OR jsonb_typeof(NEW.document->'recipients') IS DISTINCT FROM 'array'
       OR jsonb_array_length(NEW.document->'recipients') NOT BETWEEN 1 AND 10000 THEN
      RAISE EXCEPTION 'Conjunto de destinatarios incoherente.' USING ERRCODE='23514';
    END IF;
    IF NEW.provenance='legacy_draft_snapshot' AND NOT EXISTS(
        SELECT 1 FROM public.campaign_legacy_draft_links l
        WHERE (l.organization_id,l.campaign_id,l.email_id,l.legacy_draft_id)=(NEW.organization_id,NEW.campaign_id,NEW.email_id,NEW.legacy_draft_id)) THEN
      RAISE EXCEPTION 'Puente legacy no acreditado.' USING ERRCODE='23514';
    END IF;
    IF (EXISTS(SELECT 1 FROM public.campaigns c WHERE c.id=NEW.campaign_id AND c.execution_mode='local_live_test')
        OR EXISTS(SELECT 1 FROM public.live_test_runs r WHERE r.campaign_id=NEW.campaign_id))
        AND jsonb_array_length(NEW.document->'recipients')<>1 THEN
      RAISE EXCEPTION 'Live Test requiere un destinatario.' USING ERRCODE='23514';
    END IF;
  ELSIF TG_TABLE_NAME='campaign_email_recipient_members' THEN
    SELECT document, campaign_email_recipient_sets.provenance,legacy_draft_id INTO s,provenance,draft
      FROM public.campaign_email_recipient_sets WHERE id=NEW.set_id AND version=NEW.set_version;
    IF s IS NULL OR NEW.document IS DISTINCT FROM s->'recipients'->(NEW.position-1)
       OR NEW.document->>'participant_id' IS DISTINCT FROM NEW.participant_id::text
       OR NEW.document->>'address' IS DISTINCT FROM NEW.address
       OR NEW.document->>'recipient_type' IS DISTINCT FROM NEW.recipient_type THEN
      RAISE EXCEPTION 'Miembro fuera del conjunto.' USING ERRCODE='23514';
    END IF;
    SELECT jsonb_build_object('participant_id',p.id::text,'address',p.email,'recipient_type',p.recipient_type,
      'shared_mailbox_label',p.shared_mailbox_label) INTO actual FROM public.participants p
      WHERE p.organization_id=NEW.organization_id AND p.id=NEW.participant_id FOR SHARE;
    IF actual IS NULL OR actual IS DISTINCT FROM NEW.document THEN
      RAISE EXCEPTION 'Participante o snapshot inválido.' USING ERRCODE='23514';
    END IF;
    IF provenance='legacy_draft_snapshot' THEN
      IF jsonb_array_length(s->'recipients')<>1 OR NOT EXISTS(SELECT 1 FROM public.ai_campaign_drafts d
          WHERE d.id=draft AND d.participant_id=NEW.participant_id AND d.organization_id=NEW.organization_id AND d.campaign_id=NEW.campaign_id) THEN
        RAISE EXCEPTION 'El draft conserva exclusivamente su participante.' USING ERRCODE='23514';
      END IF;
    ELSE
      IF NOT EXISTS(SELECT 1 FROM public.campaigns c JOIN public.participants p
          ON p.organization_id=c.organization_id AND p.intake_submission_id=c.authorization_id
          WHERE c.id=NEW.campaign_id AND c.organization_id=NEW.organization_id AND p.id=NEW.participant_id AND p.consent) THEN
        RAISE EXCEPTION 'Participante fuera del roster o sin consentimiento.' USING ERRCODE='23514';
      END IF;
    END IF;
  ELSE
    SELECT document->'recipients' INTO s FROM public.campaign_email_recipient_sets WHERE id=NEW.set_id AND version=NEW.set_version;
    SELECT jsonb_agg(a.document->'recipient' ORDER BY a.position) INTO actual
      FROM public.campaign_email_artifacts a WHERE a.revision_id=NEW.revision_id;
    IF s IS NULL OR actual IS DISTINCT FROM s THEN
      RAISE EXCEPTION 'Artefactos fuera del conjunto congelado.' USING ERRCODE='23514';
    END IF;
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS recipient_scope ON campaign_email_recipient_sets;
CREATE TRIGGER recipient_scope BEFORE INSERT ON campaign_email_recipient_sets FOR EACH ROW EXECUTE FUNCTION hooklight_recipient_scope();
DROP TRIGGER IF EXISTS recipient_scope ON campaign_email_recipient_members;
CREATE TRIGGER recipient_scope BEFORE INSERT ON campaign_email_recipient_members FOR EACH ROW EXECUTE FUNCTION hooklight_recipient_scope();
DROP TRIGGER IF EXISTS recipient_scope ON campaign_revision_recipient_sets;
CREATE TRIGGER recipient_scope BEFORE INSERT ON campaign_revision_recipient_sets FOR EACH ROW EXECUTE FUNCTION hooklight_recipient_scope();

CREATE OR REPLACE FUNCTION hooklight_recipient_complete() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
  IF (SELECT count(*) FROM public.campaign_email_recipient_members WHERE set_id=NEW.id AND set_version=NEW.version)
      <>jsonb_array_length(NEW.document->'recipients') THEN
    RAISE EXCEPTION 'Conjunto de destinatarios incompleto.' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS recipient_complete ON campaign_email_recipient_sets;
CREATE CONSTRAINT TRIGGER recipient_complete AFTER INSERT ON campaign_email_recipient_sets
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION hooklight_recipient_complete();

CREATE OR REPLACE FUNCTION hooklight_revision_recipient_complete() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
  IF NEW.origin<>'legacy_snapshot' AND NOT EXISTS(SELECT 1 FROM public.campaign_revision_recipient_sets WHERE revision_id=NEW.id) THEN
    RAISE EXCEPTION 'Revisión sin conjunto de destinatarios acreditado.' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS revision_recipient_complete ON campaign_email_revisions;
CREATE CONSTRAINT TRIGGER revision_recipient_complete AFTER INSERT ON campaign_email_revisions
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION hooklight_revision_recipient_complete();
