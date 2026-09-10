from pathlib import Path
import os
import sys


API_DIR = Path(__file__).resolve().parents[1]
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

os.environ.setdefault("HOOKLIGHT_EXTENSION_IDS", "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")
os.environ.setdefault("HOOKLIGHT_AUTH_SIGNING_SECRET", "test-only-signing-secret-with-32-bytes-minimum")
os.environ.setdefault("HOOKLIGHT_OIDC_ISSUER", "https://identity.example.test")
os.environ.setdefault("HOOKLIGHT_OIDC_AUTHORIZATION_ENDPOINT", "https://identity.example.test/authorize")
os.environ.setdefault("HOOKLIGHT_OIDC_TOKEN_ENDPOINT", "https://identity.example.test/token")
os.environ.setdefault("HOOKLIGHT_OIDC_USERINFO_ENDPOINT", "https://identity.example.test/userinfo")
os.environ.setdefault("HOOKLIGHT_OIDC_CLIENT_ID", "hooklight-extension-test")
os.environ.setdefault("HOOKLIGHT_OPERATOR_REDIRECT_URI", "https://operator.example.test/operator/")
