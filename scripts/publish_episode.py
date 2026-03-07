#!/usr/bin/env python3
"""
Publish a podcast episode to Cloudflare R2 and update the RSS feed.

Usage:
    python publish_episode.py --date 2026-02-11
    python publish_episode.py  # defaults to today

Steps:
1. Upload mp3 to R2 (episodes/<date>.mp3)
2. Generate RSS item from stories.json + script metadata
3. Download current feed.xml from R2, prepend new item, re-upload
"""
import argparse
import subprocess
import json
import os
import sys
import re
from datetime import datetime
from pathlib import Path
from email.utils import formatdate
from time import mktime

EPISODES_DIR = Path(__file__).parent.parent / "episodes"
FEED_PATH = Path(__file__).parent.parent / "feed.xml"

R2_BUCKET = "gvt-podcast"
R2_ENDPOINT = "https://d8334bc4499013047aef904302725b93.r2.cloudflarestorage.com"
R2_PUBLIC_BASE = "https://pub-8edcf00b602e4f77ab5a5eb58186613f.r2.dev"
AWS_PROFILE = "r2"


def aws_cmd(args: list[str]) -> subprocess.CompletedProcess:
    """Run aws CLI with R2 profile."""
    cmd = ["aws", "s3", *args, "--endpoint-url", R2_ENDPOINT, "--profile", AWS_PROFILE]
    return subprocess.run(cmd, capture_output=True, text=True)


def upload_file(local_path: str, r2_key: str, content_type: str = None) -> bool:
    """Upload a file to R2."""
    args = ["cp", local_path, f"s3://{R2_BUCKET}/{r2_key}"]
    if content_type:
        args += ["--content-type", content_type]
    result = aws_cmd(args)
    if result.returncode != 0:
        print(f"❌ Upload failed: {result.stderr}")
        return False
    print(f"✅ Uploaded: {r2_key}")
    return True


def download_file(r2_key: str, local_path: str) -> bool:
    """Download a file from R2."""
    result = aws_cmd(["cp", f"s3://{R2_BUCKET}/{r2_key}", local_path])
    return result.returncode == 0


def get_mp3_duration(path: str) -> str:
    """Get duration of mp3 as MM:SS string."""
    try:
        result = subprocess.run(
            ["ffprobe", "-i", path, "-show_entries", "format=duration",
             "-v", "quiet", "-of", "csv=p=0"],
            capture_output=True, text=True
        )
        seconds = float(result.stdout.strip())
        mins = int(seconds // 60)
        secs = int(seconds % 60)
        return f"{mins}:{secs:02d}"
    except:
        return "5:00"


def get_file_size(path: str) -> int:
    """Get file size in bytes."""
    return os.path.getsize(path)


def generate_description(stories: list[dict]) -> tuple[str, str]:
    """Generate plain and HTML descriptions from stories."""
    titles = [s["title"] for s in stories]
    
    plain = "Today's AI news covers: " + ", ".join(titles[:6])
    if len(titles) > 6:
        plain += f", and {len(titles) - 6} more stories"
    plain += "."
    
    html_items = "\n".join(f"<li>{t}</li>" for t in titles[:8])
    html = f"<p>Today's AI news digest:</p>\n<ul>\n{html_items}\n</ul>"
    
    return plain, html


def build_rss_item(date_str: str, mp3_url: str, file_size: int,
                   duration: str, description: str, html_desc: str,
                   artwork_url: str = None) -> str:
    """Build an RSS <item> XML block."""
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    pub_date = formatdate(mktime(dt.timetuple()), usegmt=True)
    
    # Format nice title
    title = f"AI News Digest - {dt.strftime('%b %d, %Y')}"
    
    artwork_tag = ''
    if artwork_url:
        artwork_tag = f'\n      <itunes:image href="{artwork_url}"/>'

    
    return f"""    <item>
      <title>{title}</title>
      <description>{description}</description>
      <content:encoded><![CDATA[{html_desc}]]></content:encoded>
      <pubDate>{pub_date}</pubDate>
      <enclosure url="{mp3_url}" 
                 length="{file_size}" 
                 type="audio/mpeg"/>
      <guid isPermaLink="false">gvt-ai-podcast-{date_str}</guid>
      <itunes:duration>{duration}</itunes:duration>
      <itunes:explicit>false</itunes:explicit>
      <itunes:episodeType>full</itunes:episodeType>{artwork_tag}
    </item>"""


def update_feed(new_item: str, feed_path: str) -> bool:
    """Insert new item at top of feed, save, and upload."""
    with open(feed_path, "r") as f:
        feed = f.read()
    
    # Check if this episode's guid already exists
    guid_match = re.search(r'<guid[^>]*>([^<]+)</guid>', new_item)
    if guid_match and guid_match.group(1) in feed:
        print(f"⚠️  Episode already in feed (guid: {guid_match.group(1)}), skipping feed update")
        return True
    
    # Insert after the closing </image> tag (before first <item>)
    insert_point = feed.find("</image>")
    if insert_point == -1:
        # Fallback: insert before first <item>
        insert_point = feed.find("<item>")
        if insert_point == -1:
            # Fallback: insert before </channel>
            insert_point = feed.find("</channel>")
        feed = feed[:insert_point] + "\n" + new_item + "\n\n" + feed[insert_point:]
    else:
        insert_point = feed.find("\n", insert_point) + 1
        feed = feed[:insert_point] + "\n" + new_item + "\n" + feed[insert_point:]
    
    with open(feed_path, "w") as f:
        f.write(feed)
    
    print(f"✅ Feed updated: {feed_path}")
    return True


def main():
    parser = argparse.ArgumentParser(description="Publish podcast episode to R2")
    parser.add_argument("--date", type=str, default=datetime.now().strftime("%Y-%m-%d"),
                       help="Episode date (YYYY-MM-DD)")
    args = parser.parse_args()
    
    date_str = args.date
    
    # Find episode directory (could be date or date-style)
    episode_dir = EPISODES_DIR / date_str
    if not episode_dir.exists():
        # Try with style suffix
        for d in EPISODES_DIR.iterdir():
            if d.is_dir() and d.name.startswith(date_str):
                episode_dir = d
                break
    
    if not episode_dir.exists():
        print(f"❌ Episode directory not found: {episode_dir}")
        sys.exit(1)
    
    mp3_path = episode_dir / "podcast.mp3"
    stories_path = episode_dir / "stories.json"
    
    if not mp3_path.exists():
        print(f"❌ No podcast.mp3 found in {episode_dir}")
        sys.exit(1)
    
    # Load stories
    stories = []
    if stories_path.exists():
        with open(stories_path) as f:
            stories = json.load(f)
    
    # Get metadata
    duration = get_mp3_duration(str(mp3_path))
    file_size = get_file_size(str(mp3_path))
    description, html_desc = generate_description(stories)
    
    print(f"📦 Episode: {date_str}")
    print(f"   Duration: {duration}")
    print(f"   Size: {file_size / 1024 / 1024:.1f}MB")
    print(f"   Stories: {len(stories)}")
    
    # Step 1: Upload MP3
    r2_key = f"episodes/{date_str}.mp3"
    mp3_url = f"{R2_PUBLIC_BASE}/{r2_key}"
    
    print(f"\n📤 Uploading mp3 to R2...")
    if not upload_file(str(mp3_path), r2_key, "audio/mpeg"):
        sys.exit(1)
    
    # Step 2: Download current feed
    print(f"\n📥 Downloading current feed.xml...")
    download_file("feed.xml", str(FEED_PATH))
    
    # Step 3: Build new RSS item
    new_item = build_rss_item(date_str, mp3_url, file_size, duration,
                               description, html_desc)
    
    # Step 4: Update feed
    print(f"\n📝 Updating feed...")
    if not update_feed(new_item, str(FEED_PATH)):
        sys.exit(1)
    
    # Step 5: Upload updated feed
    print(f"\n📤 Uploading updated feed.xml...")
    if not upload_file(str(FEED_PATH), "feed.xml", "application/xml"):
        sys.exit(1)
    
    print(f"\n🎉 Published!")
    print(f"   MP3: {mp3_url}")
    print(f"   Feed: {R2_PUBLIC_BASE}/feed.xml")
    
    # Step 6: Generate LinkedIn post draft
    print(f"\n📝 Generating LinkedIn post draft...")
    try:
        linkedin_result = subprocess.run(
            [sys.executable, str(Path(__file__).parent / "generate_linkedin_post.py"), "--date", date_str],
            capture_output=True, text=True, timeout=120
        )
        if linkedin_result.returncode == 0:
            linkedin_path = episode_dir / "linkedin_post.md"
            if linkedin_path.exists():
                print(f"   LinkedIn draft: {linkedin_path}")
            else:
                print(f"   LinkedIn script ran but no output file found")
        else:
            print(f"   LinkedIn generation failed: {linkedin_result.stderr[:200]}")
    except Exception as e:
        print(f"   LinkedIn generation skipped: {e}")


if __name__ == "__main__":
    main()
