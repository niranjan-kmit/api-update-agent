# CodeGuardian API — Enterprise Enhancements Design

**Status:** Draft
**Date:** 2026-08-11
**Relates to:** `IMPLEMENTATION-GUIDE.md`, `API Change Compliance Flow-2026-08-07-181554.pdf`, `Architecture and Data Flow Diagrams.pdf`, `API_Change_Compliance_Architecture_Explanation.docx`

This document is additive. It does not modify the existing architecture — it specifies enhancements layered on top of it to make the product a stronger fit for enterprise customers.

---

## 1. Purpose

The current design covers the core zero-trust pipeline well: signed webhook ingress, JWT-based auth, a no-egress sandbox for AST-based analysis and codemod generation, controlled egress to open pull requests, and immutable audit logging.

What it does not yet address are the things enterprise buyers typically evaluate before adoption: human control over automated changes, confidence that a generated change actually works, scalability to large repositories, non-webhook change sources, identity/access integration, team notification workflows, tenant isolation guarantees, and audit data they can query and report on themselves.

This document specifies eleven enhancements addressing those gaps, organized into four groups: Trust & Control, Scale & Reliability, Enterprise Integration, and Compliance Depth.

---

## 2. Trust & Control

### 2.1 Policy & Risk Engine

**New component**, positioned between the Codemod Generator (inside the sandbox) and the Egress Layer.

Every signed codemod is routed through the Policy & Risk Engine before it is allowed to cross egress. Routing decision is one of:

- **Auto-PR** — high confidence, low blast radius, matches an approved policy for the repo/team.
- **Hold-for-review** — a human (per RBAC role, see 4.1) must approve before the PR is created.
- **Notify-only** — no PR is created; a notification is dispatched instead (see 3.2).

**Risk score inputs:**
- Confidence score from AST diff analysis (structural match strength).
- Blast radius — number of affected call sites / files.
- Change severity — breaking vs. deprecated vs. new-feature (from provider metadata).
- Validation result (see 2.2), once available.

**Policy configuration** is per-repo or per-team, stored alongside existing auth/policy config, and defaults to `hold-for-review` for any repo without an explicit policy.

### 2.2 Validation / Dry-Run Layer

**New sandbox stage**, inserted after Codemod Generator and before the codemod is signed.

The generated codemod is applied to an ephemeral, in-sandbox copy of the repository (still inside the no-egress boundary — this does not change the sandbox's network posture). If the repository has an existing build and/or test command, it is run against the patched copy.

- Pass/fail (and, where available, which tests failed) becomes part of the signed artifact's metadata and feeds the risk score in 2.1.
- If no test suite is discoverable, validation is skipped and the codemod is flagged `unvalidated` — this by itself should push a repo toward `hold-for-review` under default policy.
- Validation failure does not silently block the pipeline; it downgrades routing (e.g., an auto-PR candidate becomes hold-for-review) so a human sees the failure rather than the change disappearing.

### 2.3 Rollback Assist

**Extension to PR Orchestrator and Audit & Logging.**

Every remediation gets a unique remediation ID that ties together: the source change event, the audit record, the generated codemod, and the resulting PR. A revert action (exposed via API and CLI) looks up a remediation ID and opens a new revert PR that undoes the original codemod's diff.

This is scoped to **PR-level revert assistance** — it does not attempt runtime auto-rollback of a merged and deployed change, since that would require production deployment/monitoring integration this system does not have.

---

## 3. Scale & Reliability

### 3.1 Monorepo-Safe Analysis

**Change to Sandbox Entry (currently a full read-only clone).**

Before cloning, a lightweight impact pre-check inspects the repository's dependency manifest/lockfile (via the Git host API, outside the sandbox) to estimate which paths could plausibly reference the changed provider API. The sandbox then performs a **sparse checkout** of those paths plus a configurable buffer, rather than a full clone.

- A configurable repository-size threshold determines when to fall back to a full clone (small repos just get a full clone — no need to optimize what isn't a problem).
- This keeps sandbox startup time and resource usage bounded for large monorepos.

### 3.2 Webhook Idempotency

**Change to API-Change Collector (Ingress Layer).**

Incoming webhook events are deduplicated on `(provider, event_id, payload_hash)` against a short-TTL store before being handed to Auth & Policy. Duplicate deliveries (a documented behavior of most provider webhook systems) are acknowledged (200) but not reprocessed, and this is recorded in the audit trail as a dedup event rather than a fresh change event.

### 3.3 Non-Webhook Ingestion — Changelog / OpenAPI Diff Watcher

**New component**, parallel to the existing webhook path into Ingress.

A scheduled poller runs per provider that does not offer webhooks, fetching the provider's published OpenAPI spec or changelog and diffing it against the last-seen version. A detected diff is normalized into the same internal change-event schema used by the webhook path, so everything downstream (Auth & Policy, Sandbox, etc.) is unaffected by which ingestion path produced the event.

---

## 4. Enterprise Integration

### 4.1 SSO / SAML / SCIM + RBAC

**Extension to Auth & Policy**, distinct from the existing GitHub/GitLab OAuth (which remains scoped to repo access only).

- Platform login supports SAML2/OIDC against the customer's identity provider (Okta, Azure AD, etc.).
- SCIM endpoint allows the customer's IdP to provision/deprovision platform users and group membership automatically.
- Roles: **Admin** (policy config, integrations), **Repo Owner** (per-repo policy), **Reviewer** (can approve hold-for-review items), **Auditor** (read-only access to audit data, see 5.1).
- The Policy & Risk Engine's `hold-for-review` path requires a Reviewer-or-above approval before a PR is created.

### 4.2 Notification Dispatcher

**New component**, adjacent to the Egress Layer and governed by the same outbound policy controls.

Subscribes to pipeline events — change detected, PR created, validation failed, held for review — and pushes them to Slack, Microsoft Teams, or Jira (as a ticket) per customer configuration. This gives teams visibility into `notify-only` routed changes without requiring a PR to exist.

### 4.3 Multi-Tenant Isolation

**Hardening of Sandbox Layer and Storage.**

- Each analysis job runs in its own ephemeral sandbox instance — no sandbox instance is reused or shared across tenants, and each has its own network namespace (already no-egress) and filesystem.
- Object storage, database records, and audit logs are partitioned by `tenant_id`, with per-tenant encryption keys for stored secrets and audit data (extending the existing client-side encryption control).
- This is a formalization/hardening of an isolation boundary implied but not explicitly stated in the existing security controls matrix.

---

## 5. Compliance Depth

### 5.1 Queryable Audit API & Compliance Reporting

**New component**, reading from the existing Audit & Logging / WORM storage.

- A scoped, read-only Audit Query API lets a customer (via an Auditor-role token) query their own audit trail by date range, repository, or event type.
- A scheduled Compliance Report Generator produces periodic (e.g., monthly) attestation-style reports (PDF/CSV) summarizing changes detected, auto-remediated, held for review, and their outcomes — for the customer's own GRC/audit workflows. SIEM export (existing) remains for real-time security monitoring; this is the periodic, human-readable counterpart.

### 5.2 PR Explainability

**Change to PR Orchestrator's PR creation step.**

The PR description template is extended to include: a summary of the source API change, the affected files/constructs, the confidence and risk score from the Policy & Risk Engine, the validation result from 2.2 (tests passed/failed/skipped), and a link to the corresponding audit record. This replaces what would otherwise be a silent diff with no context for the human reviewer.

---

## 6. Summary Table

| # | Enhancement | Touches |
|---|---|---|
| 2.1 | Policy & Risk Engine | New component (Sandbox → Egress boundary) |
| 2.2 | Validation / Dry-Run Layer | New sandbox stage |
| 2.3 | Rollback Assist | PR Orchestrator, Audit & Logging |
| 3.1 | Monorepo-Safe Analysis | Sandbox Entry |
| 3.2 | Webhook Idempotency | API-Change Collector |
| 3.3 | Changelog/OpenAPI Diff Watcher | New component (parallel Ingress path) |
| 4.1 | SSO/SAML/SCIM + RBAC | Auth & Policy |
| 4.2 | Notification Dispatcher | New component (Egress-adjacent) |
| 4.3 | Multi-Tenant Isolation | Sandbox Layer, Storage |
| 5.1 | Queryable Audit API & Reporting | New component (reads Audit/WORM) |
| 5.2 | PR Explainability | PR Orchestrator |

---

## 7. Out of Scope

- Runtime/production auto-rollback (only PR-level revert assistance is in scope; see 2.3).
- Automated suppression-rule learning from customer feedback (flagged as a possible future direction, not designed here).
- Specific IdP vendor integrations beyond SAML2/OIDC + SCIM as protocols — vendor-specific setup guides are an implementation-time concern, not a design concern.

---

## 8. Open Questions for Implementation Planning

- What build/test command discovery mechanism should Validation (2.2) use across languages (Node, Python, etc.) — a fixed convention list, a config file the customer provides, or both?
- What is the default policy (2.1) for a repo with no explicit configuration — `hold-for-review` is proposed here, but this should be confirmed against the pricing tiers in `IMPLEMENTATION-GUIDE.md` (e.g., does Starter tier get auto-PR by default?).
- Should the Changelog/OpenAPI Diff Watcher (3.3) be a per-provider integration built one at a time, or a generic OpenAPI-spec-diffing engine from the start?
