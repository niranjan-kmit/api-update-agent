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
