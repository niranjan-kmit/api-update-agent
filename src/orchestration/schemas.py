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
