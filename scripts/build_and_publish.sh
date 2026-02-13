#!/bin/bash
# Full pipeline: fetch news → filter dupes → generate script → render audio → publish to R2
# Designed to be called from OpenClaw cron

set -e

cd /Users/nicholashalstead/Projects/ai-news-digest

DATE=$(date +%Y-%m-%d)
EPISODE_DIR="episodes/$DATE"
YESTERDAY=$(date -v-1d +%Y-%m-%d)

echo "🎙️ Building podcast for $DATE"

# Ensure news API is running
if ! curl -s http://localhost:8400/ > /dev/null 2>&1; then
    echo "Starting news research API..."
    cd /Users/nicholashalstead/Projects/ai-news-research
    nohup python3 main.py serve > /tmp/news-api.log 2>&1 &
    sleep 5
    cd /Users/nicholashalstead/Projects/ai-news-digest
fi

# Run the pipeline
export ELEVENLABS_API_KEY="sk_d44b9d2001f4a3a7b2b705e42a280ddb0563f1576e8c7ba4"

python3 scripts/generate_podcast.py --style morning --duration 10 --stories 12 --hours 24

# Publish to R2
python3 scripts/publish_episode.py --date "$DATE"

echo "✅ Done! Episode published for $DATE"
