import os
from src.orchestration.schemas import RepoConfig

def get_repo_config_for_provider(provider: str) -> RepoConfig:
    return RepoConfig(
        repo_url=os.environ["TARGET_REPO_URL"],
        repo_full_name=os.environ["TARGET_REPO_FULL_NAME"],
        target_file=os.environ["TARGET_FILE"],
        base_branch=os.environ.get("TARGET_BASE_BRANCH", "main"),
    )
