import subprocess
from pathlib import Path


class GitOpsClient:
    def __init__(self, github_token: str | None = None):
        self._github_token = github_token

    def _run(self, args: list[str]) -> None:
        try:
            subprocess.run(args, check=True, capture_output=True)
        except subprocess.CalledProcessError as exc:
            stderr = exc.stderr.decode("utf-8", errors="replace").strip() if exc.stderr else ""
            # Never surface the command line (it may embed the push token). Modern git
            # strips credentials from the URLs it echoes, but don't rely on that.
            if self._github_token:
                stderr = stderr.replace(self._github_token, "***")
            raise RuntimeError(f"git command failed: {stderr}") from None

    def clone(self, repo_url: str, dest_dir: str, branch: str | None = None) -> str:
        cmd = ["git", "clone"]
        if branch:
            cmd += ["--branch", branch]
        cmd += [repo_url, dest_dir]
        self._run(cmd)
        return dest_dir

    def create_branch_and_commit(
        self,
        repo_path: str,
        branch_name: str,
        file_path: str,
        new_content: str,
        commit_message: str,
    ) -> None:
        self._run(["git", "-C", repo_path, "checkout", "-b", branch_name])
        self._run(["git", "-C", repo_path, "config", "user.email", "codeguardian@bot.local"])
        self._run(["git", "-C", repo_path, "config", "user.name", "CodeGuardian Bot"])

        target = Path(repo_path) / file_path
        target.write_text(new_content)

        self._run(["git", "-C", repo_path, "add", file_path])
        self._run(["git", "-C", repo_path, "commit", "-m", commit_message])

    def push(self, repo_path: str, branch_name: str, remote_url: str) -> None:
        push_url = remote_url
        if self._github_token and remote_url.startswith("https://"):
            push_url = remote_url.replace("https://", f"https://x-access-token:{self._github_token}@", 1)
        self._run(["git", "-C", repo_path, "push", push_url, branch_name])
