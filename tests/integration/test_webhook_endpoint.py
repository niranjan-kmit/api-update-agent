import hashlib
import hmac
import json
import os
from pathlib import Path

os.environ.setdefault("JWT_SECRET", "test-secret")
os.environ.setdefault("STRIPE_WEBHOOK_SECRET", "stripe-secret")
os.environ.setdefault("GITHUB_TOKEN", "gh-token")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from fastapi.testclient import TestClient
from src.api.gateway import app

client = TestClient(app)

FIXTURE_BYTES = Path("fixtures/stripe_deprecation_event.json").read_bytes()

def _signature(payload: bytes) -> str:
    secret = os.environ["STRIPE_WEBHOOK_SECRET"]
    digest = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return f"sha256={digest}"

def test_health_check():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}

def test_valid_webhook_is_stored_and_acknowledged():
    response = client.post(
        "/webhooks/stripe",
        content=FIXTURE_BYTES,
        headers={
            "X-Webhook-Signature": _signature(FIXTURE_BYTES),
            "Content-Type": "application/json",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "received"
    assert body["id"] == "evt_1NxYzABC123"
    assert "remediation_id" in body

def test_invalid_signature_is_rejected():
    response = client.post(
        "/webhooks/stripe",
        content=FIXTURE_BYTES,
        headers={"X-Webhook-Signature": "sha256=invalid", "Content-Type": "application/json"},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid signature"
