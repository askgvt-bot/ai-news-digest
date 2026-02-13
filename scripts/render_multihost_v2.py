#!/usr/bin/env python3
"""
Render a multi-host podcast script using ElevenLabs TTS API directly.
More reliable than CLI with better error handling and rate limiting.

Usage:
    python render_multihost_v2.py <script.txt> <output.mp3>
    
Environment:
    ELEVENLABS_API_KEY - Required. Your ElevenLabs API key.
"""
import httpx
import re
import os
import sys
import time
from pathlib import Path

# Voice mapping - ElevenLabs voice IDs
VOICES = {
    "ALEX": "TX3LPaxmHKxFdv7VOQHJ",      # Liam - Energetic
    "JESSICA": "WAhoMTNdLdMoq1j3wf3I",    # Hope - Smooth sultry
    "NICK": "pNInz6obpgDQGcFmaJgB",       # Adam - Deep
    "HOST1": "TX3LPaxmHKxFdv7VOQHJ",
    "HOST2": "WAhoMTNdLdMoq1j3wf3I",
}

API_BASE = "https://api.elevenlabs.io/v1"


def get_api_key() -> str:
    key = os.environ.get('ELEVENLABS_API_KEY')
    if not key:
        print("Error: ELEVENLABS_API_KEY environment variable required")
        sys.exit(1)
    return key


def parse_script(script_path: str) -> list[tuple[str, str]]:
    """Parse script into list of (speaker, line) tuples."""
    lines = []
    pattern = r'\[(\w+)\]:\s*(.+)'
    
    with open(script_path, 'r') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            match = re.match(pattern, line)
            if match:
                speaker = match.group(1).upper()
                text = match.group(2)
                lines.append((speaker, text))
    return lines


def render_line_api(text: str, voice_id: str, output_path: str, api_key: str) -> bool:
    """Render a single line using ElevenLabs API directly."""
    url = f"{API_BASE}/text-to-speech/{voice_id}"
    
    headers = {
        "Accept": "audio/mpeg",
        "Content-Type": "application/json",
        "xi-api-key": api_key
    }
    
    data = {
        "text": text,
        "model_id": "eleven_multilingual_v2",
        "voice_settings": {
            "stability": 0.5,
            "similarity_boost": 0.75
        }
    }
    
    try:
        with httpx.Client(timeout=60.0) as client:
            response = client.post(url, headers=headers, json=data)
            
            if response.status_code == 200:
                with open(output_path, 'wb') as f:
                    f.write(response.content)
                return True
            elif response.status_code == 429:
                print(f"    Rate limited, waiting 30s...")
                time.sleep(30)
                return render_line_api(text, voice_id, output_path, api_key)
            else:
                print(f"    API error {response.status_code}: {response.text[:100]}")
                return False
    except httpx.TimeoutException:
        print(f"    Timeout, retrying...")
        time.sleep(5)
        return render_line_api(text, voice_id, output_path, api_key)
    except Exception as e:
        print(f"    Error: {e}")
        return False


def concatenate_audio(clip_paths: list[str], output_path: str):
    """Concatenate audio clips using ffmpeg."""
    import subprocess
    import tempfile
    
    # Write concat file with absolute paths
    with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
        for clip in clip_paths:
            abs_path = os.path.abspath(clip)
            f.write(f"file '{abs_path}'\n")
        list_file = f.name
    
    cmd = [
        'ffmpeg', '-y', '-f', 'concat', '-safe', '0',
        '-i', list_file,
        '-c:a', 'libmp3lame', '-b:a', '128k',
        output_path
    ]
    
    result = subprocess.run(cmd, capture_output=True)
    os.unlink(list_file)
    
    if result.returncode == 0:
        print(f"\n✓ Final audio: {output_path}")
        # Show duration
        probe = subprocess.run(
            ['ffprobe', '-v', 'quiet', '-show_entries', 'format=duration',
             '-of', 'default=noprint_wrappers=1:nokey=1', output_path],
            capture_output=True, text=True
        )
        if probe.returncode == 0:
            duration = float(probe.stdout.strip())
            mins, secs = divmod(int(duration), 60)
            print(f"  Duration: {mins}:{secs:02d}")
        return True
    else:
        print(f"\n✗ ffmpeg error: {result.stderr.decode()}")
        return False


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    
    script_path = sys.argv[1]
    output_path = sys.argv[2]
    
    if not os.path.exists(script_path):
        print(f"Error: Script not found: {script_path}")
        sys.exit(1)
    
    api_key = get_api_key()
    
    # Setup output directory
    output_dir = Path(output_path).parent / "clips"
    output_dir.mkdir(parents=True, exist_ok=True)
    
    print(f"Script: {script_path}")
    print(f"Output: {output_path}")
    print(f"Clips dir: {output_dir}\n")
    
    # Parse script
    print("Parsing script...")
    lines = parse_script(script_path)
    print(f"Found {len(lines)} lines\n")
    
    # Check existing clips (for resume support)
    existing_clips = set(output_dir.glob("clip_*.mp3"))
    print(f"Existing clips: {len(existing_clips)}\n")
    
    # Render clips
    print("Rendering audio clips...")
    clip_paths = []
    failed = 0
    
    for i, (speaker, text) in enumerate(lines):
        clip_path = output_dir / f"clip_{i:03d}_{speaker.lower()}.mp3"
        voice_id = VOICES.get(speaker, VOICES["ALEX"])
        
        # Skip if already rendered
        if clip_path.exists() and clip_path.stat().st_size > 1000:
            print(f"  [{i+1}/{len(lines)}] ✓ {speaker}: (cached)")
            clip_paths.append(str(clip_path))
            continue
        
        print(f"  [{i+1}/{len(lines)}] {speaker}: {text[:40]}...", end=" ", flush=True)
        
        if render_line_api(text, voice_id, str(clip_path), api_key):
            print("✓")
            clip_paths.append(str(clip_path))
        else:
            print("✗")
            failed += 1
        
        # Small delay to avoid rate limits
        time.sleep(0.5)
    
    print(f"\nRendered {len(clip_paths)}/{len(lines)} clips ({failed} failed)")
    
    if len(clip_paths) == len(lines):
        print("\nConcatenating audio...")
        concatenate_audio(clip_paths, output_path)
    elif clip_paths:
        print("\nSome clips failed. Concatenating available clips...")
        concatenate_audio(clip_paths, output_path)
    else:
        print("\nNo clips rendered!")
        sys.exit(1)


if __name__ == "__main__":
    main()
