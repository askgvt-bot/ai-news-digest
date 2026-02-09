#!/usr/bin/env python3
"""
Render a multi-host podcast script using ElevenLabs TTS.
Parses [SPEAKER]: lines and renders each with the appropriate voice.

Usage:
    python render_multihost.py <script.txt> <output.mp3>
    
Environment:
    ELEVENLABS_API_KEY - Required. Your ElevenLabs API key.
"""
import subprocess
import re
import os
import sys
from pathlib import Path

# Default voice mapping - ElevenLabs voice IDs
# Customize in config or override with environment variables
DEFAULT_VOICES = {
    "ALEX": "TX3LPaxmHKxFdv7VOQHJ",      # Liam - Energetic, Social Media Creator
    "JESSICA": "cgSgspJ2msm6clMCkdW9",    # Jessica - Playful, Bright, Warm
    "HOST1": "TX3LPaxmHKxFdv7VOQHJ",      # Alias
    "HOST2": "cgSgspJ2msm6clMCkdW9",      # Alias
}

def get_voices() -> dict[str, str]:
    """Get voice mapping, allowing env overrides."""
    voices = DEFAULT_VOICES.copy()
    # Allow overrides via VOICE_<NAME>=<voice_id>
    for key, value in os.environ.items():
        if key.startswith("VOICE_"):
            name = key[6:].upper()
            voices[name] = value
    return voices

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
                # Convert *action* style annotations to [action] for TTS
                text = re.sub(r'\*(\w+)\*', r'[\1]', text)
                lines.append((speaker, text))
    return lines

def render_line(speaker: str, text: str, output_path: str, voice_id: str) -> bool:
    """Render a single line using sag CLI."""
    api_key = os.environ.get('ELEVENLABS_API_KEY')
    if not api_key:
        print("Error: ELEVENLABS_API_KEY environment variable required")
        sys.exit(1)
    
    cmd = [
        'sag', 'speak',
        '--voice-id', voice_id,
        '--api-key', api_key,
        '-o', output_path,
        text
    ]
    
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if result.returncode == 0:
            print(f"  ✓ {speaker}: {text[:50]}...")
            return True
        else:
            print(f"  ✗ {speaker}: {result.stderr}")
            return False
    except Exception as e:
        print(f"  ✗ {speaker}: {e}")
        return False

def concatenate_audio(clip_paths: list[str], output_path: str):
    """Concatenate audio clips using ffmpeg."""
    import tempfile
    
    with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
        for clip in clip_paths:
            f.write(f"file '{clip}'\n")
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
    else:
        print(f"\n✗ ffmpeg error: {result.stderr.decode()}")

def main():
    if len(sys.argv) < 3:
        print(__doc__)
        print("Example:")
        print("  ELEVENLABS_API_KEY=sk_xxx python render_multihost.py script.txt output.mp3")
        sys.exit(1)
    
    script_path = sys.argv[1]
    output_path = sys.argv[2]
    
    if not os.path.exists(script_path):
        print(f"Error: Script not found: {script_path}")
        sys.exit(1)
    
    output_dir = Path(output_path).parent / "clips"
    output_dir.mkdir(parents=True, exist_ok=True)
    
    voices = get_voices()
    
    print(f"Script: {script_path}")
    print(f"Output: {output_path}")
    print(f"Voices: {', '.join(voices.keys())}\n")
    
    print("Parsing script...")
    lines = parse_script(script_path)
    print(f"Found {len(lines)} lines\n")
    
    print("Rendering audio clips...")
    clip_paths = []
    
    for i, (speaker, text) in enumerate(lines):
        clip_path = output_dir / f"clip_{i:03d}_{speaker.lower()}.mp3"
        voice_id = voices.get(speaker, voices.get("ALEX", list(voices.values())[0]))
        
        if render_line(speaker, text, str(clip_path), voice_id):
            clip_paths.append(str(clip_path))
    
    print(f"\nRendered {len(clip_paths)}/{len(lines)} clips")
    
    if clip_paths:
        print("\nConcatenating audio...")
        concatenate_audio(clip_paths, output_path)
    else:
        print("\nNo clips rendered, skipping concatenation")

if __name__ == "__main__":
    main()
