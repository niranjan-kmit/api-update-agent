import hashlib
import hmac
import json
import os
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("JWT_SECRET", "test-secret")
os.environ.setdefault("STRIPE_WEBHOOK_SECRET", "stripe-secret")
os.environ.setdefault("GITHUB_TOKEN", "gh-token")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("TARGET_REPO_URL", "https://example.invalid/acme/widgets.git")
os.environ.setdefault("TARGET_REPO_FULL_NAME", "acme/widgets")
os.environ.setdefault("TARGET_FILE", "src/payments.js")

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
    # This test focuses on ingress: signature verification, storage, and the ack
    # response. The pipeline's real behavior (sandbox/git/PR) is exercised by
    # tests/unit/test_pipeline.py and tests/integration/test_e2e_walking_skeleton.py,
    # so the sandbox and gitops collaborators are faked here to avoid real Docker/git
    # calls and to keep this test hermetic and fast.
    with patch("src.api.gateway.SecureSandbox") as mock_sandbox_cls, \
         patch("src.api.gateway.GitOpsClient") as mock_gitops_cls:
        mock_sandbox_cls.return_value.run_analysis.return_value = MagicMock(
            error=None, matches=[], codemod=None, file_path="src/payments.js"
        )
        mock_gitops_cls.return_value.clone.return_value = "/tmp/fake-clone"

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
    assert body["pipeline_status"] == "no_action_needed"
    assert body["pr_url"] is None

def test_invalid_signature_is_rejected():
    response = client.post(
        "/webhooks/stripe",
        content=FIXTURE_BYTES,
        headers={"X-Webhook-Signature": "sha256=invalid", "Content-Type": "application/json"},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid signature"
