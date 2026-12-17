import logging
from typing import Any, Dict, List, Optional

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


class GitHubClient:
    def __init__(self, pat: Optional[str] = None):
        raw_pat = pat or settings.GITHUB_PAT
        self.pat = None

        if raw_pat:
            clean_pat = raw_pat.strip()
            if not clean_pat.isascii():
                logger.warning("Rejected GitHub PAT containing non-ASCII characters.")
                raise ValueError(
                    "The provided GitHub Personal Access Token contains invalid non-ASCII characters. "
                    "Please check your .env file or input for hidden characters or accidental pastes."
                )
            self.pat = clean_pat

        self.headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.pat:
            self.headers["Authorization"] = f"Bearer {self.pat}"

        self.client = httpx.AsyncClient(headers=self.headers, timeout=15.0)

    async def close(self):
        await self.client.aclose()

    async def get_user_repositories(self) -> List[Dict[str, Any]]:
        """Fetch all repositories accessible by the PAT."""
        repos = []
        response = await self.client.get("https://api.github.com/user/repos?per_page=100")
        if response.status_code == 200:
            repos.extend(response.json())
        else:
            logger.warning("Failed to fetch user repositories (status %s)", response.status_code)
            raise Exception(
                f"Failed to fetch user repositories (status {response.status_code})."
            )
        return repos

    async def get_repository_issues(
        self, owner: str, repo: str, state: str = "open", per_page: int = 100
    ) -> List[Dict[str, Any]]:
        """Fetch issues for a specific repository."""
        response = await self.client.get(
            f"https://api.github.com/repos/{owner}/{repo}/issues",
            params={"state": state, "per_page": per_page},
        )
        if response.status_code == 200:
            # Note: GitHub issues API also returns pull requests. We need to filter them out.
            issues = [item for item in response.json() if "pull_request" not in item]
            return issues
        else:
            logger.warning(
                "Failed to fetch issues for %s/%s (status %s)",
                owner,
                repo,
                response.status_code,
            )
            raise Exception(
                f"Failed to fetch issues for {owner}/{repo} (status {response.status_code})."
            )

    async def search_issues(
        self, owner: str, repo: str, query: str, state: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Search issues in a repository using GitHub Search API."""
        q = f"repo:{owner}/{repo} is:issue"
        if state:
            q += f" state:{state}"
        if query:
            # Clean query
            clean_query = query.replace('"', "").replace("'", "")
            q += f" {clean_query}"

        response = await self.client.get(
            "https://api.github.com/search/issues",
            params={"q": q, "per_page": 10},
        )
        if response.status_code == 200:
            return response.json().get("items", [])
        else:
            # Log status code only and return empty list to prevent agent crash
            logger.warning(
                "GitHub issue search failed for %s/%s with status %s",
                owner,
                repo,
                response.status_code,
            )
            return []

    async def get_issue(self, owner: str, repo: str, issue_number: int) -> Dict[str, Any]:
        """Fetch a specific issue."""
        response = await self.client.get(
            f"https://api.github.com/repos/{owner}/{repo}/issues/{issue_number}"
        )
        if response.status_code == 200:
            return response.json()
        else:
            logger.warning(
                "Failed to fetch issue %s/%s#%s (status %s)",
                owner,
                repo,
                issue_number,
                response.status_code,
            )
            raise Exception(
                f"Failed to fetch issue {owner}/{repo}#{issue_number} (status {response.status_code})."
            )
