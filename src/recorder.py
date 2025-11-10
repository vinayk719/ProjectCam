# import os, time
# from pathlib import Path
# import cv2
# import ffmpeg
# from datetime import datetime

# CAP_DIR = Path("captured/alerts")
# CAP_DIR.mkdir(parents=True, exist_ok=True)

# def save_snapshot(frame, camera_name):
#     fname = CAP_DIR / f"{camera_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"
#     cv2.imwrite(str(fname), frame)
#     return str(fname)

# def save_clip_from_stream(rtsp_url, duration=5, camera_name="cam"):
#     # uses ffmpeg to write local clip from RTSP
#     out = CAP_DIR / f"{camera_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.mp4"
#     try:
#         (
#             ffmpeg
#             .input(rtsp_url, rtsp_transport='tcp', t=duration)
#             .output(str(out), vcodec='copy', acodec='copy', loglevel='error')
#             .run()
#         )
#         return str(out)
#     except Exception as e:
#         print("ffmpeg clip error:", e)
#         return None


# src/recorder.py
import os
import time
import shutil
import subprocess
from pathlib import Path
from datetime import datetime

import cv2

CAP_DIR = Path("captured/alerts")
CAP_DIR.mkdir(parents=True, exist_ok=True)

def _timestamp():
    return datetime.now().strftime("%Y%m%d_%H%M%S")

def _outfile(camera_name: str, ext: str) -> Path:
    return CAP_DIR / f"{camera_name}_{_timestamp()}.{ext}"

def _file_ok(p: Path) -> bool:
    try:
        return p.exists() and p.stat().st_size > 0
    except Exception:
        return False

def _ffmpeg_path() -> str | None:
    """
    Find FFmpeg binary. Allow override via FFMPEG_PATH env var,
    else use PATH via shutil.which.
    """
    custom = os.getenv("FFMPEG_PATH")
    if custom and Path(custom).exists():
        return custom
    return shutil.which("ffmpeg")

def save_snapshot(frame, camera_name: str) -> str:
    """
    Save JPEG snapshot to captured/alerts and return the path string.
    """
    fname = _outfile(camera_name, "jpg")
    cv2.imwrite(str(fname), frame)
    return str(fname)

def save_clip_from_stream(rtsp_url: str, duration: int = 5, camera_name: str = "cam") -> str | None:
    """
    Save a short video clip from an RTSP stream.

    Prefers FFmpeg (most reliable). If FFmpeg isn't found or fails, falls back
    to OpenCV VideoWriter. Returns the file path (string) or None on failure.
    """
    # Try FFmpeg first (MP4, H.264)
    out_mp4 = _outfile(camera_name, "mp4")
    ffmpeg = _ffmpeg_path()
    if ffmpeg:
        cmd = [
            ffmpeg,
            "-y",
            "-rtsp_transport", "tcp",
            "-i", rtsp_url,
            "-t", str(duration),
            "-an",
            "-vcodec", "libx264",
            "-preset", "ultrafast",
            "-pix_fmt", "yuv420p",
            str(out_mp4),
        ]
        try:
            subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            return str(out_mp4) if _file_ok(out_mp4) else None
        except subprocess.CalledProcessError as e:
            # If FFmpeg is present but failed (bad stream, codec, etc.), print stderr and fall back
            try:
                err = e.stderr.decode(errors="ignore")
            except Exception:
                err = "<no stderr>"
            print(f"[WARN] FFmpeg failed, falling back to OpenCV. stderr:\n{err}")
        except FileNotFoundError:
            # Rare: binary disappeared after which(); fall back
            print("[WARN] FFmpeg not found at runtime; falling back to OpenCV.")

    # OpenCV fallback (MP4 via mp4v)
    cap = cv2.VideoCapture(rtsp_url)
    if not cap.isOpened():
        print("[ERROR] OpenCV could not open RTSP stream.")
        return None

    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not fps or fps <= 1 or fps > 120:
            fps = 25.0  # safe default
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1280)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 720)

        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(out_mp4), fourcc, fps, (width, height))
        if not writer.isOpened():
            print("[ERROR] OpenCV VideoWriter could not open output file.")
            cap.release()
            return None

        end_time = time.time() + duration
        while time.time() < end_time:
            ok, frame = cap.read()
            if not ok:
                # brief wait and retry; RTSP can be jittery
                time.sleep(0.02)
                continue
            writer.write(frame)

        writer.release()
        cap.release()
        return str(out_mp4) if _file_ok(out_mp4) else None
    except Exception as e:
        print(f"[ERROR] OpenCV fallback failed: {e}")
        try:
            writer.release()
        except Exception:
            pass
        cap.release()
        return None
