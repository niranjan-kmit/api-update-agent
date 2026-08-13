import hashlib
import hmac
import json
import os
import uuid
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
from src.api.gateway import app, _engine
from src.storage.db import get_session
from src.storage.models import ApiChange
from src.storage.audit import AuditLogger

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

def test_pipeline_failure_is_recorded_not_raised():
    # A real pipeline failure (git auth failure, Docker down, a timeout, etc.) must
    # not propagate as an unhandled 500: it should be caught, audited, and reflected
    # in the ApiChange row's status, rather than leaving the record stuck at
    # "received" with no trace of what happened.
    payload = json.loads(FIXTURE_BYTES)
    payload["id"] = f"evt_failure_{uuid.uuid4().hex[:12]}"
    payload_bytes = json.dumps(payload).encode()

    with patch("src.api.gateway.SecureSandbox") as mock_sandbox_cls, \
         patch("src.api.gateway.GitOpsClient") as mock_gitops_cls:
        mock_sandbox_cls.return_value.run_analysis.side_effect = RuntimeError("docker daemon unreachable")
        mock_gitops_cls.return_value.clone.return_value = "/tmp/fake-clone"

        response = client.post(
            "/webhooks/stripe",
            content=payload_bytes,
            headers={
                "X-Webhook-Signature": _signature(payload_bytes),
                "Content-Type": "application/json",
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert body["pipeline_status"] == "error"
    assert body["pr_url"] is None
    remediation_id = body["remediation_id"]

    session = get_session(_engine)
    try:
        record = session.query(ApiChange).filter_by(event_id=payload["id"]).one()
        assert record.status == "error"

        events = AuditLogger(session).get_events(remediation_id)
        event_types = [e.event_type for e in events]
        assert "pipeline_failed" in event_types
        failure_event = next(e for e in events if e.event_type == "pipeline_failed")
        assert "docker daemon unreachable" in failure_event.detail["error"]
    finally:
        session.close()
