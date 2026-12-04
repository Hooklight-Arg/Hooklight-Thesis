import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[5]


def test_workflow_templates_are_valid_and_inactive():
    workflow_dir = ROOT / "aplicacion" / "n8n" / "flujos"
    files = sorted(workflow_dir.glob("*.json"))
    assert files
    for path in files:
        workflow = json.loads(path.read_text(encoding="utf-8-sig"))
        assert workflow.get("active") is False, f"{path.name} debe permanecer desactivado hasta la validacion manual"
        assert workflow.get("nodes"), f"{path.name} no contiene nodos"
        for source, outputs in workflow.get("connections", {}).items():
            for output_name, branches in outputs.items():
                assert isinstance(branches, list), f"{path.name}: {source}.{output_name} debe ser una lista"
                assert all(isinstance(branch, list) for branch in branches), (
                    f"{path.name}: {source}.{output_name} requiere una lista por salida"
                )


def test_sql_migrations_have_unique_numeric_prefixes():
    from collections import defaultdict
    schema_dir = ROOT / "aplicacion" / "sql" / "schema"
    prefixes = defaultdict(set)
    for path in schema_dir.glob("*.sql"):
        prefixes[path.name.split("_", 1)[0]].add(path.name)
    # These full filenames were applied historically. Never rename them; no
    # additional file (even under a grandfathered prefix) may enter this list.
    historical = {
        '063': {'063_align_execution_workplace_snapshots.sql', '063_create_pending_campaign_status.sql'},
        '066': {'066_create_campaign_detail_controls.sql', '066_create_server_research_worker.sql'},
        '069': {'069_create_platform_users_and_audit.sql', '069_create_system_data_views.sql'},
    }
    assert {prefix:names for prefix,names in prefixes.items() if len(names)>1} == historical


def test_production_files_do_not_embed_known_local_secrets():
    checked = [
        ROOT / "despliegue/compose.produccion.yml",
        ROOT / "despliegue" / "Caddyfile",
        ROOT / "despliegue" / "ejemplos" / "produccion.env.example",
    ]
    forbidden = ["pass-hook.txt", "BEGIN OPENSSH PRIVATE KEY", "GROQ_API_KEY=gsk_"]
    for path in checked:
        text = path.read_text(encoding="utf-8")
        for value in forbidden:
            assert value not in text, f"Se encontro material sensible en {path.name}"


def test_gmail_extension_has_production_and_local_manifests_with_minimum_permissions():
    extension_dir = ROOT / "aplicacion" / "extension-guard"
    combined = "\n".join(path.read_text(encoding="utf-8") for path in extension_dir.glob("*.js"))
    manifest = json.loads((extension_dir / "manifest.json").read_text(encoding="utf-8"))
    dev = extension_dir / "dev"
    dev_manifest = json.loads((dev / "manifest.json").read_text(encoding="utf-8"))

    assert set(manifest["host_permissions"]) == {
        "https://api.hooklight.org/*", "https://mail.google.com/*",
        "https://outlook.office.com/*", "https://outlook.live.com/*",
    }
    local_hosts = ["http://127.0.0.1:8010/*", "http://localhost:8010/*"]
    assert dev_manifest == {**manifest, "host_permissions": manifest["host_permissions"] + local_hosts}
    assert set(manifest["permissions"]) == {"identity", "storage"}
    assert set(manifest["icons"]) == {"16", "48", "128"}
    assert manifest["action"]["default_icon"] == manifest["icons"]
    assert all((extension_dir / icon).is_file() for icon in manifest["icons"].values())
    assert "gmail.readonly" not in combined.lower()
    assert "http://127.0.0.1:8010/v1" not in combined
    assert "https://api.hooklight.org/v1" in (extension_dir / "guard_config.js").read_text(encoding="utf-8")
    assert "http://127.0.0.1:8010/v1" in (dev / "guard_config.js").read_text(encoding="utf-8")
    assert "launchWebAuthFlow" in combined
    assert "HOOKLIGHT_AUTH_SIGNING_SECRET" not in (extension_dir / "background.js").read_text(encoding="utf-8")


def test_rls_migration_protects_organization_records():
    migration = (ROOT / "aplicacion" / "sql" / "schema" / "015_create_identity_memberships_and_rls.sql").read_text(
        encoding="utf-8"
    )
    required_tables = [
        "organizations",
        "participants",
        "campaigns",
        "ai_campaign_drafts",
        "email_ai_analyses",
        "events",
        "security_audit_logs",
    ]
    for table in required_tables:
        assert f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY" in migration
        assert f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY" in migration
    assert "current_setting('hooklight.organization_id', TRUE)" in migration
    assert "email_analysis_enabled BOOLEAN NOT NULL DEFAULT FALSE" in migration
    assert "CREATE TABLE IF NOT EXISTS organization_entitlements" in migration


def test_campaign_schedule_uses_authorized_argentina_window_and_blocks_outside_it():
    migration = (ROOT / "aplicacion" / "sql" / "schema" / "016_create_campaign_schedule_lifecycle.sql").read_text(
        encoding="utf-8"
    )
    workflow_dir = ROOT / "aplicacion" / "n8n" / "flujos"
    sending = json.loads(
        (workflow_dir / "Workflow 5 - Hooklight IA Approved Sending TEMPLATE.json").read_text(encoding="utf-8-sig")
    )
    intake = json.loads(
        (workflow_dir / "Workflow 6 - Institutional Intake and Brand Enrichment TEMPLATE.json").read_text(
            encoding="utf-8-sig"
        )
    )
    sending_nodes = {node["name"]: node for node in sending["nodes"]}
    intake_nodes = {node["name"]: node for node in intake["nodes"]}
    sending_query = sending_nodes["Load Approved Drafts"]["parameters"]["query"]
    intake_query = intake_nodes["Persist Intake and System"]["parameters"]["query"]

    assert "TIME '07:00'" in migration
    assert "TIME '23:00'" in migration
    assert "America/Argentina/Buenos_Aires" in migration
    assert "hooklight_advance_campaign_schedule" in migration
    assert "hooklight_campaign_may_send" in migration
    assert "campaign_schedule_transitions" in migration
    assert "campaign_schedule_transitions_isolation" in migration

    assert sending["active"] is False
    assert sending_nodes["Schedule Trigger"]["type"] == "n8n-nodes-base.scheduleTrigger"
    assert "hooklight_claim_due_campaign_delivery" in sending_query
    automatic_migration = (
        ROOT / "aplicacion" / "sql" / "schema" / "017_create_automatic_campaign_delivery_schedule.sql"
    ).read_text(encoding="utf-8")
    assert "draft.approval_status = 'approved'" in automatic_migration

    assert intake["active"] is False
    assert "hooklight_campaign_window_start($15::date)" in intake_query
    assert "hooklight_campaign_window_end($16::date)" in intake_query
    assert "saved_authorization" in intake_query
    assert "saved_campaign" in intake_query
    assert "saved_participants" in intake_query
    assert "hooklightar@gmail.com" in intake_nodes["Prepare Review Email"]["parameters"]["jsCode"]


def test_workflow_four_generates_and_persists_four_idempotent_variants():
    workflow_path = ROOT / "aplicacion" / "n8n" / "flujos" / "Workflow 4 - Hooklight IA Draft Generation - Persistent.json"
    workflow = json.loads(workflow_path.read_text(encoding="utf-8-sig"))
    nodes = {node["name"]: node for node in workflow["nodes"]}
    generation_url = nodes["Generate Hooklight IA Draft"]["parameters"]["url"]
    prepare_code = nodes["Prepare Review Summary"]["parameters"]["jsCode"]
    save_query = nodes["Save Draft Pending"]["parameters"]["query"]
    migration = (ROOT / "aplicacion" / "sql" / "schema" / "018_add_campaign_draft_variants.sql").read_text(encoding="utf-8")

    assert workflow["active"] is False
    assert generation_url.endswith("/campaigns/generate-variants-from-row")
    assert "variantSet.variants" in prepare_code
    assert "variant_number" in save_query
    assert "ON CONFLICT (campaign_id, participant_id, variant_number)" in save_query
    assert "approval_status = 'draft'" in save_query
    assert "idx_ai_campaign_drafts_unique_variant" in migration


def test_shared_mailboxes_are_normalized_generated_and_reported_by_process():
    migration = (
        ROOT / "aplicacion" / "sql" / "schema" / "019_add_shared_mailbox_recipients.sql"
    ).read_text(encoding="utf-8")
    metrics = (
        ROOT / "aplicacion" / "sql" / "views" / "009_create_recipient_metrics_view.sql"
    ).read_text(encoding="utf-8")
    workflow_path = (
        ROOT / "aplicacion" / "n8n" / "flujos"
        / "Workflow 8 - Authorized Recipient Draft Generation TEMPLATE.json"
    )
    workflow = json.loads(workflow_path.read_text(encoding="utf-8-sig"))
    nodes = {node["name"]: node for node in workflow["nodes"]}
    load_query = nodes["Load Authorized Recipients"]["parameters"]["query"]
    save_query = nodes["Save Recipient Draft"]["parameters"]["query"]

    assert "recipient_type IN ('individual', 'shared_mailbox')" in migration
    assert "hooklight_sync_intake_recipients" in migration
    assert "NEW.payload->'shared_mailboxes'" in migration
    assert "shared_mailbox_estimated_users BETWEEN 2 AND 1000" in migration
    assert "CREATE OR REPLACE VIEW recipient_metrics" in metrics
    assert "shared_mailbox" in metrics
    assert workflow["active"] is False
    assert "recipient.recipient_type" in load_query
    assert "shared_mailbox_label" in load_query
    assert "recipient_type" in save_query
    assert nodes["Manual Trigger"]["type"] == "n8n-nodes-base.manualTrigger"


def test_automatic_delivery_schedule_is_inactive_idempotent_and_tracks_for_72_hours():
    migration = (
        ROOT / "aplicacion" / "sql" / "schema" / "017_create_automatic_campaign_delivery_schedule.sql"
    ).read_text(encoding="utf-8")
    workflow_dir = ROOT / "aplicacion" / "n8n" / "flujos"
    sending = json.loads(
        (workflow_dir / "Workflow 5 - Hooklight IA Approved Sending TEMPLATE.json").read_text(encoding="utf-8-sig")
    )
    sending_nodes = {node["name"]: node for node in sending["nodes"]}
    sending_query = sending_nodes["Load Approved Drafts"]["parameters"]["query"]
    prepare_code = sending_nodes["Prepare Approved Email"]["parameters"]["jsCode"]
    sent_query = sending_nodes["Register Sent Event"]["parameters"]["query"]

    assert "DEFAULT 4" in migration
    assert "UNIQUE (campaign_id, participant_id, sequence_number)" in migration
    assert "UNIQUE (campaign_id, participant_id, scheduled_local_date)" in migration
    assert "UNIQUE (campaign_id, scheduled_for)" in migration
    assert "idx_campaign_deliveries_org_local_minute" in migration
    assert "INTERVAL '72 hours'" in migration
    assert "hooklight_tracking_may_record" in migration
    assert "FOR UPDATE OF delivery SKIP LOCKED" in migration
    assert "LIMIT 1" in migration

    assert sending["active"] is False
    assert "LIMIT 100" not in sending_query.upper()
    assert "PERFORM * FROM hooklight_advance_campaign_schedule(reference_time)" in migration
    assert "CROSS JOIN lifecycle" not in migration
    assert "hooklight_claim_due_campaign_delivery" in sending_query
    assert "delivery_id" in prepare_code
    assert "delivery_id" in sent_query

    for workflow_name in [
        "Workflow 2 - Email Open Tracking.json",
        "Workflow 2 - Email Open Tracking - Corrected.json",
        "Workflow 3 - Click Event Tracking.json",
        "Workflow 3 - Click Event Tracking - Corrected.json",
    ]:
        tracking = json.loads((workflow_dir / workflow_name).read_text(encoding="utf-8-sig"))
        assert tracking["active"] is False
        tracking_query = next(
            node["parameters"]["query"]
            for node in tracking["nodes"]
            if node.get("parameters", {}).get("query")
        )
        assert "delivery_id" in tracking_query
        assert "hooklight_tracking_may_record" in tracking_query


def test_local_mailpit_workflow_is_manual_inactive_and_has_no_mailgun_node():
    workflow_path = ROOT / "aplicacion" / "n8n" / "flujos" / "Workflow 5L - Hooklight LOCAL Mailpit Capture TEST.json"
    workflow = json.loads(workflow_path.read_text(encoding="utf-8-sig"))
    node_types = {node["type"] for node in workflow["nodes"]}
    node_names = {node["name"] for node in workflow["nodes"]}

    assert workflow["active"] is False
    assert "n8n-nodes-base.manualTrigger" in node_types
    assert "n8n-nodes-base.scheduleTrigger" not in node_types
    assert "n8n-nodes-base.mailgun" not in node_types
    assert "Capture in Mailpit" in node_names
    assert "hooklight_claim_due_campaign_delivery" in next(
        node["parameters"]["query"] for node in workflow["nodes"] if node["name"] == "Claim One Due Delivery"
    )


def test_local_modes_require_n8n_and_live_test_has_database_enforced_single_send():
    workflow_path = ROOT / "aplicacion" / "n8n" / "flujos" / "Workflow 9 - Hooklight LOCAL Safe and Live Orchestrator.json"
    workflow = json.loads(workflow_path.read_text(encoding="utf-8"))
    migration = (ROOT / "aplicacion" / "sql" / "schema" / "027_create_local_modes_and_live_test.sql").read_text(
        encoding="utf-8"
    )
    compose = (ROOT / "despliegue/compose.aplicacion.yml").read_text(encoding="utf-8")

    assert workflow["active"] is False
    assert {node["parameters"]["path"] for node in workflow["nodes"] if node["type"] == "n8n-nodes-base.webhook"} == {
        "hooklight-local-intake",
        "hooklight-local-generate",
        "hooklight-local-deliver",
        "hooklight-local-tick",
        "hooklight-local-status",
        "hooklight-manifest-execute",
    }
    assert "live_test_send_guard" in migration
    assert "FOR UPDATE" in migration
    assert "COUNT(*) FROM public.campaign_deliveries" in migration
    assert "hooklight_record_mailgun_webhook" in migration
    assert "WHERE live_test_authorizations.campaign_id = requested_campaign_id" in migration
    mailgun_node = next(node for node in workflow["nodes"] if node["type"] == "n8n-nodes-base.mailgun")
    assert mailgun_node["credentials"]["mailgunApi"] == {
        "id": "xLPVFF4JgAZRyYsn",
        "name": "Mailgun account",
    }
    assert mailgun_node["continueOnFail"] is True
    assert "mailgun-complete" in json.dumps(workflow)
    assert "n8n-nodes-base.scheduleTrigger" not in {node["type"] for node in workflow["nodes"]}
    assert "HOOKLIGHT_MODE" in compose
    assert 'HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED: "false"' in compose

    worker = (ROOT / "aplicacion" / "servidor" / "api" / "app" / "local_delivery_worker.py").read_text(
        encoding="utf-8"
    )
    assert "delivery.participant_id AS user_id" in worker
    assert "delivery.user_id" not in worker


def test_schedule_persistence_requires_approved_drafts_and_keeps_execution_disabled():
    repository = (ROOT / "aplicacion" / "servidor" / "api" / "app" / "campaign_schedule_repository.py").read_text(
        encoding="utf-8"
    )
    compose = (ROOT / "despliegue/compose.aplicacion.yml").read_text(encoding="utf-8")

    assert "approval_status = 'approved'" in repository
    assert "status IN ('approved', 'scheduled')" in repository
    assert "status = 'scheduled'" in repository
    assert "is_active = FALSE" in repository
    assert "activation_status = 'pending'" in repository
    assert "hooklight.organization_id" in repository
    assert "ON CONFLICT DO NOTHING" in repository
    assert 'execution_enabled=False' in repository
    assert "@postgres:5432/${HOOKLIGHT_DB:-hooklight_app}" in compose


def test_production_auth_uses_https_readiness_and_docker_secret_files():
    production = (ROOT / "despliegue/compose.produccion.yml").read_text(encoding="utf-8")
    caddy = (ROOT / "despliegue" / "Caddyfile").read_text(encoding="utf-8")
    example = (ROOT / "despliegue" / "ejemplos" / "produccion.env.example").read_text(encoding="utf-8")

    assert "HOOKLIGHT_ENVIRONMENT: production" in production
    assert 'HOOKLIGHT_STRICT_STARTUP: "true"' in production
    assert "HOOKLIGHT_PUBLIC_BASE_URL: https://" in production
    assert "HOOKLIGHT_AUTH_SIGNING_SECRET_FILE: /run/secrets/hooklight_auth_signing_secret" in production
    assert "HOOKLIGHT_OIDC_CLIENT_SECRET_FILE: /run/secrets/hooklight_oidc_client_secret" in production
    assert "/health/ready" in production
    assert "path /health /health/ready" in caddy
    assert "@authenticated_api path /v1/*" in caddy
    assert "HOOKLIGHT_AUTH_SIGNING_SECRET=" not in example
    assert "HOOKLIGHT_OIDC_CLIENT_SECRET=" not in example


def test_api_domain_publishes_every_resource_the_panels_load():
    """Cada recurso que piden Operativo, Partner y el recupero debe pasar por Caddy en el dominio de la API."""
    import re
    caddy = (ROOT / "despliegue" / "Caddyfile").read_text(encoding="utf-8")
    api_block = caddy.split("{$API_DOMAIN} {", 1)[1].split("\n}", 1)[0]
    matcher = re.search(r"@authenticated_api path ([^\n]+)", api_block).group(1).split()
    def published(resource):
        return any(resource == item or (item.endswith("/*") and resource.startswith(item[:-1])) for item in matcher)
    static = ROOT / "aplicacion" / "servidor" / "api" / "app" / "static"
    pages = [static / name for name in ("operator.html", "partner.html", "password-recovery.html", "partner-activation.html")]
    loaded = r'<(?:script|link|img)\b[^>]*?\b(?:src|href)="(/[^"?#]+)'
    resources = {match for page in pages for match in re.findall(loaded, page.read_text(encoding="utf-8"))}
    assert "/favicon.ico" in resources and "/assets/ui-style-values.js" in resources
    assert sorted(r for r in resources if not published(r)) == []
    site_block = caddy.split("\nhooklight.org {", 1)[1]
    for entry in ("operator", "partner"):
        assert f"@{entry}_entry path /{entry} /{entry}/" in site_block
        assert f"redir @{entry}_entry https://api.hooklight.org{{uri}} 302" in site_block


def test_operator_panel_requires_human_activation_audit_and_bounce_metrics():
    migration = (
        ROOT / "aplicacion" / "sql" / "schema" / "020_create_simulator_operator_control.sql"
    ).read_text(encoding="utf-8")
    operator_repository = (
        ROOT / "aplicacion" / "servidor" / "api" / "app" / "operator_repository.py"
    ).read_text(encoding="utf-8")
    panel = (
        ROOT / "aplicacion" / "servidor" / "api" / "app" / "static" / "operator.html"
    ).read_text(encoding="utf-8")

    assert "campaign requires explicit human activation" in migration
    assert "activation_status = 'authorized'" in migration
    assert "hooklight_campaign_may_send" in migration
    assert "event_type IN ('sent', 'open', 'click', 'bounce')" in migration
    assert "security_audit_logs" in operator_repository
    assert "hooklight.organization_id" in operator_repository
    assert "include_individual_detail" in operator_repository
    assert "Guard" in panel
    assert "analiza únicamente el correo" in panel.lower()
    assert "bloquea" in panel.lower()
