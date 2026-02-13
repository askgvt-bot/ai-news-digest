#!/usr/bin/env python3
"""
Generate a complete podcast episode from AI News Research API.

Pipeline:
1. Fetch top stories from research API
2. Generate script using LLM
3. Render audio with ElevenLabs TTS
4. Output final podcast

Usage:
    python generate_podcast.py --style bedtime --duration 15
    python generate_podcast.py --style morning --duration 10
    
Requires:
    - News Research API running (localhost:8400)
    - ELEVENLABS_API_KEY env var
    - ANTHROPIC_API_KEY or OPENAI_API_KEY for script generation
"""
import httpx
import json
import sys
import argparse
import subprocess
import os
import re
from datetime import datetime
from pathlib import Path

# Config
NEWS_API_URL = os.environ.get("NEWS_API_URL", "http://localhost:8400")
EPISODES_DIR = Path(__file__).parent.parent / "episodes"

STYLE_PROMPTS = {
    "bedtime": """You are writing a relaxing bedtime AI news podcast. 
The tone should be calm, thoughtful, and soothing - perfect for listening before sleep.
Avoid alarming language. Focus on interesting developments and thoughtful analysis.
End with a gentle sign-off wishing listeners sweet dreams.""",
    
    "morning": """You are writing an energetic morning AI news podcast.
The tone should be upbeat, informative, and engaging - perfect for starting the day.
Highlight actionable insights and what listeners should watch for today.
End with an encouraging note to start the day.""",
    
    "deep-dive": """You are writing an in-depth AI analysis podcast.
Go deeper into 3-4 major stories with expert-level analysis.
Include technical details, implications, and connections between stories.
This is for AI practitioners who want substantive content.""",
}


def load_previous_titles(days: int = 7) -> set[str]:
    """Load story titles from recent episodes for dedup."""
    titles = set()
    for d in range(1, days + 1):
        prev_date = (datetime.now() - __import__('datetime').timedelta(days=d)).strftime("%Y-%m-%d")
        # Check all dirs starting with that date
        for ep_dir in EPISODES_DIR.iterdir():
            if ep_dir.is_dir() and ep_dir.name.startswith(prev_date):
                stories_file = ep_dir / "stories.json"
                if stories_file.exists():
                    try:
                        with open(stories_file) as f:
                            for s in json.load(f):
                                titles.add(s.get("title", "").strip().lower())
                    except:
                        pass
    return titles


def fetch_stories(hours: int = 24, limit: int = 10) -> list[dict]:
    """Fetch top stories from the research API, filtering out previously covered stories."""
    try:
        # Fetch more than needed to account for dedup filtering
        response = httpx.get(
            f"{NEWS_API_URL}/podcast",
            params={"hours": hours, "limit": min(limit * 2, 20)},
            timeout=30,
        )
        response.raise_for_status()
        stories = response.json().get("stories", [])
    except httpx.ConnectError:
        print("❌ News Research API not running!")
        print("   Start it: cd ~/Projects/ai-news-research && python main.py serve")
        sys.exit(1)
    
    # Filter out stories from previous episodes
    prev_titles = load_previous_titles(days=7)
    if prev_titles:
        original_count = len(stories)
        stories = [s for s in stories if s.get("title", "").strip().lower() not in prev_titles]
        filtered = original_count - len(stories)
        if filtered > 0:
            print(f"   🔄 Filtered {filtered} previously covered stories")
    
    return stories[:limit]


def enrich_stories(stories: list[dict], max_words: int = 500) -> list[dict]:
    """Fetch full article content for each story to provide richer context for script generation."""
    enriched = []
    for s in stories:
        url = s.get("url", "")
        article_content = ""
        if url:
            try:
                resp = httpx.get(url, timeout=10, follow_redirects=True, headers={
                    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
                })
                resp.raise_for_status()
                # Extract text from HTML - simple approach
                from html.parser import HTMLParser
                class TextExtractor(HTMLParser):
                    def __init__(self):
                        super().__init__()
                        self.texts = []
                        self.skip = False
                        self.skip_tags = {'script', 'style', 'nav', 'header', 'footer'}
                    def handle_starttag(self, tag, attrs):
                        if tag in self.skip_tags:
                            self.skip = True
                    def handle_endtag(self, tag):
                        if tag in self.skip_tags:
                            self.skip = False
                    def handle_data(self, data):
                        if not self.skip:
                            text = data.strip()
                            if len(text) > 30:
                                self.texts.append(text)
                extractor = TextExtractor()
                extractor.feed(resp.text)
                full_text = " ".join(extractor.texts)
                # Truncate to max_words
                words = full_text.split()[:max_words]
                article_content = " ".join(words)
                if article_content:
                    print(f"   📄 Enriched: {s['title'][:50]}... ({len(words)} words)")
            except Exception:
                pass  # Best-effort; fall back to summary
        
        enriched_story = dict(s)
        if article_content:
            enriched_story["full_content"] = article_content
        enriched.append(enriched_story)
    return enriched


def _format_stories_for_prompt(stories: list[dict]) -> str:
    """Format enriched stories into a detailed prompt section."""
    parts = []
    for i, s in enumerate(stories, 1):
        part = f"### Story {i}: {s['title']}\nSource: {s['source']}\nSummary: {s.get('summary', '')}"
        if s.get("full_content"):
            part += f"\nFull article details: {s['full_content']}"
        parts.append(part)
    return "\n\n".join(parts)


def _count_script_words(script: str) -> int:
    """Count words in dialogue lines only."""
    words = 0
    for line in script.split("\n"):
        if line.strip().startswith("["):
            # Remove the [NAME]: prefix
            match = re.match(r'\[.*?\]:\s*(.*)', line.strip())
            if match:
                words += len(match.group(1).split())
    return words


def _build_script_prompt(stories_text: str, style: str, duration_mins: int) -> str:
    """Build the script generation prompt."""
    target_words = duration_mins * 150
    
    return f"""{STYLE_PROMPTS.get(style, STYLE_PROMPTS['morning'])}

Write a {duration_mins}-minute two-host podcast script. The script MUST contain approximately {target_words} words of dialogue (this is critical — at 150 words/minute, {target_words} words = {duration_mins} minutes).

Hosts are ALEX (male, sharp and analytical) and JESSICA (female, warm and curious).

Format EVERY line as:
[ALEX]: dialogue here
[JESSICA]: dialogue here

IMPORTANT LENGTH REQUIREMENTS:
- Target: {target_words} words across all dialogue lines
- This means roughly {target_words // 20} dialogue lines (averaging 20 words each)
- Cover 4-5 stories IN DEPTH rather than rushing through all of them
- Each story should get 2-3 minutes of discussion minimum
- Do NOT just summarize — discuss, react, analyze, debate

For EACH story, include:
1. Introduction of the story with specific details, numbers, and quotes from the article
2. Alex's analytical take — what does this mean technically?
3. Jessica's follow-up questions — "But what about...?", "How does this affect...?"
4. Back-and-forth discussion with specific examples and implications
5. A natural transition to the next story

Also include:
- An engaging opening (30 seconds) with banter
- Brief "what else is happening" mentions for remaining stories
- A substantial closing segment (30 seconds) with key takeaways
- Natural filler: "That's a great point", "You know what's interesting about that...", reactions

Here are today's AI news stories with full details:

{stories_text}

Remember: The script MUST be approximately {target_words} words long. This is a {duration_mins}-minute podcast. Write MORE than you think is needed. Each story discussion should be substantial with multiple back-and-forth exchanges."""


def generate_script_anthropic(stories: list[dict], style: str, duration_mins: int) -> str:
    """Generate podcast script using Claude with two-pass approach for length."""
    import anthropic
    
    client = anthropic.Anthropic()
    stories_text = _format_stories_for_prompt(stories)
    prompt = _build_script_prompt(stories_text, style, duration_mins)
    target_words = duration_mins * 150

    response = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=8000,
        messages=[{"role": "user", "content": prompt}]
    )
    
    script = response.content[0].text
    word_count = _count_script_words(script)
    print(f"   First pass: {word_count} words (target: {target_words})")
    
    # Two-pass: if too short, ask to expand
    if word_count < target_words * 0.75:
        print(f"   ⚡ Script too short, expanding...")
        expand_prompt = f"""The podcast script below is only {word_count} words but needs to be {target_words} words for a {duration_mins}-minute episode. 

Please rewrite and EXPAND it significantly. Add:
- More back-and-forth discussion for each story
- More specific details, numbers, and quotes from the articles  
- More host reactions and follow-up questions
- Deeper analysis of implications
- More transitions and banter between stories

Keep the exact same [ALEX]: and [JESSICA]: format. Output ONLY the expanded script.

Current script:
{script}"""
        
        response2 = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=8000,
            messages=[{"role": "user", "content": expand_prompt}]
        )
        expanded = response2.content[0].text
        expanded_words = _count_script_words(expanded)
        print(f"   Second pass: {expanded_words} words")
        if expanded_words > word_count:
            script = expanded
    
    return script


def generate_script_openai(stories: list[dict], style: str, duration_mins: int) -> str:
    """Generate podcast script using OpenAI with two-pass approach for length."""
    from openai import OpenAI
    
    client = OpenAI()
    stories_text = _format_stories_for_prompt(stories)
    prompt = _build_script_prompt(stories_text, style, duration_mins)
    target_words = duration_mins * 150

    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[{"role": "user", "content": prompt}],
        max_tokens=8000,
    )
    
    script = response.choices[0].message.content
    word_count = _count_script_words(script)
    print(f"   First pass: {word_count} words (target: {target_words})")
    
    # Two-pass: if too short, ask to expand
    if word_count < target_words * 0.75:
        print(f"   ⚡ Script too short, expanding...")
        expand_prompt = f"""The podcast script below is only {word_count} words but needs to be {target_words} words for a {duration_mins}-minute episode. 

Please rewrite and EXPAND it significantly. Add more discussion, details, reactions, and banter. Keep the [ALEX]: and [JESSICA]: format. Output ONLY the expanded script.

Current script:
{script}"""
        
        response2 = client.chat.completions.create(
            model="gpt-4o",
            messages=[{"role": "user", "content": expand_prompt}],
            max_tokens=8000,
        )
        expanded = response2.choices[0].message.content
        expanded_words = _count_script_words(expanded)
        print(f"   Second pass: {expanded_words} words")
        if expanded_words > word_count:
            script = expanded
    
    return script


def render_audio(script_path: str, output_path: str) -> bool:
    """Render script to audio using render_multihost.py."""
    api_key = os.environ.get("ELEVENLABS_API_KEY")
    if not api_key:
        print("❌ ELEVENLABS_API_KEY not set!")
        return False
    
    cmd = [
        "python3", str(Path(__file__).parent / "render_multihost.py"),
        script_path, output_path, "--resume"
    ]
    
    env = os.environ.copy()
    env["ELEVENLABS_API_KEY"] = api_key
    
    result = subprocess.run(cmd, env=env)
    return result.returncode == 0


def main():
    parser = argparse.ArgumentParser(description="Generate AI news podcast")
    parser.add_argument("--style", choices=["bedtime", "morning", "deep-dive"],
                       default="morning", help="Podcast style")
    parser.add_argument("--duration", type=int, default=10, help="Target duration in minutes")
    parser.add_argument("--hours", type=int, default=24, help="Hours of news to cover")
    parser.add_argument("--stories", type=int, default=8, help="Number of stories")
    parser.add_argument("--script-only", action="store_true", help="Only generate script")
    parser.add_argument("--llm", choices=["anthropic", "openai"], default="anthropic",
                       help="LLM provider for script generation")
    
    args = parser.parse_args()
    
    # Setup output paths
    date_str = datetime.now().strftime("%Y-%m-%d")
    episode_dir = EPISODES_DIR / f"{date_str}-{args.style}"
    episode_dir.mkdir(parents=True, exist_ok=True)
    
    script_path = episode_dir / "script.txt"
    audio_path = episode_dir / "podcast.mp3"
    
    # Step 1: Fetch stories
    print(f"📰 Fetching top {args.stories} stories from last {args.hours} hours...")
    stories = fetch_stories(hours=args.hours, limit=args.stories)
    
    if not stories:
        print("❌ No stories found!")
        sys.exit(1)
    
    print(f"   Found {len(stories)} stories")
    for s in stories[:5]:
        print(f"   • {s['title'][:60]}...")
    
    # Enrich stories with full article content
    print(f"\n📄 Enriching stories with full article content...")
    stories = enrich_stories(stories)
    
    # Save stories
    with open(episode_dir / "stories.json", "w") as f:
        json.dump(stories, f, indent=2)
    
    # Step 2: Generate script
    print(f"\n✍️  Generating {args.duration}-min {args.style} script...")
    
    if args.llm == "anthropic":
        script = generate_script_anthropic(stories, args.style, args.duration)
    else:
        script = generate_script_openai(stories, args.style, args.duration)
    
    with open(script_path, "w") as f:
        f.write(script)
    
    # Count lines and words
    dialogue_lines = len([l for l in script.split("\n") if l.strip().startswith("[")])
    word_count = _count_script_words(script)
    est_duration = word_count / 150
    print(f"   Generated {dialogue_lines} dialogue lines, {word_count} words")
    print(f"   Estimated duration: {est_duration:.1f} minutes")
    print(f"   Script saved: {script_path}")
    
    if args.script_only:
        print("\n✅ Script generation complete!")
        return
    
    # Step 3: Render audio
    print(f"\n🎙️  Rendering audio...")
    if render_audio(str(script_path), str(audio_path)):
        print(f"\n✅ Podcast complete: {audio_path}")
    else:
        print("\n❌ Audio rendering failed")
        sys.exit(1)


if __name__ == "__main__":
    main()
