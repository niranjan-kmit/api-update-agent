import shutil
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
        try:
            repo_path = self.gitops_client.clone(repo_config.repo_url, clone_dir, branch=repo_config.base_branch)
            self.audit_logger.log_event(
                remediation_id, "repo_cloned", {"repo": repo_config.repo_url, "branch": repo_config.base_branch}
            )

            analysis = self.sandbox.run_analysis(repo_path, change, repo_config.target_file)
            self.audit_logger.log_event(
                remediation_id,
                "sandbox_executed",
                {"file": repo_config.target_file, "match_count": len(analysis.matches), "error": analysis.error},
            )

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
            self.audit_logger.log_event(
                remediation_id, "codemod_applied", {"applied_count": analysis.codemod["applied_count"]}
            )

            self.gitops_client.push(repo_path, branch_name, repo_config.repo_url)
            self.audit_logger.log_event(remediation_id, "branch_pushed", {"branch": branch_name})

            try:
                pr_url = self.pr_generator.create_pull_request(
                    repo_full_name=repo_config.repo_full_name,
                    branch_name=branch_name,
                    base_branch=repo_config.base_branch,
                    title=f"Migrate {change.old_pattern} to {change.new_pattern}",
                    body=f"Automated remediation for a {change.provider} API {change.change_type} change.\n\n{change.description}",
                )
            except Exception as exc:
                self.audit_logger.log_event(
                    remediation_id, "pr_creation_failed", {"error": str(exc), "branch": branch_name}
                )
                return PipelineResult(status="error", pr_url=None, remediation_id=remediation_id)

            self.audit_logger.log_event(remediation_id, "pr_created", {"pr_url": pr_url})

            return PipelineResult(status="remediated", pr_url=pr_url, remediation_id=remediation_id)
        finally:
            shutil.rmtree(clone_dir, ignore_errors=True)
