"""Audio preparation for transcription with ffmpeg/ffprobe (TS transcriber.service.ts): 10-minute mono 16 kHz
32 kbps MP3 chunks (~2.4 MB each, far under the 25 MB API limit) and the duration probe.

Binaries come from FAC_FFMPEG_PATH / FAC_FFPROBE_PATH (default: ffmpeg / ffprobe on PATH). When ffmpeg is
missing, ``FfmpegMissing`` is raised so the transcription job can fail with a clear message instead of
retrying."""
import os
import re
import shutil
import subprocess
from typing import List, Optional

CHUNK_SECONDS = 600


class FfmpegMissing(RuntimeError):
    def __init__(self):
        super().__init__("ffmpeg is not installed on this server")


class NoAudioTrack(RuntimeError):
    def __init__(self):
        super().__init__("No audio track found in the recording")


def ffmpeg_path() -> str:
    path = (os.getenv("FAC_FFMPEG_PATH") or "").strip()
    if path:
        return path
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def ffprobe_path() -> str:
    return (os.getenv("FAC_FFPROBE_PATH") or "ffprobe").strip()


def ffmpeg_available() -> bool:
    exe = ffmpeg_path()
    return bool(shutil.which(exe) or (os.path.exists(exe) and os.path.isfile(exe)))


def probe_duration(path: str) -> Optional[float]:
    """Duration in seconds, or None when unknown (browser webm often has no duration header)."""
    exe = shutil.which(ffprobe_path())
    if exe:
        try:
            res = subprocess.run([exe, "-v", "error", "-show_entries", "format=duration", "-of",
                                  "default=nw=1:nk=1", path], capture_output=True, text=True, timeout=60)
            n = float((res.stdout or "").strip())
            if n > 0:
                return n
        except (ValueError, subprocess.SubprocessError, OSError):
            pass
    return None if os.path.getsize(path) else 0.0


def split_audio(path: str, out_dir: str, chunk_seconds: int = CHUNK_SECONDS) -> List[str]:
    """Convert ``path`` to chunk000.mp3, chunk001.mp3, ... in ``out_dir``; returns the sorted file names."""
    exe = shutil.which(ffmpeg_path())
    if not exe:
        raise FfmpegMissing()
    res = subprocess.run(
        [exe, "-hide_banner", "-loglevel", "error", "-y", "-i", path, "-vn", "-ac", "1", "-ar", "16000",
         "-b:a", "32k", "-f", "segment", "-segment_time", str(chunk_seconds), "-reset_timestamps", "1",
         os.path.join(out_dir, "chunk%03d.mp3")],
        capture_output=True, text=True, timeout=30 * 60)
    chunks = sorted(f for f in os.listdir(out_dir) if re.fullmatch(r"chunk\d{3}\.mp3", f))
    if not chunks:
        if res.returncode != 0 and "does not contain any stream" not in (res.stderr or ""):
            raise RuntimeError(f"ffmpeg failed with exit code {res.returncode}")
        raise NoAudioTrack()
    return chunks
