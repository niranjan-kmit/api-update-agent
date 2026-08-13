from unittest.mock import MagicMock, patch
from src.orchestration.pr_generator import PRGenerator


@patch("src.orchestration.pr_generator.Github")
def test_create_pull_request_calls_github_api_with_expected_params(mock_github_cls):
    mock_repo = MagicMock()
    mock_pr = MagicMock()
    mock_pr.html_url = "https://github.com/acme/widgets/pull/42"
    mock_repo.create_pull.return_value = mock_pr
    mock_github_cls.return_value.get_repo.return_value = mock_repo

    generator = PRGenerator(github_token="fake-token")
    url = generator.create_pull_request(
        repo_full_name="acme/widgets",
        branch_name="codeguardian/stripe-fix",
        base_branch="main",
        title="Migrate stripe.charges.create to stripe.paymentIntents.create",
        body="Automated remediation for a Stripe API deprecation.",
    )

    mock_github_cls.assert_called_once_with("fake-token")
    mock_github_cls.return_value.get_repo.assert_called_once_with("acme/widgets")
    mock_repo.create_pull.assert_called_once_with(
        title="Migrate stripe.charges.create to stripe.paymentIntents.create",
        body="Automated remediation for a Stripe API deprecation.",
        head="codeguardian/stripe-fix",
        base="main",
    )
    assert url == "https://github.com/acme/widgets/pull/42"
