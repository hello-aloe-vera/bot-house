import re
import time
from typing import Any
from urllib.parse import urlparse

import httpx2
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

# Initialize MCPServer
mcp = MCPServer("mcp-docs")

# Constants
DOCS_BASE = "https://modelcontextprotocol.io"
INDEX_URL = f"{DOCS_BASE}/llms.txt"
USER_AGENT = "mcp-docs-app/1.0"
INDEX_TTL_SECONDS = 60 * 60  # refresh the page index hourly
MAX_PAGE_CHARS = 40_000  # keep tool output a reasonable size

# Matches index lines like: - [Title](https://.../page.md): Optional description
INDEX_LINE = re.compile(r"^-\s*\[(?P<title>[^\]]+)\]\((?P<url>[^)]+)\)(?::\s*(?P<desc>.*))?$")

_index_cache: dict[str, Any] = {"fetched_at": 0.0, "entries": []}


async def make_docs_request(url: str) -> str | None:
    """Fetch a text resource from the MCP docs site with proper error handling."""
    headers = {"User-Agent": USER_AGENT, "Accept": "text/markdown, text/plain"}
    async with httpx2.AsyncClient(follow_redirects=True) as client:
        try:
            response = await client.get(url, headers=headers, timeout=30.0)
            response.raise_for_status()
            return response.text
        except Exception:
            return None


async def get_index() -> list[dict[str, str]]:
    """Return the parsed llms.txt page index, cached for INDEX_TTL_SECONDS."""
    if _index_cache["entries"] and time.time() - _index_cache["fetched_at"] < INDEX_TTL_SECONDS:
        return _index_cache["entries"]

    text = await make_docs_request(INDEX_URL)
    if not text:
        # Fall back to a stale index rather than failing outright
        if _index_cache["entries"]:
            return _index_cache["entries"]
        raise ToolError("Unable to fetch the documentation index.")

    entries = []
    for line in text.splitlines():
        match = INDEX_LINE.match(line.strip())
        if match:
            entries.append(
                {
                    "title": match["title"],
                    "url": match["url"],
                    "description": match["desc"] or "",
                }
            )

    _index_cache.update(fetched_at=time.time(), entries=entries)
    return entries


def score_entry(entry: dict[str, str], terms: list[str]) -> int:
    """Score an index entry by how well it matches the query terms."""
    title = entry["title"].lower()
    desc = entry["description"].lower()
    path = urlparse(entry["url"]).path.lower()
    score = 0
    for term in terms:
        if term in title:
            score += 5
        if term in path:
            score += 3
        if term in desc:
            score += 2
    return score


def format_entry(entry: dict[str, str]) -> str:
    """Format an index entry into a readable string."""
    return f"""
        Title: {entry["title"]}
        URL: {entry["url"]}
        Description: {entry["description"] or "No description available"}
        """


@mcp.tool()
async def search_docs(query: str, limit: int = 8) -> str:
    """Search the Model Context Protocol documentation (modelcontextprotocol.io) for relevant pages.

    Returns matching page titles, URLs and descriptions. Use get_doc_page with a
    returned URL to read the full page.

    Args:
        query: Keywords to search for (e.g. "authorization oauth", "build server")
        limit: Maximum number of results to return (default 8)
    """
    terms = [t for t in re.findall(r"[a-z0-9]+", query.lower()) if len(t) > 1]
    if not terms:
        raise ToolError("Query must contain at least one keyword.")

    entries = await get_index()
    scored = [(score_entry(e, terms), e) for e in entries]
    matches = [e for s, e in sorted(scored, key=lambda x: x[0], reverse=True) if s > 0]

    if not matches:
        return "No documentation pages matched that query. Try different keywords or list_docs."

    return "\n---\n".join(format_entry(e) for e in matches[: max(1, limit)])


@mcp.tool()
async def list_docs() -> str:
    """List every page in the Model Context Protocol documentation index."""
    entries = await get_index()
    return "\n".join(f"- {e['title']}: {e['url']}" for e in entries)


@mcp.tool()
async def get_doc_page(url: str) -> str:
    """Read a page of the Model Context Protocol documentation as markdown.

    Args:
        url: A modelcontextprotocol.io page URL or path (e.g. "/docs/learn/architecture")
    """
    # Accept bare paths as well as full URLs
    if url.startswith("/"):
        url = DOCS_BASE + url

    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ("modelcontextprotocol.io", "www.modelcontextprotocol.io"):
        raise ToolError("Only https://modelcontextprotocol.io pages can be fetched.")

    # The docs site serves a markdown version of each page at <path>.md
    path = parsed.path.rstrip("/") or "/index"
    if not path.endswith(".md"):
        path += ".md"
    page_url = f"{DOCS_BASE}{path}"

    text = await make_docs_request(page_url)
    if not text:
        raise ToolError(f"Unable to fetch {page_url}. Use search_docs to find a valid page URL.")

    if len(text) > MAX_PAGE_CHARS:
        text = text[:MAX_PAGE_CHARS] + "\n\n[Truncated: page exceeds output limit]"
    return f"Source: {page_url}\n\n{text}"


if __name__ == "__main__":
    import os

    # Serve over Streamable HTTP at http://<host>:<port>/mcp
    mcp.run(
        transport="streamable-http",
        host=os.environ.get("MCP_HOST", "127.0.0.1"),
        port=int(os.environ.get("MCP_PORT", "8001")),
    )
