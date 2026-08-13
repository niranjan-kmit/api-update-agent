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

def test_pipeline_reports_error_when_pr_creation_fails():
    # A GitHub API failure after a successful push (permissions, rate limit, outage)
    # must be caught and audited, not raised: the branch is already pushed, so the
    # remediation record needs to show it reached PR creation and failed there.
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
    pr_generator.create_pull_request.side_effect = RuntimeError("GitHub API error")

    engine = get_engine("sqlite:///:memory:")
    init_db(engine)
    session = get_session(engine)
    audit = AuditLogger(session)

    pipeline = RemediationPipeline(sandbox, gitops, pr_generator, audit, session)
    result = pipeline.process(_change(), _repo_config(), remediation_id="rem_4")

    assert result.status == "error"
    assert result.pr_url is None

    events = audit.get_events("rem_4")
    event_types = [e.event_type for e in events]
    assert "pr_creation_failed" in event_types
    assert "pr_created" not in event_types
    assert any(
        e.detail.get("error") == "GitHub API error" for e in events if e.event_type == "pr_creation_failed"
    )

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
