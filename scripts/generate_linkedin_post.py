#!/usr/bin/env python3
"""
Generate a LinkedIn post + image prompt from today's podcast episode.

Reads the stories.json from the latest episode and generates:
1. A LinkedIn post (~200-300 words, engaging, thought-leadership style)
2. A Nano Banana Pro image prompt for a 1200x1200 visual

Usage:
    python generate_linkedin_post.py [--date 2026-02-17]
    
Output:
    episodes/<date>/linkedin_post.md
    episodes/<date>/linkedin_image_prompt.txt
"""
import json
import os
import sys
import argparse
from datetime import datetime
from pathlib import Path
from openai import OpenAI

EPISODES_DIR = Path(__file__).parent.parent / "episodes"


def find_episode_dir(date_str: str) -> Path:
    """Find the episode directory for a given date."""
    # Try common patterns
    for suffix in ["-morning", "-bedtime", "-deep-dive", ""]:
        candidate = EPISODES_DIR / f"{date_str}{suffix}"
        if candidate.exists() and (candidate / "stories.json").exists():
            return candidate
    raise FileNotFoundError(f"No episode found for {date_str}")


def load_stories(episode_dir: Path) -> list[dict]:
    """Load stories from episode directory."""
    with open(episode_dir / "stories.json") as f:
        return json.load(f)


def generate_post(stories: list[dict], date_str: str) -> tuple[str, str]:
    """Generate LinkedIn post and image prompt using OpenAI."""
    client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))
    
    # Build story summaries
    story_bullets = "\n".join(
        f"- {s['title']}" + (f": {s.get('summary', '')[:200]}" if s.get('summary') else "")
        for s in stories[:12]
    )
    
    # Generate LinkedIn post
    post_response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "system", "content": """You write engaging LinkedIn posts about AI news for Nick Halstead, 
a serial entrepreneur (founded TweetMeme/sold to Twitter, DataSift, InfoSum) now building AskGVT (AI that learns from video).

Style:
- Thoughtful, opinionated, not generic
- Pick 2-3 stories that connect to a bigger theme
- Open with a hook (question, bold claim, or surprising stat)
- End with a question to drive engagement
- Use line breaks for readability (LinkedIn style)
- 200-300 words max
- No hashtags in the body, put 3-5 at the very end
- Don't mention it's from a podcast unless natural"""},
            {"role": "user", "content": f"""Today's AI news stories ({date_str}):

{story_bullets}

Write a LinkedIn post picking the 2-3 most interesting/connected stories and tying them to a bigger insight."""}
        ],
        temperature=0.8,
    )
    post_text = post_response.choices[0].message.content.strip()
    
    # Generate image prompt
    img_response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "system", "content": """Generate a Nano Banana Pro (Gemini image generation) prompt for a 
1200x1200 LinkedIn post image. The image should be:
- Bold, clean, modern design
- Dark background with vibrant accent colors
- Abstract/conceptual (not literal screenshots or text-heavy)
- Professional but eye-catching
- Could include abstract tech elements, neural networks, data flows
- NO text in the image (text gets garbled in AI generation)

Return ONLY the image prompt, nothing else."""},
            {"role": "user", "content": f"LinkedIn post content:\n\n{post_text}"}
        ],
        temperature=0.7,
    )
    image_prompt = img_response.choices[0].message.content.strip()
    
    return post_text, image_prompt


def main():
    parser = argparse.ArgumentParser(description="Generate LinkedIn post from podcast episode")
    parser.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"),
                       help="Episode date (YYYY-MM-DD)")
    args = parser.parse_args()
    
    try:
        episode_dir = find_episode_dir(args.date)
    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    
    print(f"📰 Loading stories from {episode_dir.name}...")
    stories = load_stories(episode_dir)
    print(f"   Found {len(stories)} stories")
    
    print("✍️  Generating LinkedIn post...")
    post_text, image_prompt = generate_post(stories, args.date)
    
    # Save outputs
    post_path = episode_dir / "linkedin_post.md"
    post_path.write_text(post_text)
    print(f"📝 Post saved: {post_path}")
    
    prompt_path = episode_dir / "linkedin_image_prompt.txt"
    prompt_path.write_text(image_prompt)
    print(f"🎨 Image prompt saved: {prompt_path}")
    
    print(f"\n{'='*60}")
    print("LINKEDIN POST:")
    print(f"{'='*60}")
    print(post_text)
    print(f"\n{'='*60}")
    print("IMAGE PROMPT:")
    print(f"{'='*60}")
    print(image_prompt)


if __name__ == "__main__":
    main()
