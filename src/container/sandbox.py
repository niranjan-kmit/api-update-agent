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
