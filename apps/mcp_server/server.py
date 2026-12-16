from __future__ import annotations

import sys
from typing import Any

from mcp.server.fastmcp import FastMCP  # type: ignore[attr-defined]

from apps.mcp_server.tools import calculator, fetch_arxiv, search_corpus

mcp = FastMCP("researchpilot")


@mcp.tool()
def search_corpus_tool(query: str, top_k: int = 5) -> list[dict[str, Any]]:
    return search_corpus(query, top_k=top_k)


@mcp.tool()
def fetch_arxiv_tool(arxiv_id: str) -> dict[str, Any]:
    return fetch_arxiv(arxiv_id)


@mcp.tool()
def calculator_tool(expression: str) -> str:
    return calculator(expression)


def main() -> None:
    transport = sys.argv[1] if len(sys.argv) > 1 else "stdio"

    if transport == "http":
        import uvicorn

        uvicorn.run(
            "apps.mcp_server.server:mcp.streamable_http_app",
            host="127.0.0.1",
            port=8001,
            reload=False,
        )
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()

