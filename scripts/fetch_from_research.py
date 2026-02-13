#!/usr/bin/env python3
"""
Fetch top stories from the AI News Research Service for podcast generation.

Usage:
    python fetch_from_research.py [--hours 24] [--limit 10] [--output stories.json]
    
Requires the research service API to be running at localhost:8400,
or set NEWS_API_URL environment variable.
"""
import httpx
import json
import sys
import argparse
from datetime import datetime

NEWS_API_URL = "http://localhost:8400"


def fetch_stories(hours: int = 24, limit: int = 10) -> list[dict]:
    """Fetch top stories from the research API."""
    try:
        response = httpx.get(
            f"{NEWS_API_URL}/podcast",
            params={"hours": hours, "limit": limit},
            timeout=30,
        )
        response.raise_for_status()
        data = response.json()
        return data.get("stories", [])
    except httpx.ConnectError:
        print("Error: News Research API not running at", NEWS_API_URL)
        print("Start it with: cd ~/Projects/ai-news-research && python main.py serve")
        sys.exit(1)
    except Exception as e:
        print(f"Error fetching stories: {e}")
        sys.exit(1)


def format_for_script(stories: list[dict]) -> str:
    """Format stories for LLM script generation."""
    lines = []
    lines.append(f"# AI News Digest - {datetime.now().strftime('%B %d, %Y')}")
    lines.append(f"# {len(stories)} top stories from the last 24 hours\n")
    
    for i, story in enumerate(stories, 1):
        lines.append(f"## Story {i}: {story['title']}")
        lines.append(f"Source: {story['source']}")
        lines.append(f"URL: {story['url']}")
        if story.get('summary'):
            lines.append(f"Summary: {story['summary']}")
        lines.append("")
    
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Fetch stories from AI News Research API")
    parser.add_argument("--hours", type=int, default=24, help="Hours to look back")
    parser.add_argument("--limit", type=int, default=10, help="Number of stories")
    parser.add_argument("--output", type=str, help="Output JSON file")
    parser.add_argument("--format", choices=["json", "markdown"], default="markdown",
                       help="Output format")
    
    args = parser.parse_args()
    
    print(f"Fetching top {args.limit} stories from last {args.hours} hours...")
    stories = fetch_stories(hours=args.hours, limit=args.limit)
    
    if not stories:
        print("No stories found!")
        sys.exit(1)
    
    print(f"Found {len(stories)} stories\n")
    
    if args.output:
        with open(args.output, 'w') as f:
            json.dump(stories, f, indent=2)
        print(f"Saved to {args.output}")
    
    if args.format == "markdown":
        print(format_for_script(stories))
    else:
        print(json.dumps(stories, indent=2))


if __name__ == "__main__":
    main()
