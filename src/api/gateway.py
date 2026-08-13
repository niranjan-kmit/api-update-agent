import json
import uuid
from fastapi import FastAPI, Request, HTTPException
from sqlalchemy.exc import IntegrityError
from src.config import settings
from src.providers.webhook_security import WebhookSecurity
from src.providers.stripe_normalizer import normalize_stripe_event
from src.storage.db import get_engine, init_db, get_session
from src.storage.models import ApiChange
from src.storage.audit import AuditLogger
from src.container.sandbox import SecureSandbox
from src.orchestration.gitops_client import GitOpsClient
from src.orchestration.pr_generator import PRGenerator
from src.orchestration.pipeline import RemediationPipeline
from src.orchestration.repo_registry import get_repo_config_for_provider

app = FastAPI(title="CodeGuardian API")

_engine = get_engine(settings.database_url)
init_db(_engine)

_webhook_security = WebhookSecurity()

@app.get("/health")
async def health_check():
    return {"status": "healthy"}

@app.post("/webhooks/stripe")
async def stripe_webhook(request: Request):
    payload = await request.body()
    signature = request.headers.get("X-Webhook-Signature", "")

    session = get_session(_engine)
    try:
        remediation_id = str(uuid.uuid4())
        audit = AuditLogger(session)

        if not _webhook_security.verify(settings.stripe_webhook_secret, payload, signature):
            audit.log_event(remediation_id, "webhook_rejected", {"reason": "invalid_signature"})
            raise HTTPException(status_code=401, detail="Invalid signature")

        try:
            data = json.loads(payload)
            change = normalize_stripe_event(data)
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            audit.log_event(remediation_id, "webhook_malformed", {"error": str(exc)})
            raise HTTPException(status_code=400, detail="Malformed webhook payload")

        record = ApiChange(
            provider=change.provider,
            event_id=change.event_id,
            payload=change.raw_payload,
            status="received",
            remediation_id=remediation_id,
        )
        session.add(record)
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            audit.log_event(remediation_id, "duplicate_event", {"event_id": change.event_id})
            return {
                "status": "duplicate",
                "id": change.event_id,
                "remediation_id": remediation_id,
                "pipeline_status": None,
                "pr_url": None,
            }

        audit.log_event(remediation_id, "webhook_received", {"provider": change.provider, "event_id": change.event_id})

        try:
            repo_config = get_repo_config_for_provider(change.provider)
            sandbox = SecureSandbox(image=settings.sandbox_image)
            gitops_client = GitOpsClient(github_token=settings.github_token)
            pr_generator = PRGenerator(github_token=settings.github_token)
            pipeline = RemediationPipeline(sandbox, gitops_client, pr_generator, audit, session)

            result = pipeline.process(change, repo_config, remediation_id)
        except Exception as exc:
            audit.log_event(remediation_id, "pipeline_failed", {"error": str(exc)})
            record.status = "error"
            session.commit()
            return {
                "status": "received",
                "id": change.event_id,
                "remediation_id": remediation_id,
                "pipeline_status": "error",
                "pr_url": None,
            }

        record.status = result.status
        session.commit()

        return {
            "status": "received",
            "id": change.event_id,
            "remediation_id": remediation_id,
            "pipeline_status": result.status,
            "pr_url": result.pr_url,
        }
    finally:
        session.close()
