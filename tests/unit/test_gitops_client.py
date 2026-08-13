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
