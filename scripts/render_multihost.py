#!/usr/bin/env python3 -u
"""
Render a multi-host podcast script using ElevenLabs TTS.
Parses [SPEAKER]: lines and renders each with the appropriate voice.

Features:
- Automatic retries with exponential backoff
- Resume capability (skips existing clips)
- Rate limiting to avoid API throttling
- Progress tracking and failed clip logging

Usage:
    python render_multihost.py <script.txt> <output.mp3>
    python render_multihost.py <script.txt> <output.mp3> --resume  # Skip existing clips
    python render_multihost.py <script.txt> <output.mp3> --retry-failed  # Only retry failed
    
Environment:
    ELEVENLABS_API_KEY - Required. Your ElevenLabs API key.
"""
import subprocess
import re
import os
import sys
import time
import json
from pathlib import Path
from datetime import datetime

# Default voice mapping - ElevenLabs voice IDs
DEFAULT_VOICES = {
    "ALEX": "TX3LPaxmHKxFdv7VOQHJ",      # Liam - Energetic, Social Media Creator
    "JESSICA": "WAhoMTNdLdMoq1j3wf3I",    # Hope - Soft, sultry
    "HOST1": "TX3LPaxmHKxFdv7VOQHJ",      # Alias
    "HOST2": "WAhoMTNdLdMoq1j3wf3I",      # Alias
}

# Reliability settings
MAX_RETRIES = 3
INITIAL_BACKOFF = 2  # seconds
RATE_LIMIT_DELAY = 0.5  # seconds between API calls


def get_voices() -> dict[str, str]:
    """Get voice mapping, allowing env overrides."""
    voices = DEFAULT_VOICES.copy()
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


def render_line_with_retry(speaker: str, text: str, output_path: str, voice_id: str) -> tuple[bool, str]:
    """
    Render a single line using sag CLI with retry logic.
    Returns (success, error_message).
    """
    api_key = os.environ.get('ELEVENLABS_API_KEY')
    if not api_key:
        return False, "ELEVENLABS_API_KEY not set"
    
    cmd = [
        'sag', 'speak',
        '--voice-id', voice_id,
        '--api-key', api_key,
        '-o', output_path,
        text
    ]
    
    last_error = ""
    for attempt in range(MAX_RETRIES):
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            if result.returncode == 0:
                # Verify file was created and has content
                if os.path.exists(output_path) and os.path.getsize(output_path) > 1000:
                    return True, ""
                else:
                    last_error = "Output file missing or too small"
            else:
                last_error = result.stderr.strip() or f"Exit code {result.returncode}"
                
                # Check for quota exceeded - no point retrying
                if "quota_exceeded" in last_error or "credits remaining" in last_error.lower():
                    print(f"    ✗ Quota exceeded - need more ElevenLabs credits")
                    return False, "Quota exceeded - no credits remaining"
                
                # Check for rate limiting - worth retrying with backoff
                if "rate" in last_error.lower() or "429" in last_error:
                    wait_time = INITIAL_BACKOFF * (2 ** attempt) * 2  # Extra wait for rate limits
                    print(f"    Rate limited, waiting {wait_time}s...")
                    time.sleep(wait_time)
                    continue
                    
        except subprocess.TimeoutExpired:
            last_error = "Timeout (120s)"
        except Exception as e:
            last_error = str(e)
        
        # Exponential backoff before retry
        if attempt < MAX_RETRIES - 1:
            wait_time = INITIAL_BACKOFF * (2 ** attempt)
            print(f"    Retry {attempt + 1}/{MAX_RETRIES} in {wait_time}s... ({last_error})")
            time.sleep(wait_time)
    
    return False, last_error


def load_progress(progress_file: str) -> dict:
    """Load progress from file."""
    if os.path.exists(progress_file):
        with open(progress_file, 'r') as f:
            return json.load(f)
    return {"completed": [], "failed": {}, "started": None}


def save_progress(progress_file: str, progress: dict):
    """Save progress to file."""
    with open(progress_file, 'w') as f:
        json.dump(progress, f, indent=2)


def concatenate_audio(clip_paths: list[str], output_path: str) -> bool:
    """Concatenate audio clips using ffmpeg."""
    import tempfile
    
    # Filter to only existing files with absolute paths
    existing_clips = [os.path.abspath(p) for p in clip_paths if os.path.exists(p)]
    if not existing_clips:
        print("No clips to concatenate")
        return False
    
    with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
        for clip in existing_clips:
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
        return True
    else:
        print(f"\n✗ ffmpeg error: {result.stderr.decode()}")
        return False


def main():
    # Parse arguments
    args = sys.argv[1:]
    resume_mode = "--resume" in args
    retry_failed = "--retry-failed" in args
    render_missing = "--missing" in args
    args = [a for a in args if not a.startswith("--")]
    
    if len(args) < 2:
        print(__doc__)
        print("\nOptions:")
        print("  --resume       Skip clips that already exist")
        print("  --retry-failed Only render previously failed clips")
        print("  --missing      Render any missing clips (files that don't exist)")
        print("\nExample:")
        print("  ELEVENLABS_API_KEY=sk_xxx python render_multihost.py script.txt output.mp3 --resume")
        sys.exit(1)
    
    script_path = args[0]
    output_path = args[1]
    
    if not os.path.exists(script_path):
        print(f"Error: Script not found: {script_path}")
        sys.exit(1)
    
    output_dir = Path(output_path).parent / "clips"
    output_dir.mkdir(parents=True, exist_ok=True)
    progress_file = output_dir / "render_progress.json"
    
    voices = get_voices()
    
    print(f"Script: {script_path}")
    print(f"Output: {output_path}")
    print(f"Voices: {', '.join(voices.keys())}")
    mode_str = "resume" if resume_mode else "retry-failed" if retry_failed else "missing only" if render_missing else "full render"
    print(f"Mode: {mode_str}\n")
    
    # Parse script
    print("Parsing script...")
    lines = parse_script(script_path)
    print(f"Found {len(lines)} lines\n")
    
    # Load previous progress
    progress = load_progress(str(progress_file))
    if not progress["started"]:
        progress["started"] = datetime.now().isoformat()
    
    # Determine which clips to render
    clips_to_render = []
    for i, (speaker, text) in enumerate(lines):
        clip_path = output_dir / f"clip_{i:03d}_{speaker.lower()}.mp3"
        clip_exists = os.path.exists(clip_path) and os.path.getsize(clip_path) > 1000
        
        if retry_failed:
            # Only retry previously failed clips (tracked in progress file)
            if str(i) in progress.get("failed", {}):
                clips_to_render.append((i, speaker, text, str(clip_path)))
        elif render_missing:
            # Render any clips where the file doesn't exist
            if not clip_exists:
                clips_to_render.append((i, speaker, text, str(clip_path)))
        elif resume_mode:
            # Skip existing clips (same as --missing but called differently)
            if not clip_exists:
                clips_to_render.append((i, speaker, text, str(clip_path)))
        else:
            # Full render - do everything
            clips_to_render.append((i, speaker, text, str(clip_path)))
    
    print(f"Clips to render: {len(clips_to_render)}/{len(lines)}\n")
    
    if not clips_to_render:
        print("All clips already rendered!")
    else:
        # Quick quota check with a tiny request
        print("Checking ElevenLabs quota...")
        test_result = subprocess.run(
            ['sag', 'speak', '--voice-id', list(voices.values())[0],
             '--api-key', os.environ.get('ELEVENLABS_API_KEY', ''),
             '-o', '/dev/null', 'test'],
            capture_output=True, text=True, timeout=30
        )
        if "quota_exceeded" in test_result.stderr or "credits remaining" in test_result.stderr.lower():
            print("\n✗ ElevenLabs quota exceeded! Need more credits to continue.")
            print("  Visit https://elevenlabs.io to add credits.")
            sys.exit(1)
        print("✓ Quota OK\n")
        
        print("Rendering audio clips...")
        rendered = 0
        failed = 0
        
        for idx, (i, speaker, text, clip_path) in enumerate(clips_to_render):
            voice_id = voices.get(speaker, voices.get("ALEX", list(voices.values())[0]))
            
            print(f"[{idx+1}/{len(clips_to_render)}] Clip {i:03d} - {speaker}: {text[:40]}...")
            
            success, error = render_line_with_retry(speaker, text, clip_path, voice_id)
            
            if success:
                print(f"  ✓ Done")
                rendered += 1
                progress["completed"].append(i)
                if str(i) in progress.get("failed", {}):
                    del progress["failed"][str(i)]
            else:
                print(f"  ✗ Failed: {error}")
                failed += 1
                if "failed" not in progress:
                    progress["failed"] = {}
                progress["failed"][str(i)] = {"error": error, "text": text[:100], "speaker": speaker}
            
            # Save progress after each clip
            save_progress(str(progress_file), progress)
            
            # Rate limiting delay
            time.sleep(RATE_LIMIT_DELAY)
        
        print(f"\n{'='*50}")
        print(f"Rendered: {rendered}/{len(clips_to_render)}")
        if failed > 0:
            print(f"Failed: {failed} (run with --retry-failed to retry)")
            print(f"Failed clips: {list(progress.get('failed', {}).keys())}")
    
    # Concatenate all clips (including previously rendered)
    print("\nConcatenating audio...")
    all_clip_paths = []
    for i, (speaker, text) in enumerate(lines):
        clip_path = output_dir / f"clip_{i:03d}_{speaker.lower()}.mp3"
        all_clip_paths.append(str(clip_path))
    
    success = concatenate_audio(all_clip_paths, output_path)
    
    # Final status
    existing_clips = [p for p in all_clip_paths if os.path.exists(p) and os.path.getsize(p) > 1000]
    missing = len(lines) - len(existing_clips)
    
    print(f"\n{'='*50}")
    print(f"Total clips: {len(existing_clips)}/{len(lines)}")
    if missing > 0:
        print(f"Missing: {missing} clips")
        missing_indices = [i for i, p in enumerate(all_clip_paths) 
                          if not (os.path.exists(p) and os.path.getsize(p) > 1000)]
        print(f"Missing clip indices: {missing_indices}")
        print(f"\nRun with --retry-failed to attempt missing clips")
    else:
        print("✓ All clips rendered successfully!")
    
    if success:
        # Get duration
        try:
            result = subprocess.run(
                ['ffprobe', '-i', output_path, '-show_entries', 'format=duration', 
                 '-v', 'quiet', '-of', 'csv=p=0'],
                capture_output=True, text=True
            )
            duration = float(result.stdout.strip())
            minutes = int(duration // 60)
            seconds = int(duration % 60)
            print(f"Duration: {minutes}:{seconds:02d}")
        except:
            pass


if __name__ == "__main__":
    main()
