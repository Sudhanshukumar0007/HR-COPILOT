from typing import Any

import httpx


def search_tavily(query: str, api_key: str, endpoint: str) -> dict[str, Any]:
    """Perform one bounded Tavily search. Callers must never pass employee data."""
    with httpx.Client(timeout=8.0) as client:
        response = client.post(
            endpoint,
            json={"api_key": api_key, "query": query, "search_depth": "basic", "max_results": 5, "include_answer": True},
        )
        response.raise_for_status()
        payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("invalid Tavily response")
    return payload
