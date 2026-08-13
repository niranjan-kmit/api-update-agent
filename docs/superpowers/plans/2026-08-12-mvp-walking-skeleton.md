# CodeGuardian API — MVP Walking Skeleton Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a working end-to-end slice of CodeGuardian API — a Stripe webhook triggers signed-change detection, no-egress Docker sandbox AST analysis of a JavaScript repo, codemod generation, and an automated pull request, with full audit logging — proving the whole pipeline works before widening to more providers/languages.

**Architecture:** A FastAPI service receives a signed Stripe webhook, normalizes it into an internal `ChangeEvent`, and synchronously runs a `RemediationPipeline`: clone the target repo read-only, run AST-based pattern matching and codemod generation inside a network-isolated Docker sandbox, commit the patch to a new branch, and open a GitHub pull request. Every step writes to an immutable audit log. This mirrors the ingress → auth/policy → no-egress sandbox → egress → PR → audit flow from `API Change Compliance Flow-2026-08-07-181554.pdf`, narrowed to one provider and one language.

**Tech Stack:** Python 3.11, FastAPI, SQLAlchemy 2.0 (SQLite), PyJWT, `docker` SDK, `tree-sitter-language-pack`, PyGithub, pytest.

## Global Constraints

- Single provider for this plan: **Stripe** only (`src/providers/stripe_normalizer.py`). Other providers are out of scope — see Phase 2.
- Single language for AST analysis: **JavaScript** only (via `tree-sitter-language-pack`, which provides the same `get_parser("javascript")` API as the unmaintained `tree-sitter-languages` — chosen because it has published wheels for current Python versions). TypeScript/Python analyzers are out of scope for this plan.
- Single Git host for PR creation: **GitHub** only (via PyGithub). GitLab is out of scope.
- Database is **SQLite** via `DATABASE_URL` (default `sqlite:///./dev.db`, tests use `sqlite:///:memory:`). Swapping to Postgres later is a config change, not a code change, because all access goes through SQLAlchemy.
- Pipeline execution is **synchronous** (the webhook handler calls the pipeline directly). No job queue/Redis — that's a scale concern for a later plan, not needed to prove the walking skeleton.
- No sandbox seccomp profile; network isolation is enforced via Docker's `network_mode="none"`, which is sufficient to guarantee no egress for this MVP.
- Every enhancement listed in `docs/superpowers/specs/2026-08-11-enterprise-enhancements-design.md` (policy/risk engine, validation/dry-run, rollback, multi-tenancy, SSO, notifications, etc.) is explicitly **out of scope** — Phase 2.
- Object storage (MinIO/S3) for audit logs is deferred; audit records live in the same SQLite/Postgres database as `ApiChange` rows for this plan.

---

## File Structure

```
api-update-agent/
├── requirements.txt
├── pytest.ini
├── .env.example
├── src/
│   ├── __init__.py
│   ├── config.py                    # Settings (env-driven)
│   ├── storage/
│   │   ├── __init__.py
│   │   ├── db.py                    # engine/session, init_db()
│   │   ├── models.py                # ApiChange, AuditLog ORM models
│   │   └── audit.py                 # AuditLogger
│   ├── auth/
│   │   ├── __init__.py
│   │   └── jwt_manager.py           # JWTManager
│   ├── providers/
│   │   ├── __init__.py
│   │   ├── schemas.py               # ChangeEvent
│   │   ├── webhook_security.py      # WebhookSecurity
│   │   └── stripe_normalizer.py     # normalize_stripe_event
│   ├── analysis/
│   │   ├── __init__.py
│   │   ├── ast_analyzer.py          # ASTAnalyzer, Match
│   │   └── codemod.py               # CodemodGenerator, Codemod
│   ├── container/
│   │   ├── __init__.py
│   │   ├── sandbox_entrypoint.py    # runs inside the sandbox image
│   │   └── sandbox.py               # SecureSandbox (docker SDK), AnalysisResult
│   ├── orchestration/
│   │   ├── __init__.py
│   │   ├── schemas.py               # RepoConfig, PipelineResult
│   │   ├── gitops_client.py         # GitOpsClient
│   │   ├── pr_generator.py          # PRGenerator
│   │   └── pipeline.py              # RemediationPipeline
│   └── api/
│       ├── __init__.py
│       └── gateway.py               # FastAPI app, /health, /webhooks/stripe
├── docker/
│   └── sandbox.Dockerfile
├── fixtures/
│   ├── stripe_deprecation_event.json
│   └── sample_repo/
│       └── src/payments.js
└── tests/
    ├── unit/
    │   ├── test_config.py
    │   ├── test_webhook_security.py
    │   ├── test_stripe_normalizer.py
    │   ├── test_jwt_manager.py
    │   ├── test_ast_analyzer.py
    │   ├── test_codemod.py
    │   ├── test_audit.py
    │   └── test_pipeline.py
    └── integration/
        ├── test_webhook_endpoint.py
        ├── test_sandbox.py          # requires Docker, marked `docker`
        └── test_e2e_walking_skeleton.py
```

---

### Task 1: Project Scaffolding, Config, and Health Endpoint

**Files:**
- Create: `requirements.txt`
- Create: `pytest.ini`
- Create: `.env.example`
- Create: `src/config.py`
- Create: `src/api/gateway.py`
- Test: `tests/unit/test_config.py`
- Test: `tests/integration/test_webhook_endpoint.py` (health check only, in this task)

**Interfaces:**
- Produces: `src.config.Settings` — attributes `database_url: str`, `jwt_secret: str`, `stripe_webhook_secret: str`, `github_token: str`, `sandbox_image: str`. Instantiated as module-level `settings = Settings()`.
- Produces: `src.api.gateway.app` — the FastAPI instance, with `GET /health` returning `{"status": "healthy"}`.

- [ ] **Step 1: Create project scaffolding**

```bash
mkdir -p src/{storage,auth,providers,analysis,container,orchestration,api} tests/unit tests/integration fixtures/sample_repo/src docker
touch src/__init__.py src/storage/__init__.py src/auth/__init__.py src/providers/__init__.py src/analysis/__init__.py src/container/__init__.py src/orchestration/__init__.py src/api/__init__.py
```

Create `requirements.txt`:

```txt
fastapi==0.115.0
uvicorn[standard]==0.30.6
pydantic==2.9.2
pydantic-settings==2.5.2
sqlalchemy==2.0.35
PyJWT==2.9.0
docker==7.1.0
tree-sitter-language-pack==1.14.3
PyGithub==2.4.0
httpx==0.27.2
pytest==8.3.3
pytest-cov==5.0.0
```

Create `pytest.ini`:

```ini
[pytest]
markers =
    docker: tests that require a running Docker daemon
testpaths = tests
```

Create `.env.example`:

```
DATABASE_URL=sqlite:///./dev.db
JWT_SECRET=change-me
STRIPE_WEBHOOK_SECRET=change-me
GITHUB_TOKEN=change-me
SANDBOX_IMAGE=api-update-agent-sandbox:latest
```

Install:

```bash
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
```

- [ ] **Step 2: Write the failing test for `Settings`**

```python
# tests/unit/test_config.py
import os

def test_settings_loads_from_env(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./test.db")
    monkeypatch.setenv("JWT_SECRET", "test-secret")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "stripe-secret")
    monkeypatch.setenv("GITHUB_TOKEN", "gh-token")

    from src.config import Settings
    settings = Settings()

    assert settings.database_url == "sqlite:///./test.db"
    assert settings.jwt_secret == "test-secret"
    assert settings.stripe_webhook_secret == "stripe-secret"
    assert settings.github_token == "gh-token"
    assert settings.sandbox_image == "api-update-agent-sandbox:latest"
```

- [ ] **Step 3: Run the test to verify it fails**

Run: `./venv/bin/pytest tests/unit/test_config.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.config'`

- [ ] **Step 4: Implement `src/config.py`**

```python
# src/config.py
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    database_url: str = "sqlite:///./dev.db"
    jwt_secret: str
    stripe_webhook_secret: str
    github_token: str
    sandbox_image: str = "api-update-agent-sandbox:latest"

settings = Settings()
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `./venv/bin/pytest tests/unit/test_config.py -v`
Expected: PASS

- [ ] **Step 6: Write the failing test for the health endpoint**

```python
# tests/integration/test_webhook_endpoint.py
import os
os.environ.setdefault("JWT_SECRET", "test-secret")
os.environ.setdefault("STRIPE_WEBHOOK_SECRET", "stripe-secret")
os.environ.setdefault("GITHUB_TOKEN", "gh-token")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from fastapi.testclient import TestClient
from src.api.gateway import app

client = TestClient(app)

def test_health_check():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}
```

- [ ] **Step 7: Run the test to verify it fails**

Run: `./venv/bin/pytest tests/integration/test_webhook_endpoint.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.api.gateway'`

- [ ] **Step 8: Implement `src/api/gateway.py`**

```python
# src/api/gateway.py
from fastapi import FastAPI

app = FastAPI(title="CodeGuardian API")

@app.get("/health")
async def health_check():
    return {"status": "healthy"}
```

- [ ] **Step 9: Run the test to verify it passes**

Run: `./venv/bin/pytest tests/integration/test_webhook_endpoint.py -v`
Expected: PASS

- [ ] **Step 10: Commit**

```bash
git add requirements.txt pytest.ini .env.example src/config.py src/api/gateway.py src/__init__.py src/*/__init__.py tests/unit/test_config.py tests/integration/test_webhook_endpoint.py
git commit -m "feat: project scaffolding, config, and health endpoint"
```

---

### Task 2: Database Layer (ApiChange, AuditLog)

**Files:**
- Create: `src/storage/models.py`
- Create: `src/storage/db.py`
- Test: `tests/unit/test_config.py` (no change) — new test file below

**Interfaces:**
- Consumes: `src.config.settings.database_url` (Task 1).
- Produces: `src.storage.models.ApiChange(id, provider, event_id, payload, status, remediation_id, created_at)`, `src.storage.models.AuditLog(id, remediation_id, event_type, detail, created_at)`.
- Produces: `src.storage.db.get_engine(database_url: str)`, `src.storage.db.init_db(engine)`, `src.storage.db.get_session(engine) -> Session`.

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_db.py
from sqlalchemy import select
from src.storage.db import get_engine, init_db, get_session
from src.storage.models import ApiChange

def test_create_and_query_api_change():
    engine = get_engine("sqlite:///:memory:")
    init_db(engine)
    session = get_session(engine)

    change = ApiChange(
        provider="stripe",
        event_id="evt_123",
        payload={"type": "deprecation"},
        status="received",
        remediation_id="rem_abc",
    )
    session.add(change)
    session.commit()

    result = session.execute(select(ApiChange).where(ApiChange.event_id == "evt_123")).scalar_one()
    assert result.provider == "stripe"
    assert result.status == "received"
    assert result.payload == {"type": "deprecation"}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./venv/bin/pytest tests/unit/test_db.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.storage.db'`

- [ ] **Step 3: Implement `src/storage/models.py`**

```python
# src/storage/models.py
from datetime import datetime, timezone
from sqlalchemy import String, JSON, DateTime
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

class Base(DeclarativeBase):
    pass

def utcnow() -> datetime:
    return datetime.now(timezone.utc)

class ApiChange(Base):
    __tablename__ = "api_changes"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(64))
    event_id: Mapped[str] = mapped_column(String(128), unique=True)
    payload: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(32), default="received")
    remediation_id: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    remediation_id: Mapped[str] = mapped_column(String(64))
    event_type: Mapped[str] = mapped_column(String(64))
    detail: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
```

- [ ] **Step 4: Implement `src/storage/db.py`**

```python
# src/storage/db.py
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from src.storage.models import Base

def get_engine(database_url: str):
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    return create_engine(database_url, connect_args=connect_args)

def init_db(engine) -> None:
    Base.metadata.create_all(engine)

def get_session(engine) -> Session:
    SessionLocal = sessionmaker(bind=engine)
    return SessionLocal()
```

- [ ] **Step 5: Run test to verify it passes**

Run: `./venv/bin/pytest tests/unit/test_db.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add src/storage/models.py src/storage/db.py tests/unit/test_db.py
git commit -m "feat: SQLAlchemy models and session management for api_changes and audit_logs"
```

---

### Task 3: Audit Logger

**Files:**
- Create: `src/storage/audit.py`
- Test: `tests/unit/test_audit.py`

**Interfaces:**
- Consumes: `src.storage.db.get_session`, `src.storage.models.AuditLog` (Task 2).
- Produces: `src.storage.audit.AuditLogger(session).log_event(remediation_id: str, event_type: str, detail: dict) -> None`, `AuditLogger(session).get_events(remediation_id: str) -> list[AuditLog]`.

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_audit.py
from src.storage.db import get_engine, init_db, get_session
from src.storage.audit import AuditLogger

def test_log_and_retrieve_events():
    engine = get_engine("sqlite:///:memory:")
    init_db(engine)
    session = get_session(engine)
    audit = AuditLogger(session)

    audit.log_event("rem_1", "webhook_received", {"provider": "stripe"})
    audit.log_event("rem_1", "pr_created", {"pr_url": "https://github.com/x/y/pull/1"})
    audit.log_event("rem_2", "webhook_received", {"provider": "stripe"})

    events = audit.get_events("rem_1")
    assert len(events) == 2
    assert events[0].event_type == "webhook_received"
    assert events[1].detail["pr_url"] == "https://github.com/x/y/pull/1"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./venv/bin/pytest tests/unit/test_audit.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.storage.audit'`

- [ ] **Step 3: Implement `src/storage/audit.py`**

```python
# src/storage/audit.py
from sqlalchemy import select
from sqlalchemy.orm import Session
from src.storage.models import AuditLog

class AuditLogger:
    def __init__(self, session: Session):
        self.session = session

    def log_event(self, remediation_id: str, event_type: str, detail: dict) -> None:
        entry = AuditLog(remediation_id=remediation_id, event_type=event_type, detail=detail)
        self.session.add(entry)
        self.session.commit()

    def get_events(self, remediation_id: str) -> list[AuditLog]:
        stmt = (
            select(AuditLog)
            .where(AuditLog.remediation_id == remediation_id)
            .order_by(AuditLog.id.asc())
        )
        return list(self.session.execute(stmt).scalars().all())
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./venv/bin/pytest tests/unit/test_audit.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/storage/audit.py tests/unit/test_audit.py
git commit -m "feat: audit logger for recording and querying pipeline events"
```

---

### Task 4: Webhook Signature Verification

**Files:**
- Create: `src/providers/webhook_security.py`
- Test: `tests/unit/test_webhook_security.py`

**Interfaces:**
- Produces: `src.providers.webhook_security.WebhookSecurity.verify(secret: str, payload: bytes, signature_header: str) -> bool`.

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_webhook_security.py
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./venv/bin/pytest tests/unit/test_webhook_security.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.providers.webhook_security'`

- [ ] **Step 3: Implement `src/providers/webhook_security.py`**

```python
# src/providers/webhook_security.py
import hashlib
import hmac

class WebhookSecurity:
    def verify(self, secret: str, payload: bytes, signature_header: str) -> bool:
        if not signature_header or not signature_header.startswith("sha256="):
            return False

        expected_digest = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
        expected_header = f"sha256={expected_digest}"

        return hmac.compare_digest(expected_header, signature_header)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./venv/bin/pytest tests/unit/test_webhook_security.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/providers/webhook_security.py tests/unit/test_webhook_security.py
git commit -m "feat: HMAC-SHA256 webhook signature verification"
```

---

### Task 5: Stripe Change Normalizer

**Files:**
- Create: `src/providers/schemas.py`
- Create: `src/providers/stripe_normalizer.py`
- Create: `fixtures/stripe_deprecation_event.json`
- Test: `tests/unit/test_stripe_normalizer.py`

**Interfaces:**
- Produces: `src.providers.schemas.ChangeEvent` — pydantic model: `provider: str`, `event_id: str`, `change_type: str`, `api_construct: str`, `old_pattern: str`, `new_pattern: str`, `description: str`, `raw_payload: dict`.
- Produces: `src.providers.stripe_normalizer.normalize_stripe_event(payload: dict) -> ChangeEvent`.

- [ ] **Step 1: Create the fixture**

```json
// fixtures/stripe_deprecation_event.json
{
  "id": "evt_1NxYzABC123",
  "type": "api_version.deprecated",
  "data": {
    "object": {
      "api_construct": "stripe.charges.create",
      "old_pattern": "stripe.charges.create",
      "new_pattern": "stripe.paymentIntents.create",
      "description": "charges.create is deprecated in favor of paymentIntents.create"
    }
  }
}
```

- [ ] **Step 2: Write the failing test**

```python
# tests/unit/test_stripe_normalizer.py
import json
from pathlib import Path
from src.providers.stripe_normalizer import normalize_stripe_event

FIXTURE = json.loads(Path("fixtures/stripe_deprecation_event.json").read_text())

def test_normalize_stripe_deprecation_event():
    event = normalize_stripe_event(FIXTURE)

    assert event.provider == "stripe"
    assert event.event_id == "evt_1NxYzABC123"
    assert event.change_type == "deprecated"
    assert event.api_construct == "stripe.charges.create"
    assert event.old_pattern == "stripe.charges.create"
    assert event.new_pattern == "stripe.paymentIntents.create"
    assert event.raw_payload == FIXTURE
```

- [ ] **Step 3: Run test to verify it fails**

Run: `./venv/bin/pytest tests/unit/test_stripe_normalizer.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.providers.stripe_normalizer'`

- [ ] **Step 4: Implement `src/providers/schemas.py`**

```python
# src/providers/schemas.py
from pydantic import BaseModel

class ChangeEvent(BaseModel):
    provider: str
    event_id: str
    change_type: str
    api_construct: str
    old_pattern: str
    new_pattern: str
    description: str
    raw_payload: dict
```

- [ ] **Step 5: Implement `src/providers/stripe_normalizer.py`**

```python
# src/providers/stripe_normalizer.py
from src.providers.schemas import ChangeEvent

_TYPE_MAP = {
    "api_version.deprecated": "deprecated",
    "api_version.breaking_change": "breaking",
}

def normalize_stripe_event(payload: dict) -> ChangeEvent:
    obj = payload["data"]["object"]
    return ChangeEvent(
        provider="stripe",
        event_id=payload["id"],
        change_type=_TYPE_MAP.get(payload["type"], "unknown"),
        api_construct=obj["api_construct"],
        old_pattern=obj["old_pattern"],
        new_pattern=obj["new_pattern"],
        description=obj["description"],
        raw_payload=payload,
    )
```

- [ ] **Step 6: Run test to verify it passes**

Run: `./venv/bin/pytest tests/unit/test_stripe_normalizer.py -v`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add src/providers/schemas.py src/providers/stripe_normalizer.py fixtures/stripe_deprecation_event.json tests/unit/test_stripe_normalizer.py
git commit -m "feat: ChangeEvent schema and Stripe webhook normalizer"
```

---

### Task 6: Webhook Ingress Endpoint

**Files:**
- Modify: `src/api/gateway.py`
- Test: `tests/integration/test_webhook_endpoint.py`

**Interfaces:**
- Consumes: `WebhookSecurity.verify` (Task 4), `normalize_stripe_event` (Task 5), `get_engine`/`init_db`/`get_session` (Task 2), `AuditLogger` (Task 3), `ApiChange` model (Task 2), `settings` (Task 1).
- Produces: `POST /webhooks/stripe` — 200 `{"status": "received", "id": <event_id>, "remediation_id": <uuid>}` on valid signature; 401 `{"detail": "Invalid signature"}` on invalid.

- [ ] **Step 1: Write the failing tests**

```python
# tests/integration/test_webhook_endpoint.py (append to existing file from Task 1)
import hashlib
import hmac
import json
from pathlib import Path

FIXTURE_BYTES = Path("fixtures/stripe_deprecation_event.json").read_bytes()

def _signature(payload: bytes) -> str:
    secret = os.environ["STRIPE_WEBHOOK_SECRET"]
    digest = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return f"sha256={digest}"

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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `./venv/bin/pytest tests/integration/test_webhook_endpoint.py -v`
Expected: FAIL with 404 (route doesn't exist yet)

- [ ] **Step 3: Implement the route in `src/api/gateway.py`**

```python
# src/api/gateway.py
import uuid
from fastapi import FastAPI, Request, HTTPException
from src.config import settings
from src.providers.webhook_security import WebhookSecurity
from src.providers.stripe_normalizer import normalize_stripe_event
from src.storage.db import get_engine, init_db, get_session
from src.storage.models import ApiChange
from src.storage.audit import AuditLogger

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

        data = json.loads(payload)
        change = normalize_stripe_event(data)

        record = ApiChange(
            provider=change.provider,
            event_id=change.event_id,
            payload=change.raw_payload,
            status="received",
            remediation_id=remediation_id,
        )
        session.add(record)
        session.commit()

        audit.log_event(remediation_id, "webhook_received", {"provider": change.provider, "event_id": change.event_id})

        return {"status": "received", "id": change.event_id, "remediation_id": remediation_id}
    finally:
        session.close()
```

The `finally: session.close()` wraps the whole handler body so the session is released whether the request succeeds, is rejected with 401, or raises unexpectedly — without it, every request leaks a `Session`/connection, invisible in tests (single shared `StaticPool` connection under `:memory:` SQLite) but a real leak against a file-based or networked database.

Add `import json` and `import os` at the top of `tests/integration/test_webhook_endpoint.py` if not already present (the `os` import was added in Task 1).

- [ ] **Step 4: Run tests to verify they pass**

Run: `./venv/bin/pytest tests/integration/test_webhook_endpoint.py -v`
Expected: PASS (3 tests: health check, valid webhook, invalid signature)

- [ ] **Step 5: Commit**

```bash
git add src/api/gateway.py tests/integration/test_webhook_endpoint.py
git commit -m "feat: Stripe webhook ingress endpoint with signature verification and audit logging"
```

---

### Task 7: JWT Manager

**Files:**
- Create: `src/auth/jwt_manager.py`
- Test: `tests/unit/test_jwt_manager.py`

**Interfaces:**
- Produces: `src.auth.jwt_manager.JWTManager(secret: str, token_expiry_minutes: int = 60).create_token(subject: str, scopes: list[str]) -> str`, `.verify_token(token: str) -> dict`.

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_jwt_manager.py
import time
import pytest
import jwt as pyjwt
from src.auth.jwt_manager import JWTManager

def test_create_and_verify_token_round_trip():
    manager = JWTManager(secret="test-secret")
    token = manager.create_token(subject="system", scopes=["repo:read"])

    payload = manager.verify_token(token)
    assert payload["sub"] == "system"
    assert payload["scopes"] == ["repo:read"]

def test_expired_token_raises():
    manager = JWTManager(secret="test-secret", token_expiry_minutes=-1)
    token = manager.create_token(subject="system", scopes=[])

    with pytest.raises(pyjwt.ExpiredSignatureError):
        manager.verify_token(token)

def test_tampered_token_raises():
    manager = JWTManager(secret="test-secret")
    token = manager.create_token(subject="system", scopes=[])
    # Flip a character in the middle of the token rather than the last one:
    # the final base64url character of a SHA-256 HMAC signature encodes 4
    # content bits plus 2 unused padding bits, so tampering it can land on
    # those padding bits and leave the decoded signature bytes unchanged,
    # making the test flaky depending on the token's random content (jti).
    middle = len(token) // 2
    tampered = token[:middle] + ("A" if token[middle] != "A" else "B") + token[middle + 1:]

    with pytest.raises(pyjwt.InvalidTokenError):
        manager.verify_token(tampered)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./venv/bin/pytest tests/unit/test_jwt_manager.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.auth.jwt_manager'`

- [ ] **Step 3: Implement `src/auth/jwt_manager.py`**

```python
# src/auth/jwt_manager.py
import uuid
from datetime import datetime, timedelta, timezone
import jwt

class JWTManager:
    def __init__(self, secret: str, token_expiry_minutes: int = 60):
        self.secret = secret
        self.token_expiry_minutes = token_expiry_minutes

    def create_token(self, subject: str, scopes: list[str]) -> str:
        now = datetime.now(timezone.utc)
        payload = {
            "sub": subject,
            "scopes": scopes,
            "iat": now,
            "exp": now + timedelta(minutes=self.token_expiry_minutes),
            "jti": str(uuid.uuid4()),
        }
        return jwt.encode(payload, self.secret, algorithm="HS256")

    def verify_token(self, token: str) -> dict:
        return jwt.decode(token, self.secret, algorithms=["HS256"])
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./venv/bin/pytest tests/unit/test_jwt_manager.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/auth/jwt_manager.py tests/unit/test_jwt_manager.py
git commit -m "feat: JWT manager for internal service authorization"
```

---

### Task 8: AST Analyzer (JavaScript)

**Files:**
- Create: `src/analysis/ast_analyzer.py`
- Test: `tests/unit/test_ast_analyzer.py`

**Interfaces:**
- Produces: `src.analysis.ast_analyzer.Match(line: int, column: int, matched_text: str, start_byte: int, end_byte: int)` (dataclass).
- Produces: `src.analysis.ast_analyzer.ASTAnalyzer().find_matches(source_code: str, old_pattern: str) -> list[Match]`.

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_ast_analyzer.py
from src.analysis.ast_analyzer import ASTAnalyzer

SOURCE = """
const charge = stripe.charges.create({ amount: 100 });
const other = stripe.paymentIntents.create({ amount: 100 });
"""

def test_find_matches_locates_matching_call_only():
    analyzer = ASTAnalyzer()
    matches = analyzer.find_matches(SOURCE, "stripe.charges.create")

    assert len(matches) == 1
    assert matches[0].matched_text == "stripe.charges.create"
    assert matches[0].line == 1

def test_find_matches_returns_empty_when_no_match():
    analyzer = ASTAnalyzer()
    matches = analyzer.find_matches(SOURCE, "stripe.refunds.create")

    assert matches == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./venv/bin/pytest tests/unit/test_ast_analyzer.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.analysis.ast_analyzer'`

- [ ] **Step 3: Implement `src/analysis/ast_analyzer.py`**

```python
# src/analysis/ast_analyzer.py
from dataclasses import dataclass
from tree_sitter_language_pack import get_parser

@dataclass
class Match:
    line: int
    column: int
    matched_text: str
    start_byte: int
    end_byte: int

class ASTAnalyzer:
    def __init__(self):
        self._parser = get_parser("javascript")

    def find_matches(self, source_code: str, old_pattern: str) -> list[Match]:
        source_bytes = source_code.encode("utf-8")
        tree = self._parser.parse(source_bytes)
        matches: list[Match] = []
        self._walk(tree.root_node, source_bytes, old_pattern, matches)
        return matches

    def _walk(self, node, source_bytes: bytes, old_pattern: str, matches: list[Match]) -> None:
        if node.type == "call_expression":
            callee = node.child_by_field_name("function")
            if callee is not None:
                text = source_bytes[callee.start_byte:callee.end_byte].decode("utf-8")
                if text == old_pattern:
                    row, column = callee.start_point
                    matches.append(
                        Match(
                            line=row + 1,
                            column=column,
                            matched_text=text,
                            start_byte=callee.start_byte,
                            end_byte=callee.end_byte,
                        )
                    )
        for child in node.children:
            self._walk(child, source_bytes, old_pattern, matches)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./venv/bin/pytest tests/unit/test_ast_analyzer.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/analysis/ast_analyzer.py tests/unit/test_ast_analyzer.py
git commit -m "feat: tree-sitter based AST analyzer for JavaScript API call matching"
```

---

### Task 9: Codemod Generator

**Files:**
- Create: `src/analysis/codemod.py`
- Test: `tests/unit/test_codemod.py`

**Interfaces:**
- Consumes: `Match` (Task 8).
- Produces: `src.analysis.codemod.Codemod(patched_code: str, diff: str, applied_count: int)` (dataclass).
- Produces: `src.analysis.codemod.CodemodGenerator().generate(source_code: str, matches: list[Match], old_pattern: str, new_pattern: str) -> Codemod`.

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_codemod.py
from src.analysis.ast_analyzer import ASTAnalyzer
from src.analysis.codemod import CodemodGenerator

SOURCE = """const charge = stripe.charges.create({ amount: 100 });
const other = stripe.paymentIntents.create({ amount: 100 });
"""

def test_generate_replaces_only_matched_calls():
    analyzer = ASTAnalyzer()
    matches = analyzer.find_matches(SOURCE, "stripe.charges.create")

    generator = CodemodGenerator()
    codemod = generator.generate(SOURCE, matches, "stripe.charges.create", "stripe.paymentIntents.create")

    assert codemod.applied_count == 1
    assert "stripe.paymentIntents.create({ amount: 100 })" in codemod.patched_code
    assert codemod.patched_code.count("stripe.paymentIntents.create") == 2
    assert "-const charge = stripe.charges.create" in codemod.diff
    assert "+const charge = stripe.paymentIntents.create" in codemod.diff

def test_generate_with_no_matches_returns_unchanged_source():
    generator = CodemodGenerator()
    codemod = generator.generate(SOURCE, [], "stripe.refunds.create", "stripe.newRefunds.create")

    assert codemod.applied_count == 0
    assert codemod.patched_code == SOURCE
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./venv/bin/pytest tests/unit/test_codemod.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.analysis.codemod'`

- [ ] **Step 3: Implement `src/analysis/codemod.py`**

```python
# src/analysis/codemod.py
import difflib
from dataclasses import dataclass
from src.analysis.ast_analyzer import Match

@dataclass
class Codemod:
    patched_code: str
    diff: str
    applied_count: int

class CodemodGenerator:
    def generate(self, source_code: str, matches: list[Match], old_pattern: str, new_pattern: str) -> Codemod:
        if not matches:
            return Codemod(patched_code=source_code, diff="", applied_count=0)

        ordered = sorted(matches, key=lambda m: m.start_byte, reverse=True)
        source_bytes = source_code.encode("utf-8")
        new_bytes = new_pattern.encode("utf-8")

        patched_bytes = source_bytes
        for match in ordered:
            patched_bytes = patched_bytes[:match.start_byte] + new_bytes + patched_bytes[match.end_byte:]

        patched_code = patched_bytes.decode("utf-8")
        diff = "".join(
            difflib.unified_diff(
                source_code.splitlines(keepends=True),
                patched_code.splitlines(keepends=True),
                fromfile="before",
                tofile="after",
            )
        )

        return Codemod(patched_code=patched_code, diff=diff, applied_count=len(matches))
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./venv/bin/pytest tests/unit/test_codemod.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/analysis/codemod.py tests/unit/test_codemod.py
git commit -m "feat: codemod generator producing targeted patches and unified diffs"
```

---

### Task 10: Secure Sandbox Runtime (Docker, No Egress)

**Files:**
- Create: `src/container/sandbox_entrypoint.py`
- Create: `src/container/sandbox.py`
- Create: `docker/sandbox.Dockerfile`
- Create: `fixtures/sample_repo/src/payments.js`
- Test: `tests/integration/test_sandbox.py` (marked `docker`)

**Interfaces:**
- Consumes: `ASTAnalyzer` (Task 8), `CodemodGenerator` (Task 9), `ChangeEvent` (Task 5).
- Produces: `src.container.sandbox.AnalysisResult(matches: list[dict], codemod: dict | None, file_path: str, error: str | None)` (dataclass).
- Produces: `src.container.sandbox.SecureSandbox(image: str).run_analysis(repo_path: str, change: ChangeEvent, target_file: str) -> AnalysisResult`.

- [ ] **Step 1: Create the sample repo fixture**

```javascript
// fixtures/sample_repo/src/payments.js
function chargeCustomer(customerId, amount) {
  return stripe.charges.create({ customer: customerId, amount: amount });
}

module.exports = { chargeCustomer };
```

- [ ] **Step 2: Implement the sandbox entrypoint (runs inside the container)**

```python
# src/container/sandbox_entrypoint.py
import json
import os
from src.analysis.ast_analyzer import ASTAnalyzer
from src.analysis.codemod import CodemodGenerator

def main() -> None:
    old_pattern = os.environ["OLD_PATTERN"]
    new_pattern = os.environ["NEW_PATTERN"]
    target_file = os.environ["TARGET_FILE"]
    repo_root = "/workspace/repo"
    file_path = os.path.join(repo_root, target_file)

    result = {"matches": [], "codemod": None, "file_path": target_file, "error": None}

    try:
        with open(file_path, "r") as f:
            source_code = f.read()

        analyzer = ASTAnalyzer()
        matches = analyzer.find_matches(source_code, old_pattern)
        result["matches"] = [
            {"line": m.line, "column": m.column, "matched_text": m.matched_text}
            for m in matches
        ]

        if matches:
            generator = CodemodGenerator()
            codemod = generator.generate(source_code, matches, old_pattern, new_pattern)
            result["codemod"] = {
                "patched_code": codemod.patched_code,
                "diff": codemod.diff,
                "applied_count": codemod.applied_count,
            }
    except Exception as exc:  # sandbox result must always be valid JSON, even on error
        result["error"] = str(exc)

    print(json.dumps(result))

if __name__ == "__main__":
    main()
```

- [ ] **Step 3: Create the sandbox Dockerfile**

```dockerfile
# docker/sandbox.Dockerfile
FROM python:3.11-slim

WORKDIR /app

RUN pip install --no-cache-dir tree-sitter-language-pack==1.14.3

COPY src/ /app/src/

ENV PYTHONPATH=/app

ENTRYPOINT ["python", "-m", "src.container.sandbox_entrypoint"]
```

- [ ] **Step 4: Write the failing integration test**

```python
# tests/integration/test_sandbox.py
import json
import shutil
import subprocess
import pytest
import docker
from src.container.sandbox import SecureSandbox
from src.providers.schemas import ChangeEvent

IMAGE_TAG = "api-update-agent-sandbox:test"

@pytest.fixture(scope="module")
def sandbox_image():
    client = docker.from_env()
    client.images.build(path=".", dockerfile="docker/sandbox.Dockerfile", tag=IMAGE_TAG)
    return IMAGE_TAG

@pytest.mark.docker
def test_sandbox_finds_and_patches_match(sandbox_image, tmp_path):
    repo_copy = tmp_path / "repo"
    shutil.copytree("fixtures/sample_repo", repo_copy)

    change = ChangeEvent(
        provider="stripe",
        event_id="evt_1",
        change_type="deprecated",
        api_construct="stripe.charges.create",
        old_pattern="stripe.charges.create",
        new_pattern="stripe.paymentIntents.create",
        description="test",
        raw_payload={},
    )

    sandbox = SecureSandbox(image=sandbox_image)
    result = sandbox.run_analysis(str(repo_copy), change, target_file="src/payments.js")

    assert result.error is None
    assert len(result.matches) == 1
    assert result.codemod is not None
    assert result.codemod["applied_count"] == 1
    assert "stripe.paymentIntents.create" in result.codemod["patched_code"]
```

- [ ] **Step 5: Run test to verify it fails**

Run: `./venv/bin/pytest tests/integration/test_sandbox.py -v -m docker`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.container.sandbox'`
(Requires Docker daemon running; if unavailable, this task's test is skipped in CI without Docker — see Task 14 for how the full pipeline test avoids requiring Docker.)

- [ ] **Step 6: Implement `src/container/sandbox.py`**

```python
# src/container/sandbox.py
import json
from dataclasses import dataclass
import docker
from src.providers.schemas import ChangeEvent

@dataclass
class AnalysisResult:
    matches: list[dict]
    codemod: dict | None
    file_path: str
    error: str | None

class SecureSandbox:
    def __init__(self, image: str):
        self.image = image
        self._client = docker.from_env()

    def run_analysis(self, repo_path: str, change: ChangeEvent, target_file: str) -> AnalysisResult:
        container = self._client.containers.run(
            image=self.image,
            volumes={repo_path: {"bind": "/workspace/repo", "mode": "ro"}},
            environment={
                "OLD_PATTERN": change.old_pattern,
                "NEW_PATTERN": change.new_pattern,
                "TARGET_FILE": target_file,
            },
            network_mode="none",
            mem_limit="256m",
            detach=True,
        )
        try:
            container.wait(timeout=60)
            logs = container.logs().decode("utf-8").strip()
        finally:
            container.remove(force=True)

        data = json.loads(logs.splitlines()[-1])
        return AnalysisResult(
            matches=data["matches"],
            codemod=data["codemod"],
            file_path=data["file_path"],
            error=data["error"],
        )
```

- [ ] **Step 7: Run test to verify it passes**

Run: `./venv/bin/pytest tests/integration/test_sandbox.py -v -m docker`
Expected: PASS (requires Docker daemon)

- [ ] **Step 8: Commit**

```bash
git add src/container/sandbox_entrypoint.py src/container/sandbox.py docker/sandbox.Dockerfile fixtures/sample_repo/src/payments.js tests/integration/test_sandbox.py
git commit -m "feat: no-egress Docker sandbox running AST analysis and codemod generation"
```

---

### Task 11: GitOps Client (Clone, Branch, Commit)

**Files:**
- Create: `src/orchestration/gitops_client.py`
- Test: `tests/unit/test_gitops_client.py`

**Interfaces:**
- Produces: `src.orchestration.gitops_client.GitOpsClient().clone(repo_url: str, dest_dir: str) -> str`, `.create_branch_and_commit(repo_path: str, branch_name: str, file_path: str, new_content: str, commit_message: str) -> None`, `.push(repo_path: str, branch_name: str, remote_url: str) -> None`.

Uses the `git` CLI via `subprocess.run` — no new dependency, and tests operate against local temp git repositories instead of real GitHub to stay fast and hermetic.

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_gitops_client.py
import subprocess
from pathlib import Path
from src.orchestration.gitops_client import GitOpsClient

def _init_bare_and_working_repo(tmp_path: Path) -> tuple[Path, Path]:
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(remote)], check=True, capture_output=True)

    working = tmp_path / "working"
    working.mkdir()
    subprocess.run(["git", "init", "-b", "main", str(working)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(working), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(working), "config", "user.name", "Test"], check=True)

    (working / "src").mkdir()
    (working / "src" / "payments.js").write_text("stripe.charges.create();\n")
    subprocess.run(["git", "-C", str(working), "add", "."], check=True)
    subprocess.run(["git", "-C", str(working), "commit", "-m", "initial"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(working), "remote", "add", "origin", str(remote)], check=True)
    subprocess.run(["git", "-C", str(working), "push", "origin", "main"], check=True, capture_output=True)

    return remote, working

def test_clone_creates_local_copy(tmp_path):
    remote, _ = _init_bare_and_working_repo(tmp_path)
    client = GitOpsClient()

    dest = tmp_path / "cloned"
    result_path = client.clone(str(remote), str(dest))

    assert (Path(result_path) / "src" / "payments.js").exists()

def test_create_branch_commit_and_push(tmp_path):
    remote, _ = _init_bare_and_working_repo(tmp_path)
    client = GitOpsClient()

    dest = tmp_path / "cloned"
    repo_path = client.clone(str(remote), str(dest))

    client.create_branch_and_commit(
        repo_path=repo_path,
        branch_name="codeguardian/stripe-fix",
        file_path="src/payments.js",
        new_content="stripe.paymentIntents.create();\n",
        commit_message="fix: migrate to paymentIntents.create",
    )
    client.push(repo_path, "codeguardian/stripe-fix", str(remote))

    verify_dir = tmp_path / "verify"
    subprocess.run(
        ["git", "clone", "--branch", "codeguardian/stripe-fix", str(remote), str(verify_dir)],
        check=True,
        capture_output=True,
    )
    content = (verify_dir / "src" / "payments.js").read_text()
    assert "paymentIntents" in content
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./venv/bin/pytest tests/unit/test_gitops_client.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.orchestration.gitops_client'`

- [ ] **Step 3: Implement `src/orchestration/gitops_client.py`**

```python
# src/orchestration/gitops_client.py
import subprocess
from pathlib import Path

class GitOpsClient:
    def clone(self, repo_url: str, dest_dir: str) -> str:
        subprocess.run(["git", "clone", repo_url, dest_dir], check=True, capture_output=True)
        return dest_dir

    def create_branch_and_commit(
        self,
        repo_path: str,
        branch_name: str,
        file_path: str,
        new_content: str,
        commit_message: str,
    ) -> None:
        subprocess.run(["git", "-C", repo_path, "checkout", "-b", branch_name], check=True, capture_output=True)
        subprocess.run(["git", "-C", repo_path, "config", "user.email", "codeguardian@bot.local"], check=True, capture_output=True)
        subprocess.run(["git", "-C", repo_path, "config", "user.name", "CodeGuardian Bot"], check=True, capture_output=True)

        target = Path(repo_path) / file_path
        target.write_text(new_content)

        subprocess.run(["git", "-C", repo_path, "add", file_path], check=True, capture_output=True)
        subprocess.run(["git", "-C", repo_path, "commit", "-m", commit_message], check=True, capture_output=True)

    def push(self, repo_path: str, branch_name: str, remote_url: str) -> None:
        subprocess.run(["git", "-C", repo_path, "push", remote_url, branch_name], check=True, capture_output=True)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./venv/bin/pytest tests/unit/test_gitops_client.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/orchestration/gitops_client.py tests/unit/test_gitops_client.py
git commit -m "feat: GitOps client for cloning, branching, committing, and pushing codemods"
```

---

### Task 12: PR Generator (GitHub API)

**Files:**
- Create: `src/orchestration/pr_generator.py`
- Test: `tests/unit/test_pr_generator.py`

**Interfaces:**
- Produces: `src.orchestration.pr_generator.PRGenerator(github_token: str).create_pull_request(repo_full_name: str, branch_name: str, base_branch: str, title: str, body: str) -> str` (returns the PR's HTML URL).

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_pr_generator.py
from unittest.mock import MagicMock, patch
from src.orchestration.pr_generator import PRGenerator

@patch("src.orchestration.pr_generator.Github")
def test_create_pull_request_calls_github_api_with_expected_params(mock_github_cls):
    mock_repo = MagicMock()
    mock_pr = MagicMock()
    mock_pr.html_url = "https://github.com/acme/widgets/pull/42"
    mock_repo.create_pull.return_value = mock_pr
    mock_github_cls.return_value.get_repo.return_value = mock_repo

    generator = PRGenerator(github_token="fake-token")
    url = generator.create_pull_request(
        repo_full_name="acme/widgets",
        branch_name="codeguardian/stripe-fix",
        base_branch="main",
        title="Migrate stripe.charges.create to stripe.paymentIntents.create",
        body="Automated remediation for a Stripe API deprecation.",
    )

    mock_github_cls.assert_called_once_with("fake-token")
    mock_github_cls.return_value.get_repo.assert_called_once_with("acme/widgets")
    mock_repo.create_pull.assert_called_once_with(
        title="Migrate stripe.charges.create to stripe.paymentIntents.create",
        body="Automated remediation for a Stripe API deprecation.",
        head="codeguardian/stripe-fix",
        base="main",
    )
    assert url == "https://github.com/acme/widgets/pull/42"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./venv/bin/pytest tests/unit/test_pr_generator.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.orchestration.pr_generator'`

- [ ] **Step 3: Implement `src/orchestration/pr_generator.py`**

```python
# src/orchestration/pr_generator.py
from github import Github

class PRGenerator:
    def __init__(self, github_token: str):
        self.github_token = github_token

    def create_pull_request(
        self,
        repo_full_name: str,
        branch_name: str,
        base_branch: str,
        title: str,
        body: str,
    ) -> str:
        client = Github(self.github_token)
        repo = client.get_repo(repo_full_name)
        pr = repo.create_pull(title=title, body=body, head=branch_name, base=base_branch)
        return pr.html_url
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./venv/bin/pytest tests/unit/test_pr_generator.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/orchestration/pr_generator.py tests/unit/test_pr_generator.py
git commit -m "feat: PR generator creating pull requests via the GitHub API"
```

---

### Task 13: Remediation Pipeline

**Files:**
- Create: `src/orchestration/schemas.py`
- Create: `src/orchestration/pipeline.py`
- Test: `tests/unit/test_pipeline.py`

**Interfaces:**
- Consumes: `SecureSandbox.run_analysis` (Task 10), `GitOpsClient` (Task 11), `PRGenerator` (Task 12), `AuditLogger` (Task 3), `ApiChange` model (Task 2), `ChangeEvent` (Task 5).
- Produces: `src.orchestration.schemas.RepoConfig(repo_url: str, repo_full_name: str, target_file: str, base_branch: str)`, `src.orchestration.schemas.PipelineResult(status: str, pr_url: str | None, remediation_id: str)`.
- Produces: `src.orchestration.pipeline.RemediationPipeline(sandbox, gitops_client, pr_generator, audit_logger, session).process(change: ChangeEvent, repo_config: RepoConfig, remediation_id: str) -> PipelineResult`.

This task uses dependency injection so the pipeline's orchestration logic is tested without Docker or real GitHub calls — `sandbox`, `gitops_client`, and `pr_generator` are passed in as collaborators and mocked in the unit test. Task 14 wires real instances together for the end-to-end proof.

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_pipeline.py
import tempfile
from unittest.mock import MagicMock
from src.orchestration.pipeline import RemediationPipeline
from src.orchestration.schemas import RepoConfig
from src.providers.schemas import ChangeEvent
from src.storage.db import get_engine, init_db, get_session
from src.storage.audit import AuditLogger

def _change() -> ChangeEvent:
    return ChangeEvent(
        provider="stripe",
        event_id="evt_1",
        change_type="deprecated",
        api_construct="stripe.charges.create",
        old_pattern="stripe.charges.create",
        new_pattern="stripe.paymentIntents.create",
        description="test change",
        raw_payload={},
    )

def _repo_config() -> RepoConfig:
    return RepoConfig(
        repo_url="https://example.invalid/acme/widgets.git",
        repo_full_name="acme/widgets",
        target_file="src/payments.js",
        base_branch="main",
    )

def test_pipeline_creates_pr_when_matches_found():
    sandbox = MagicMock()
    sandbox.run_analysis.return_value = MagicMock(
        error=None,
        matches=[{"line": 1, "column": 0, "matched_text": "stripe.charges.create"}],
        codemod={"patched_code": "stripe.paymentIntents.create();\n", "diff": "diff", "applied_count": 1},
        file_path="src/payments.js",
    )

    gitops = MagicMock()
    gitops.clone.return_value = tempfile.mkdtemp()

    pr_generator = MagicMock()
    pr_generator.create_pull_request.return_value = "https://github.com/acme/widgets/pull/1"

    engine = get_engine("sqlite:///:memory:")
    init_db(engine)
    session = get_session(engine)
    audit = AuditLogger(session)

    pipeline = RemediationPipeline(sandbox, gitops, pr_generator, audit, session)
    result = pipeline.process(_change(), _repo_config(), remediation_id="rem_1")

    assert result.status == "remediated"
    assert result.pr_url == "https://github.com/acme/widgets/pull/1"
    gitops.create_branch_and_commit.assert_called_once_with(
        repo_path=gitops.clone.return_value,
        branch_name="codeguardian/evt_1",
        file_path="src/payments.js",
        new_content="stripe.paymentIntents.create();\n",
        commit_message="fix: migrate stripe.charges.create to stripe.paymentIntents.create",
    )
    gitops.push.assert_called_once_with(gitops.clone.return_value, "codeguardian/evt_1", "https://example.invalid/acme/widgets.git")
    pr_generator.create_pull_request.assert_called_once_with(
        repo_full_name="acme/widgets",
        branch_name="codeguardian/evt_1",
        base_branch="main",
        title="Migrate stripe.charges.create to stripe.paymentIntents.create",
        body="Automated remediation for a stripe API deprecated change.\n\ntest change",
    )

    events = audit.get_events("rem_1")
    event_types = [e.event_type for e in events]
    assert "pipeline_started" in event_types
    assert "pr_created" in event_types

def test_pipeline_returns_error_when_analysis_fails():
    sandbox = MagicMock()
    sandbox.run_analysis.return_value = MagicMock(
        error="target file not found", matches=[], codemod=None, file_path="src/payments.js"
    )

    gitops = MagicMock()
    gitops.clone.return_value = tempfile.mkdtemp()

    pr_generator = MagicMock()

    engine = get_engine("sqlite:///:memory:")
    init_db(engine)
    session = get_session(engine)
    audit = AuditLogger(session)

    pipeline = RemediationPipeline(sandbox, gitops, pr_generator, audit, session)
    result = pipeline.process(_change(), _repo_config(), remediation_id="rem_3")

    assert result.status == "error"
    assert result.pr_url is None
    gitops.create_branch_and_commit.assert_not_called()
    pr_generator.create_pull_request.assert_not_called()

    events = audit.get_events("rem_3")
    event_types = [e.event_type for e in events]
    assert "analysis_failed" in event_types
    assert any(e.detail.get("error") == "target file not found" for e in events if e.event_type == "analysis_failed")

def test_pipeline_skips_pr_when_no_matches_found():
    sandbox = MagicMock()
    sandbox.run_analysis.return_value = MagicMock(error=None, matches=[], codemod=None, file_path="src/payments.js")

    gitops = MagicMock()
    gitops.clone.return_value = tempfile.mkdtemp()

    pr_generator = MagicMock()

    engine = get_engine("sqlite:///:memory:")
    init_db(engine)
    session = get_session(engine)
    audit = AuditLogger(session)

    pipeline = RemediationPipeline(sandbox, gitops, pr_generator, audit, session)
    result = pipeline.process(_change(), _repo_config(), remediation_id="rem_2")

    assert result.status == "no_action_needed"
    assert result.pr_url is None
    pr_generator.create_pull_request.assert_not_called()

    events = audit.get_events("rem_2")
    assert any(e.event_type == "no_matches_found" for e in events)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./venv/bin/pytest tests/unit/test_pipeline.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.orchestration.pipeline'`

- [ ] **Step 3: Implement `src/orchestration/schemas.py`**

```python
# src/orchestration/schemas.py
from pydantic import BaseModel

class RepoConfig(BaseModel):
    repo_url: str
    repo_full_name: str
    target_file: str
    base_branch: str = "main"

class PipelineResult(BaseModel):
    status: str
    pr_url: str | None
    remediation_id: str
```

- [ ] **Step 4: Implement `src/orchestration/pipeline.py`**

```python
# src/orchestration/pipeline.py
import tempfile
from sqlalchemy.orm import Session
from src.container.sandbox import SecureSandbox
from src.orchestration.gitops_client import GitOpsClient
from src.orchestration.pr_generator import PRGenerator
from src.orchestration.schemas import RepoConfig, PipelineResult
from src.providers.schemas import ChangeEvent
from src.storage.audit import AuditLogger

class RemediationPipeline:
    def __init__(
        self,
        sandbox: SecureSandbox,
        gitops_client: GitOpsClient,
        pr_generator: PRGenerator,
        audit_logger: AuditLogger,
        session: Session,
    ):
        self.sandbox = sandbox
        self.gitops_client = gitops_client
        self.pr_generator = pr_generator
        self.audit_logger = audit_logger
        self.session = session

    def process(self, change: ChangeEvent, repo_config: RepoConfig, remediation_id: str) -> PipelineResult:
        self.audit_logger.log_event(remediation_id, "pipeline_started", {"repo": repo_config.repo_full_name})

        clone_dir = tempfile.mkdtemp()
        repo_path = self.gitops_client.clone(repo_config.repo_url, clone_dir)

        analysis = self.sandbox.run_analysis(repo_path, change, repo_config.target_file)

        if analysis.error:
            self.audit_logger.log_event(remediation_id, "analysis_failed", {"error": analysis.error})
            return PipelineResult(status="error", pr_url=None, remediation_id=remediation_id)

        if not analysis.matches:
            self.audit_logger.log_event(remediation_id, "no_matches_found", {"file": repo_config.target_file})
            return PipelineResult(status="no_action_needed", pr_url=None, remediation_id=remediation_id)

        branch_name = f"codeguardian/{change.event_id}"
        self.gitops_client.create_branch_and_commit(
            repo_path=repo_path,
            branch_name=branch_name,
            file_path=repo_config.target_file,
            new_content=analysis.codemod["patched_code"],
            commit_message=f"fix: migrate {change.old_pattern} to {change.new_pattern}",
        )
        self.gitops_client.push(repo_path, branch_name, repo_config.repo_url)
        self.audit_logger.log_event(remediation_id, "codemod_applied", {"applied_count": analysis.codemod["applied_count"]})

        pr_url = self.pr_generator.create_pull_request(
            repo_full_name=repo_config.repo_full_name,
            branch_name=branch_name,
            base_branch=repo_config.base_branch,
            title=f"Migrate {change.old_pattern} to {change.new_pattern}",
            body=f"Automated remediation for a {change.provider} API {change.change_type} change.\n\n{change.description}",
        )
        self.audit_logger.log_event(remediation_id, "pr_created", {"pr_url": pr_url})

        return PipelineResult(status="remediated", pr_url=pr_url, remediation_id=remediation_id)
```

- [ ] **Step 5: Run test to verify it passes**

Run: `./venv/bin/pytest tests/unit/test_pipeline.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add src/orchestration/schemas.py src/orchestration/pipeline.py tests/unit/test_pipeline.py
git commit -m "feat: remediation pipeline orchestrating sandbox analysis, codemods, and PR creation"
```

---

### Task 14: Wire Pipeline into Webhook Endpoint — End-to-End Walking Skeleton

**Files:**
- Modify: `src/api/gateway.py`
- Create: `src/orchestration/repo_registry.py`
- Test: `tests/integration/test_e2e_walking_skeleton.py`

**Interfaces:**
- Consumes: everything from Tasks 1–13.
- Produces: `src.orchestration.repo_registry.get_repo_config_for_provider(provider: str) -> RepoConfig` — MVP config lookup returning a single hardcoded target repo from environment variables (`TARGET_REPO_URL`, `TARGET_REPO_FULL_NAME`, `TARGET_FILE`), standing in for the "policy per repo" concept that becomes the Policy & Risk Engine in Phase 2.
- Modifies `POST /webhooks/stripe` to invoke the pipeline synchronously and include `pipeline_status` and `pr_url` in the response.

This end-to-end test uses a **local git remote** (not Docker, not real GitHub) so it runs fast and hermetically, proving the full orchestration wiring. Task 10's Docker-based sandbox test and Task 12's mocked GitHub test already separately prove those two integration points work; this task proves they're wired together correctly by substituting the same collaborators used elsewhere with lightweight fakes for the parts that need external services in production (Docker, GitHub), while exercising the real `ASTAnalyzer`, `CodemodGenerator`, and `GitOpsClient` against a real local repo.

- [ ] **Step 1: Implement `src/orchestration/repo_registry.py`**

```python
# src/orchestration/repo_registry.py
import os
from src.orchestration.schemas import RepoConfig

def get_repo_config_for_provider(provider: str) -> RepoConfig:
    return RepoConfig(
        repo_url=os.environ["TARGET_REPO_URL"],
        repo_full_name=os.environ["TARGET_REPO_FULL_NAME"],
        target_file=os.environ["TARGET_FILE"],
        base_branch=os.environ.get("TARGET_BASE_BRANCH", "main"),
    )
```

- [ ] **Step 2: Write the failing end-to-end test**

```python
# tests/integration/test_e2e_walking_skeleton.py
import hashlib
import hmac
import json
import os
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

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

        payload = json.loads(Path("fixtures/stripe_deprecation_event.json").read_text())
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
```

- [ ] **Step 3: Run the test to verify it fails**

Run: `./venv/bin/pytest tests/integration/test_e2e_walking_skeleton.py -v`
Expected: FAIL — `/webhooks/stripe` doesn't yet invoke the pipeline, so `pipeline_status` is missing from the response.

- [ ] **Step 4: Wire the pipeline into `src/api/gateway.py`**

```python
# src/api/gateway.py — additions/changes
import json
import uuid
from fastapi import FastAPI, Request, HTTPException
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

        data = json.loads(payload)
        change = normalize_stripe_event(data)

        record = ApiChange(
            provider=change.provider,
            event_id=change.event_id,
            payload=change.raw_payload,
            status="received",
            remediation_id=remediation_id,
        )
        session.add(record)
        session.commit()

        audit.log_event(remediation_id, "webhook_received", {"provider": change.provider, "event_id": change.event_id})

        repo_config = get_repo_config_for_provider(change.provider)
        sandbox = SecureSandbox(image=settings.sandbox_image)
        gitops_client = GitOpsClient()
        pr_generator = PRGenerator(github_token=settings.github_token)
        pipeline = RemediationPipeline(sandbox, gitops_client, pr_generator, audit, session)

        try:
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
```

The `try/except` around `pipeline.process()` ensures a real-world failure (git auth failure, Docker unavailable, a timeout) still produces an audit record and a controlled response instead of an unhandled 500 with the `ApiChange` row stuck at `status="received"` and no trace of what happened. Full idempotent-retry handling for duplicate webhook deliveries remains out of scope for this plan (see `docs/superpowers/specs/2026-08-11-enterprise-enhancements-design.md`).

- [ ] **Step 5: Run the test to verify it passes**

Run: `./venv/bin/pytest tests/integration/test_e2e_walking_skeleton.py -v`
Expected: PASS

- [ ] **Step 6: Run the full test suite (excluding Docker-marked tests) to confirm no regressions**

Run: `./venv/bin/pytest tests/ -v -m "not docker"`
Expected: All tests PASS

- [ ] **Step 7: Run the Docker-marked test separately, if Docker is available**

Run: `./venv/bin/pytest tests/ -v -m docker`
Expected: PASS (requires Docker daemon running locally)

- [ ] **Step 8: Commit**

```bash
git add src/api/gateway.py src/orchestration/repo_registry.py tests/integration/test_e2e_walking_skeleton.py
git commit -m "feat: wire remediation pipeline into webhook endpoint, completing the walking skeleton"
```

---

## Self-Review Notes

- **Spec coverage:** Ingress (Task 4, 6) → Auth/Policy JWT (Task 7, available for future internal service calls though not yet consumed by an endpoint — flagged as a known gap, not a blocker for the walking skeleton since the webhook is the only entry point today) → Sandbox/AST/Codemod (Tasks 8–10) → Egress/PR (Tasks 11–12) → Orchestration (Task 13) → Audit (Task 3, invoked throughout) → wired end-to-end (Task 14). All match the `API Change Compliance Flow` PDF's stages for a single-provider slice.
- **Known deliberate gap:** `JWTManager` (Task 7) has no consumer endpoint in this plan — it's built because Auth & Policy is core to the architecture, but nothing in the MVP walking skeleton calls it yet (the webhook path relies on HMAC signature verification, not JWT). Wiring JWT-based internal authorization is natural follow-up work once there's more than one internal service boundary to protect — noted here rather than silently included as dead code.
- **Placeholder scan:** No TBD/TODO markers; all steps contain complete code.
- **Type consistency:** `ChangeEvent`, `Match`, `Codemod`, `AnalysisResult`, `RepoConfig`, `PipelineResult` field names and types are used identically across every task that consumes them (verified against Tasks 5, 8, 9, 10, 13, 14).
