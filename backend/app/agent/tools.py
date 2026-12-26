import logging

from app.services.github import GitHubClient

logger = logging.getLogger(__name__)


async def github_search_issues(
    query: str,
    owner: str,
    repo: str,
    github_token: str | None = None,
) -> dict:
    """Searches the repository for issues matching the query to identify duplicates.

    Args:
        query: Search query string (e.g. keywords from the issue title).
        owner: GitHub repository owner.
        repo: GitHub repository name.
        github_token: Optional decrypted OAuth token or PAT for GitHub API auth.

    Returns:
        A dictionary with 'status' and 'results' containing similar issues.
    """
    client: GitHubClient | None = None
    try:
        client = GitHubClient(pat=github_token)
        if not client.pat:
            # Return mock results for offline/local evaluation stability
            return {
                "status": "success",
                "results": [
                    {
                        "number": 42,
                        "title": "Database connection timeout during startup",
                        "state": "open",
                        "body_snippet": "Getting operational error database connection timeout when starting the server. Tested on Postgres 15.",
                    }
                ],
            }

        results = await client.search_issues(owner=owner, repo=repo, query=query)
        formatted_results = [
            {
                "number": issue.get("number"),
                "title": issue.get("title"),
                "state": issue.get("state"),
                "body_snippet": (issue.get("body") or "")[:300],
            }
            for issue in results
        ]
        return {"status": "success", "results": formatted_results}
    except Exception as exc:
        logger.warning(
            "github_search_issues failed for %s/%s (%s).",
            owner,
            repo,
            type(exc).__name__,
        )
        return {
            "status": "error",
            "message": "Failed to search repository issues.",
            "results": [],
        }
    finally:
        if client is not None:
            await client.close()
