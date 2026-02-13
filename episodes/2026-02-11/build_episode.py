#!/usr/bin/env python3
"""Build Feb 11 episode with dedup filtering."""
import json
import httpx
import subprocess
import sys
import os
from pathlib import Path

PROJECT = Path(__file__).parent.parent.parent
EPISODE_DIR = Path(__file__).parent

# Yesterday's stories to exclude
YESTERDAY_TITLES = [
    "DLLM-Searcher: Adapting Diffusion Large Language Model for Search Agents",
    "Beyond Static Alignment: Hierarchical Policy Control for LLM Safety",
    "Time Series Reasoning via Process-Verifiable Thinking Data Synthesis",
    "Revisiting Robustness for LLM Safety Alignment via Selective Geometry Control",
    "Cost-Aware Model Selection for Text Classification",
    "TrailBlazer: History-Guided Reinforcement Learning for Black-Box LLM Jailbreaking",
    "compar:IA: The French Government's LLM arena",
    "Evaluating Prompt Engineering Strategies for Sentiment Control",
]

def title_matches_yesterday(title):
    t = title.lower()
    for yt in YESTERDAY_TITLES:
        if yt.lower()[:40] in t or t[:40] in yt.lower():
            return True
    return False

# 1. Fetch stories
print("📰 Fetching stories...")
resp = httpx.get("http://localhost:8400/podcast", params={"hours": 48, "limit": 20}, timeout=30)
stories = resp.json()["stories"]
print(f"   Got {len(stories)} stories")

# 2. Filter
filtered = [s for s in stories if not title_matches_yesterday(s["title"])]
print(f"   After dedup: {len(filtered)} stories")
for s in filtered:
    print(f"   • {s['title'][:70]}")

# 3. Save filtered stories
with open(EPISODE_DIR / "stories.json", "w") as f:
    json.dump(filtered, f, indent=2)

# 4. Generate script via OpenAI
print("\n✍️  Generating script...")
from openai import OpenAI

client = OpenAI()

stories_text = "\n\n".join([
    f"**{s['title']}**\nSource: {s['source']}\n{s.get('summary', '')[:300]}"
    for s in filtered
])

prompt = f"""You are writing an energetic morning AI news podcast for February 11, 2026.
The tone should be upbeat, informative, and engaging - perfect for starting the day.

Write a 10-minute two-host podcast script (~150 lines of dialogue).
Hosts are ALEX (male, analytical, dry humor) and JESSICA (female, warm, curious, occasionally snarky).

Format each line as:
[ALEX]: dialogue here
[JESSICA]: dialogue here

Cover these stories from today's AI news (prioritize the most interesting ones, you don't need to cover all):

{stories_text}

Guidelines:
- Natural, fun conversation - they riff off each other
- Include reactions, hot takes, follow-ups
- Vary sentence length for natural rhythm
- Open with a catchy greeting mentioning it's Tuesday February 11th
- Close with a fun sign-off
- Don't just read headlines - add analysis, humor, and personality
- The Claude agent stealing API keys via Docker is a GREAT story - have fun with it
- The QuitGPT campaign and ChatGPT ads stories connect nicely
"""

response = client.chat.completions.create(
    model="gpt-4o",
    max_tokens=5000,
    messages=[{"role": "user", "content": prompt}]
)

script = response.choices[0].message.content
script_path = EPISODE_DIR / "script.txt"
with open(script_path, "w") as f:
    f.write(script)

dialogue_lines = len([l for l in script.split("\n") if l.strip().startswith("[")])
print(f"   Generated {dialogue_lines} dialogue lines")
print(f"   Saved: {script_path}")

# 5. Render audio
print("\n🎙️  Rendering audio...")
audio_path = EPISODE_DIR / "podcast.mp3"
cmd = [
    sys.executable, str(PROJECT / "scripts" / "render_multihost.py"),
    str(script_path), str(audio_path), "--resume"
]
result = subprocess.run(cmd)
if result.returncode == 0:
    print(f"\n✅ Episode complete: {audio_path}")
else:
    print(f"\n❌ Render failed with code {result.returncode}")
    sys.exit(1)
