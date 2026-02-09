"""
AI News Aggregator - Fetches AI news from the past 24 hours

Usage:
    python aggregate.py
    
Environment:
    BRAVE_API_KEY - Required. Your Brave Search API key.
"""
import httpx
import os
import sys
from datetime import datetime
from dataclasses import dataclass


@dataclass
class NewsItem:
    title: str
    url: str
    source: str
    snippet: str
    published: str | None = None


def get_api_key() -> str:
    """Get Brave API key from environment."""
    key = os.getenv("BRAVE_API_KEY")
    if not key:
        print("Error: BRAVE_API_KEY environment variable required")
        print("Get one at: https://brave.com/search/api/")
        sys.exit(1)
    return key


def search_brave(query: str, freshness: str = "pd", count: int = 10) -> list[NewsItem]:
    """Search Brave for news articles."""
    api_key = get_api_key()
    url = "https://api.search.brave.com/res/v1/web/search"
    headers = {
        "Accept": "application/json",
        "X-Subscription-Token": api_key
    }
    params = {
        "q": query,
        "freshness": freshness,  # pd = past day
        "count": count
    }
    
    resp = httpx.get(url, headers=headers, params=params, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    
    items = []
    for result in data.get("web", {}).get("results", []):
        items.append(NewsItem(
            title=result.get("title", ""),
            url=result.get("url", ""),
            source=result.get("meta_url", {}).get("hostname", "unknown"),
            snippet=result.get("description", ""),
            published=result.get("age")
        ))
    return items


def aggregate_ai_news() -> list[NewsItem]:
    """Aggregate AI news from multiple queries."""
    queries = [
        "AI artificial intelligence news",
        "OpenAI GPT announcement",
        "Anthropic Claude news",
        "Google DeepMind Gemini",
        "AI startup funding",
        "machine learning breakthrough",
    ]
    
    all_items = []
    seen_urls = set()
    
    for query in queries:
        try:
            items = search_brave(query, freshness="pd", count=8)
            for item in items:
                if item.url not in seen_urls:
                    seen_urls.add(item.url)
                    all_items.append(item)
        except Exception as e:
            print(f"Error searching '{query}': {e}")
    
    # Sort by relevance/recency (already sorted by Brave)
    return all_items[:20]  # Top 20 stories


def format_for_script(items: list[NewsItem]) -> str:
    """Format news items for script generation."""
    output = f"# AI News Digest - {datetime.now().strftime('%B %d, %Y')}\n\n"
    output += f"Found {len(items)} stories:\n\n"
    
    for i, item in enumerate(items, 1):
        output += f"## {i}. {item.title}\n"
        output += f"Source: {item.source}\n"
        if item.published:
            output += f"Published: {item.published}\n"
        output += f"\n{item.snippet}\n\n"
        output += f"URL: {item.url}\n\n---\n\n"
    
    return output


if __name__ == "__main__":
    print("Aggregating AI news...")
    items = aggregate_ai_news()
    print(f"Found {len(items)} unique stories")
    
    output = format_for_script(items)
    print(output)
