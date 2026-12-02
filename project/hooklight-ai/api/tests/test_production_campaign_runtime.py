"""Production campaign rollout boundaries; standard-library unittest, no network."""
import hashlib
import hmac
import json
import os
import time
import unittest
from contextlib import contextmanager
from datetime import datetime,timezone,timedelta
from unittest.mock import patch, Mock
from uuid import uuid4

from fastapi import HTTPException
from app import runtime_config as runtime
from app.campaign_execution import configuration
from app.operator_repository import OperatorRepositoryError
from app.orchestration_security import issue_orchestration, require_orchestration
from app.live_test import public_preflight, preflight_signature
from app.local_tracking import render_local_delivery_html, valid_tracking_signature, LocalTrackingError
from app.mailgun_webhooks import process_mailgun_webhook, MailgunWebhookError
from app.organization_detail import enabled as organization_detail_enabled
from app.local_test_authorizations import require_local_admin
from app.auth import AuthPrincipal
from starlette.requests import Request


class ProductionCampaignRuntimeTests(unittest.TestCase):
    def setUp(self):
        env = {
            'HOOKLIGHT_ENVIRONMENT': 'production', 'HOOKLIGHT_PRODUCTION_CAMPAIGNS_ENABLED': 'true',
            'HOOKLIGHT_PUBLIC_BASE_URL': 'https://api.hooklight.org',
            'HOOKLIGHT_OPERATOR_REDIRECT_URI': 'https://api.hooklight.org/operator/',
            'HOOKLIGHT_DATABASE_URL': 'postgresql://qa:qa@127.0.0.1/hooklight_qa_runtime',
            'HOOKLIGHT_AUTH_SIGNING_SECRET': 's' * 48, 'HOOKLIGHT_AUTH_SIGNING_SECRET_FILE': '',
            'HOOKLIGHT_OIDC_ISSUER': 'https://accounts.google.com',
            'HOOKLIGHT_OIDC_AUTHORIZATION_ENDPOINT': 'https://accounts.google.com/o/oauth2/v2/auth',
            'HOOKLIGHT_OIDC_TOKEN_ENDPOINT': 'https://oauth2.googleapis.com/token',
            'HOOKLIGHT_OIDC_USERINFO_ENDPOINT': 'https://openidconnect.googleapis.com/v1/userinfo',
            'HOOKLIGHT_OIDC_CLIENT_ID': 'qa.apps.googleusercontent.com',
            'HOOKLIGHT_OIDC_CLIENT_SECRET': 'c' * 32, 'HOOKLIGHT_OIDC_CLIENT_SECRET_FILE': '',
            'HOOKLIGHT_EXTENSION_IDS': 'a' * 32,
            'HOOKLIGHT_N8N_WEBHOOK_BASE_URL': 'http://n8n:5678/webhook',
            'HOOKLIGHT_N8N_MAILGUN_CREDENTIAL_ID': 'qa-mailgun',
            'HOOKLIGHT_LIVE_TEST_WEBHOOKS_READY': 'true',
            'MAILGUN_WEBHOOK_SIGNING_KEY': 'w' * 32, 'MAILGUN_WEBHOOK_SIGNING_KEY_FILE': '',
            'HOOKLIGHT_ORGANIZATION_DETAIL_ENABLED': 'true',
            'HOOKLIGHT_LOCAL_LOGIN_ENABLED': 'true', 'HOOKLIGHT_TECHNICAL_TOKEN_ENABLED': 'true',
            'HOOKLIGHT_LOCAL_BASE_URL': 'http://127.0.0.1:8010',
        }
        self.environment = patch.dict(os.environ, env)
        self.environment.start(); self.addCleanup(self.environment.stop)
        self.policy = {'email_transport': 'mailgun', 'ai_provider': 'none', 'search_provider': 'none', 'admin_notifications': False}
        settings = patch('app.platform_settings.settings', side_effect=lambda *a, **kw: (dict(self.policy), 1))
        settings.start(); self.addCleanup(settings.stop)
        recipients = patch('app.runtime_config.live_test_allowlist', return_value={'qa@example.com'})
        recipients.start(); self.addCleanup(recipients.stop)

    def test_rollout_is_explicit_and_does_not_enable_local_credentials(self):
        self.assertTrue(runtime.production_campaigns_enabled())
        self.assertTrue(runtime.campaign_runtime_enabled())
        self.assertTrue(runtime.live_campaign_mode())
        self.assertFalse(runtime.local_login_enabled())
        self.assertFalse(runtime.technical_token_enabled())
        self.assertTrue(runtime.oidc_is_configured())
        self.assertEqual(runtime.runtime_readiness(check_database=False)['status'], 'ready')
        self.assertEqual(configuration()['tracking_url'], 'https://api.hooklight.org')
        self.assertTrue(organization_detail_enabled())

    def test_disabled_rollout_preserves_production_boundary(self):
        with patch.dict(os.environ, {'HOOKLIGHT_PRODUCTION_CAMPAIGNS_ENABLED': 'false'}):
            self.assertFalse(runtime.campaign_runtime_enabled())
            self.assertFalse(organization_detail_enabled())
            with self.assertRaises(OperatorRepositoryError): configuration()
            with self.assertRaises(LocalTrackingError): render_local_delivery_html('unused', uuid4())

    def test_flag_does_not_enable_unknown_environments(self):
        with patch.dict(os.environ, {'HOOKLIGHT_ENVIRONMENT': 'staging'}):
            self.assertFalse(runtime.production_campaigns_enabled())
            with self.assertRaises(OperatorRepositoryError): configuration()

    def test_production_requires_stable_https_operator_origin(self):
        for value in ['http://api.hooklight.org', 'https://127.0.0.1', 'https://localhost',
                      'https://test.trycloudflare.com', 'https://other.example.com',
                      'https://api.hooklight.org/path', 'https://user:pass@api.hooklight.org']:
            with self.subTest(origin=value), patch.dict(os.environ, {'HOOKLIGHT_PUBLIC_BASE_URL': value}):
                self.assertFalse(runtime.production_tracking_origin_ready())
                with self.assertRaises(OperatorRepositoryError): configuration()

    def test_missing_oidc_or_transport_dependencies_close_dispatch(self):
        for name, value in [('HOOKLIGHT_OIDC_CLIENT_ID', ''), ('HOOKLIGHT_N8N_MAILGUN_CREDENTIAL_ID', ''),
                            ('HOOKLIGHT_LIVE_TEST_WEBHOOKS_READY', 'false'), ('MAILGUN_WEBHOOK_SIGNING_KEY', 'short')]:
            with self.subTest(setting=name), patch.dict(os.environ, {name: value}):
                with self.assertRaises(OperatorRepositoryError): configuration()
                self.assertEqual(runtime.runtime_readiness(check_database=False)['status'], 'not_ready')

    def test_only_live_callbacks_are_admitted_and_signature_remains_bound(self):
        token = issue_orchestration('hooklight-manifest-live', 'exact-reference')
        with patch('app.orchestration_security.consume_nonce', return_value=True) as consume:
            require_orchestration(token, 'hooklight-manifest-live', 'exact-reference')
            consume.assert_called_once()
        for action, resource, value in [('hooklight-local-intake', 'exact-reference', token),
                                        ('hooklight-manifest-live', 'different-reference', token),
                                        ('hooklight-manifest-live-complete', 'exact-reference', token),
                                        ('hooklight-manifest-live', 'exact-reference', token + 'bad')]:
            with self.subTest(action=action, resource=resource), patch('app.orchestration_security.consume_nonce') as consume:
                with self.assertRaises(HTTPException) as error: require_orchestration(value, action, resource)
                self.assertEqual(error.exception.status_code, 403); consume.assert_not_called()

    def test_public_challenge_is_signed_and_expires(self):
        now = int(time.time()); nonce = uuid4().hex
        proof = public_preflight(now, nonce, preflight_signature(now, nonce))
        self.assertEqual(proof['challenge'], nonce)
        for stamp, signature in [(now - 120, preflight_signature(now - 120, nonce)), (now, 'bad')]:
            with self.assertRaises(HTTPException): public_preflight(stamp, nonce, signature)

    def test_tracking_keeps_safe_html_and_delivery_signature(self):
        delivery = uuid4()
        html = '<html><body><a href="{{TRACKING_LINK}}">Consultar</a><img src="{{OPEN_PIXEL}}" alt=""></body></html>'
        rendered = render_local_delivery_html(html, delivery)
        self.assertIn('https://api.hooklight.org/track/local/' + str(delivery), rendered)
        self.assertNotIn('{{TRACKING_LINK}}', rendered)
        self.assertFalse(valid_tracking_signature(delivery, 'click', 'bad'))
        with self.assertRaises(LocalTrackingError):
            render_local_delivery_html(html.replace('</body>', '<form action="https://outside.example"></form></body>'), delivery)

    def test_webhook_signature_required_and_unrelated_messages_ignored(self):
        stamp = str(int(time.time())); token = 'qa-webhook-token'
        signature = hmac.new(('w' * 32).encode(), (stamp + token).encode(), hashlib.sha256).hexdigest()
        payload = {'signature': {'timestamp': stamp, 'token': token, 'signature': signature},
                   'event-data': {'id': 'qa-event', 'event': 'delivered', 'recipient': 'other@example.com',
                                  'message': {'headers': {'message-id': '<qa@mg.hooklight.org>'}}}}
        with patch('app.mailgun_webhooks._delivery_id_for_provider_message', return_value=None), \
             patch('app.administrative_notifications.record_provider_receipt', return_value=None), \
             patch('app.mailgun_webhooks.live_test_allowlist', return_value={'qa@example.com'}), \
             patch('app.mailgun_webhooks._queue_event') as queued:
            self.assertEqual(process_mailgun_webhook(payload)['ignored_event'], 'unrelated_message')
            queued.assert_not_called()
        payload['signature']['signature'] = 'bad'
        with self.assertRaises(MailgunWebhookError) as error: process_mailgun_webhook(payload)
        self.assertEqual(error.exception.status_code, 401)

    def test_authorization_registry_still_requires_human_admin(self):
        principal = AuthPrincipal(str(uuid4()), 'qa@example.com', None, None, 'platform_admin', False)
        self.assertIs(require_local_admin(principal), principal)
        for role, kind in [('analyst', 'user'), ('platform_admin', 'technical')]:
            principal = AuthPrincipal(str(uuid4()), 'qa@example.com', None, None, role, False, token_kind=kind)
            with self.assertRaises(OperatorRepositoryError): require_local_admin(principal)

    def test_local_safe_and_temporary_live_modes_unchanged(self):
        with patch.dict(os.environ, {'HOOKLIGHT_ENVIRONMENT': 'local'}):
            self.policy['email_transport'] = 'mailpit'
            self.assertEqual(configuration()['transport'], 'mailpit')
            self.policy['email_transport'] = 'mailgun'
            with patch.dict(os.environ, {'HOOKLIGHT_PUBLIC_BASE_URL': 'https://qa.trycloudflare.com'}):
                self.assertEqual(configuration()['tracking_url'], 'https://qa.trycloudflare.com')

    def test_public_draft_origin_uses_configured_https_behind_caddy(self):
        from app.intake_drafts import require_same_origin
        def request(origin):
            return Request({'type':'http','method':'POST','scheme':'http','path':'/intake/drafts',
                'root_path':'','query_string':b'','server':('hooklight-ai',8010),
                'headers':[(b'host',b'api.hooklight.org'),(b'origin',origin.encode()),
                    (b'x-forwarded-proto',b'https')]})
        require_same_origin(request('https://api.hooklight.org'))
        for origin in ('https://evil.example','null','http://api.hooklight.org'):
            with self.subTest(origin=origin),self.assertRaises(HTTPException):require_same_origin(request(origin))

    def test_december_results_window_blocks_until_the_last_instant(self):
        from app.results_window import production_results_pending
        now=datetime(2026,12,2,15,tzinfo=timezone.utc)
        end=datetime(2026,12,8,23,59,59,tzinfo=timezone.utc)
        for checked in (now,end-timedelta(microseconds=1)):
            self.assertTrue(production_results_pending(end,end,checked))
        self.assertFalse(production_results_pending(end,end,end))
        # A collection grace period also has to elapse.
        self.assertTrue(production_results_pending(end,end+timedelta(days=3),end))
        self.assertTrue(production_results_pending(None,None,now))
        with patch.dict(os.environ,{'HOOKLIGHT_ENVIRONMENT':'local'}):
            self.assertFalse(production_results_pending(end,end,now))

    def test_early_manual_closure_never_modifies_campaign_or_deliveries(self):
        from app.operator_repository import close_campaign_results
        now=datetime(2026,12,2,15,tzinfo=timezone.utc)
        cursor=Mock()
        cursor.fetchone.return_value={'end_date':now+timedelta(days=6),
            'collection_deadline':now+timedelta(days=6),'checked_at':now,
            'status':'running','activation_status':'authorized','tracking_status':'open',
            'results_closed_at':None,'sent_events':1}
        @contextmanager
        def scope(*a,**kw):yield cursor
        with patch('app.operator_repository._organization_cursor',scope):
            with self.assertRaises(OperatorRepositoryError) as error:
                close_campaign_results(Mock(),'synthetic-december-window','QA')
        self.assertEqual(error.exception.status_code,409)
        self.assertEqual(cursor.execute.call_count,1)
        self.assertTrue(cursor.execute.call_args.args[0].lstrip().startswith('SELECT'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
