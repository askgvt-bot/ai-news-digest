#!/usr/bin/env python3
"""
Render a multi-host podcast script using Voicebox (local Qwen3-TTS via MLX).

Usage:
    python render_multihost_v2.py <script.txt> <output.mp3>
    
Environment:
    VOICEBOX_URL - Voicebox server URL (default: http://localhost:8100)
"""
import httpx
import re
import os
import sys
import time
import subprocess
from pathlib import Path

# === TTS (Voicebox - local Qwen3-TTS via MLX) ===
VOICEBOX_URL = os.environ.get("VOICEBOX_URL", "http://localhost:8100")

# Voicebox profile IDs
VOICEBOX_PROFILES = {
    "NICK": "bbc38efe-57c7-46d0-a992-78dfe3e62072",
    "ALEX": "bbc38efe-57c7-46d0-a992-78dfe3e62072",      # Alex = Nick voice (Adam)
    "HOST1": "bbc38efe-57c7-46d0-a992-78dfe3e62072",
    "JESSICA": "fbb0a330-5a50-454a-a079-3847c5cfe86f",    # Jessica = Hope voice
    "HOST2": "fbb0a330-5a50-454a-a079-3847c5cfe86f",
}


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


def _wait_for_voicebox(max_wait: int = 120) -> bool:
    """Wait for Voicebox to become healthy (it auto-restarts via launchd)."""
    import time as _time
    for i in range(max_wait // 5):
        try:
            r = httpx.get(f"{VOICEBOX_URL}/health", timeout=5.0)
            if r.status_code == 200:
                return True
        except Exception:
            pass
        if i == 0:
            print(f"\n    ⏳ Waiting for Voicebox to restart...", end="", flush=True)
        else:
            print(".", end="", flush=True)
        _time.sleep(5)
    print(" timeout!")
    return False


def render_line_voicebox(text: str, speaker: str, output_path: str, max_retries: int = 3) -> bool:
    """Render a single line using local Voicebox (Qwen3-TTS via MLX)."""
    profile_id = VOICEBOX_PROFILES.get(speaker, VOICEBOX_PROFILES["NICK"])

    for attempt in range(max_retries):
        try:
            with httpx.Client(timeout=300.0) as client:
                response = client.post(f"{VOICEBOX_URL}/generate", json={
                    "text": text, "profile_id": profile_id, "language": "en"
                })
                if response.status_code != 200:
                    print(f"    Voicebox error {response.status_code}: {response.text[:100]}")
                    return False
                audio_id = response.json()["id"]

                audio_resp = client.get(f"{VOICEBOX_URL}/audio/{audio_id}")
                if audio_resp.status_code != 200:
                    return False

                wav_path = output_path.replace('.mp3', '.wav')
                with open(wav_path, 'wb') as f:
                    f.write(audio_resp.content)

                result = subprocess.run(
                    ['ffmpeg', '-y', '-i', wav_path, '-b:a', '192k', output_path],
                    capture_output=True)
                if os.path.exists(wav_path) and wav_path != output_path:
                    os.remove(wav_path)
                return result.returncode == 0

        except Exception as e:
            print(f"    Voicebox error: {e}")
            if attempt < max_retries - 1:
                # Wait for Voicebox to auto-restart (launchd KeepAlive)
                if _wait_for_voicebox():
                    print(f"  Retrying ({attempt + 2}/{max_retries})...", end=" ", flush=True)
                    continue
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
        
        # Skip if already rendered
        if clip_path.exists() and clip_path.stat().st_size > 1000:
            print(f"  [{i+1}/{len(lines)}] ✓ {speaker}: (cached)")
            clip_paths.append(str(clip_path))
            continue
        
        print(f"  [{i+1}/{len(lines)}] {speaker}: {text[:40]}...", end=" ", flush=True)
        
        success = render_line_voicebox(text, speaker, str(clip_path))
        
        if success:
            print("✓")
            clip_paths.append(str(clip_path))
        else:
            print("✗")
            failed += 1
        
        time.sleep(2)  # Give Voicebox time to release GPU memory between clips
    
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
