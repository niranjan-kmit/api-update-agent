import hashlib
import hmac
from src.providers.webhook_security import WebhookSecurity

def _sign(secret: str, payload: bytes) -> str:
    digest = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return f"sha256={digest}"

def test_valid_signature_passes():
    security = WebhookSecurity()
    payload = b'{"id": "evt_1"}'
    secret = "test-secret"
    signature = _sign(secret, payload)

    assert security.verify(secret, payload, signature) is True

def test_tampered_payload_fails():
    security = WebhookSecurity()
    secret = "test-secret"
    signature = _sign(secret, b'{"id": "evt_1"}')

    assert security.verify(secret, b'{"id": "evt_2"}', signature) is False

def test_wrong_secret_fails():
    security = WebhookSecurity()
    payload = b'{"id": "evt_1"}'
    signature = _sign("other-secret", payload)

    assert security.verify("test-secret", payload, signature) is False

def test_malformed_signature_header_fails():
    security = WebhookSecurity()
    assert security.verify("test-secret", b'{"id": "evt_1"}', "not-a-signature") is False
