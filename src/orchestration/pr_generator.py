from github import Github


class PRGenerator:
    def __init__(self, github_token: str):
        self.github_token = github_token

    def create_pull_request(
        self,
        repo_full_name: str,
        branch_name: str,
        base_branch: str,
        title: str,
        body: str,
    ) -> str:
        client = Github(self.github_token)
        repo = client.get_repo(repo_full_name)
        pr = repo.create_pull(title=title, body=body, head=branch_name, base=base_branch)
        return pr.html_url
