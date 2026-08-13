import hashlib
import hmac
import json
import os
import subprocess
import uuid
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("JWT_SECRET", "test-secret")
os.environ.setdefault("STRIPE_WEBHOOK_SECRET", "stripe-secret")
os.environ.setdefault("GITHUB_TOKEN", "gh-token")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")


def _init_remote_with_payments_js(tmp_path: Path) -> Path:
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(remote)], check=True, capture_output=True)

    working = tmp_path / "seed"
    working.mkdir()
    subprocess.run(["git", "init", "-b", "main", str(working)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(working), "config", "user.email", "seed@example.com"], check=True)
    subprocess.run(["git", "-C", str(working), "config", "user.name", "Seed"], check=True)
    (working / "src").mkdir()
    (working / "src" / "payments.js").write_text("stripe.charges.create();\n")
    subprocess.run(["git", "-C", str(working), "add", "."], check=True)
    subprocess.run(["git", "-C", str(working), "commit", "-m", "initial"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(working), "remote", "add", "origin", str(remote)], check=True)
    subprocess.run(["git", "-C", str(working), "push", "origin", "main"], check=True, capture_output=True)
    return remote


def test_walking_skeleton_end_to_end(tmp_path, monkeypatch):
    remote = _init_remote_with_payments_js(tmp_path)
    monkeypatch.setenv("TARGET_REPO_URL", str(remote))
    monkeypatch.setenv("TARGET_REPO_FULL_NAME", "acme/widgets")
    monkeypatch.setenv("TARGET_FILE", "src/payments.js")

    # SecureSandbox.run_analysis is the one collaborator replaced with a fake here,
    # standing in for the Docker sandbox proven separately in Task 10 (test_sandbox.py).
    from src.container.sandbox import AnalysisResult
    fake_result = AnalysisResult(
        matches=[{"line": 1, "column": 0, "matched_text": "stripe.charges.create"}],
        codemod={
            "patched_code": "stripe.paymentIntents.create();\n",
            "diff": "diff --git a/src/payments.js b/src/payments.js",
            "applied_count": 1,
        },
        file_path="src/payments.js",
        error=None,
    )

    with patch("src.api.gateway.SecureSandbox") as mock_sandbox_cls, \
         patch("src.api.gateway.PRGenerator") as mock_pr_cls:
        mock_sandbox_cls.return_value.run_analysis.return_value = fake_result
        mock_pr_cls.return_value.create_pull_request.return_value = "https://github.com/acme/widgets/pull/99"

        from fastapi.testclient import TestClient
        from src.api.gateway import app

        client = TestClient(app)

        # Use a unique event id (rather than the shared fixture's hardcoded id) so this
        # test doesn't collide with the ApiChange.event_id unique constraint when run
        # alongside tests/integration/test_webhook_endpoint.py, which shares this same
        # process-wide in-memory DB via the gateway module's module-level engine.
        payload = json.loads(Path("fixtures/stripe_deprecation_event.json").read_text())
        payload["id"] = f"evt_e2e_{uuid.uuid4().hex[:12]}"
        payload_bytes = json.dumps(payload).encode()
        secret = os.environ["STRIPE_WEBHOOK_SECRET"]
        signature = "sha256=" + hmac.new(secret.encode(), payload_bytes, hashlib.sha256).hexdigest()

        response = client.post(
            "/webhooks/stripe",
            content=payload_bytes,
            headers={"X-Webhook-Signature": signature, "Content-Type": "application/json"},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["pipeline_status"] == "remediated"
    assert body["pr_url"] == "https://github.com/acme/widgets/pull/99"

    verify_dir = tmp_path / "verify"
    subprocess.run(
        ["git", "clone", "--branch", f"codeguardian/{payload['id']}", str(remote), str(verify_dir)],
        check=True,
        capture_output=True,
    )
    patched = (verify_dir / "src" / "payments.js").read_text()
    assert "paymentIntents" in patched
