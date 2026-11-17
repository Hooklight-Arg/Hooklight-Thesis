-- Independent of the caller-controlled visitor UUID. Owner/backend only;
-- no raw IP, identity, message, or browser token is stored.
CREATE TABLE verify_anonymous_ip_consultations (
 consultation_id uuid PRIMARY KEY,
 ip_hash text NOT NULL CHECK(ip_hash ~ '^[a-f0-9]{64}$'),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX verify_anonymous_ip_recent ON verify_anonymous_ip_consultations(ip_hash,created_at DESC);
REVOKE ALL ON verify_anonymous_ip_consultations FROM PUBLIC,hooklight_rls_runtime,hooklight_research_runtime;
CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON verify_anonymous_ip_consultations
 FOR EACH ROW EXECUTE FUNCTION hooklight_revision_immutable();
