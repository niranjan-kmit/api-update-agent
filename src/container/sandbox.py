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
            read_only=True,
            cap_drop=["ALL"],
            security_opt=["no-new-privileges"],
            pids_limit=128,
            detach=True,
        )
        try:
            exit_status = container.wait(timeout=60)
            stdout_logs = container.logs(stdout=True, stderr=False).decode("utf-8").strip()
            stderr_logs = container.logs(stdout=False, stderr=True).decode("utf-8").strip()
        finally:
            container.remove(force=True)

        status_code = exit_status.get("StatusCode") if isinstance(exit_status, dict) else exit_status
        if status_code != 0:
            return AnalysisResult(
                matches=[],
                codemod=None,
                file_path=target_file,
                error=f"sandbox exited with status {status_code}: {stderr_logs[-500:]}",
            )

        if not stdout_logs:
            return AnalysisResult(matches=[], codemod=None, file_path=target_file, error="sandbox produced no output")

        try:
            data = json.loads(stdout_logs.splitlines()[-1])
        except json.JSONDecodeError:
            return AnalysisResult(
                matches=[], codemod=None, file_path=target_file, error=f"sandbox produced non-JSON output: {stdout_logs[-500:]}"
            )

        return AnalysisResult(
            matches=data["matches"],
            codemod=data["codemod"],
            file_path=data["file_path"],
            error=data["error"],
        )
