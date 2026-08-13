import json
import shutil
import subprocess
import pytest
import docker
from src.container.sandbox import SecureSandbox
from src.providers.schemas import ChangeEvent

IMAGE_TAG = "api-update-agent-sandbox:test"

@pytest.fixture(scope="module")
def sandbox_image():
    client = docker.from_env()
    client.images.build(path=".", dockerfile="docker/sandbox.Dockerfile", tag=IMAGE_TAG)
    return IMAGE_TAG

@pytest.mark.docker
def test_sandbox_finds_and_patches_match(sandbox_image, tmp_path):
    repo_copy = tmp_path / "repo"
    shutil.copytree("fixtures/sample_repo", repo_copy)

    change = ChangeEvent(
        provider="stripe",
        event_id="evt_1",
        change_type="deprecated",
        api_construct="stripe.charges.create",
        old_pattern="stripe.charges.create",
        new_pattern="stripe.paymentIntents.create",
        description="test",
        raw_payload={},
    )

    sandbox = SecureSandbox(image=sandbox_image)
    result = sandbox.run_analysis(str(repo_copy), change, target_file="src/payments.js")

    assert result.error is None
    assert len(result.matches) == 1
    assert result.codemod is not None
    assert result.codemod["applied_count"] == 1
    assert "stripe.paymentIntents.create" in result.codemod["patched_code"]
