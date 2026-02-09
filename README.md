# AI News Digest 🎙️

A multi-host AI podcast generator that creates natural-sounding conversations from daily AI news.

## Features

- **Multi-host format**: Two (or more) AI hosts discuss the news naturally
- **Natural conversation**: Back-and-forth banter, reactions, jokes, and different perspectives
- **ElevenLabs TTS**: High-quality voice synthesis with distinct voices per host
- **Automated pipeline**: News aggregation → Script generation → Multi-voice rendering → Final podcast

## How It Works

```
1. News Aggregation (Brave Search API)
   ↓
2. Conversation Script Generation (LLM)
   ↓
3. Multi-Voice Rendering (ElevenLabs)
   ↓
4. Audio Stitching (ffmpeg)
   ↓
5. Podcast RSS Feed
```

## Quick Start

### Prerequisites

- Python 3.11+
- [sag](https://github.com/steipete/sag) - ElevenLabs TTS CLI
- ffmpeg
- ElevenLabs API key

### Installation

```bash
git clone https://github.com/askgvt-bot/ai-news-digest.git
cd ai-news-digest
pip install -r requirements.txt
```

### Usage

1. Write a conversation script in the format:
```
[ALEX]: Hey, welcome to the show!
[JESSICA]: Great to be here. What's the big news today?
[ALEX]: *laughs* Where do I even start...
```

2. Render the multi-host podcast:
```bash
export ELEVENLABS_API_KEY="your-api-key"
python scripts/render_multihost.py episodes/script.txt episodes/output.mp3
```

### Voice Configuration

Default voices (ElevenLabs premade):
- **ALEX**: Liam - Energetic, Social Media Creator
- **JESSICA**: Jessica - Playful, Bright, Warm

Override via environment:
```bash
export VOICE_ALEX="your-voice-id"
export VOICE_JESSICA="another-voice-id"
```

## Script Format

```
[SPEAKER]: Dialogue text here.
[SPEAKER]: You can use *actions* like *laughs* or *sighs*.
[SPEAKER]: They'll be converted to [laughs] for TTS.
```

Supported annotations:
- `*laughs*` → `[laughs]`
- `*sighs*` → `[sighs]`
- Any `*action*` → `[action]`

## Project Structure

```
ai-news-digest/
├── scripts/
│   ├── render_multihost.py   # Multi-voice TTS renderer
│   └── aggregate.py          # News aggregation
├── episodes/
│   ├── clips/                # Individual voice clips
│   └── *.mp3                 # Final episodes
├── feed/
│   └── feed.xml              # Podcast RSS feed
├── samples/
│   └── *.txt                 # Example scripts
└── requirements.txt
```

## Roadmap

- [ ] Automatic news-to-script generation
- [ ] Cloudflare R2 hosting for podcast feed
- [ ] Apple Podcasts private feed
- [ ] Configurable host personalities
- [ ] Background music/ambience
- [ ] Cron-based daily automation

## License

MIT

## Credits

Built with:
- [ElevenLabs](https://elevenlabs.io/) - AI voice synthesis
- [sag](https://github.com/steipete/sag) - ElevenLabs CLI
- [Brave Search](https://brave.com/search/api/) - News aggregation
