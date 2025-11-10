# import os
# import time
# import threading
# import asyncio
# from pathlib import Path
# from contextlib import asynccontextmanager

# import cv2
# from fastapi import FastAPI, WebSocket, WebSocketDisconnect
# from fastapi.responses import StreamingResponse
# from fastapi.middleware.cors import CORSMiddleware
# from fastapi.staticfiles import StaticFiles

# from .settings import CONFIG, CAMERAS, CONF, STORAGE
# # from .home_assistant_trigger import fire_event, fire_person_detected, fire_person_left  # ⛔ Disabled for now
# from .alert_system import alert_all
# from .detection_model import TFDetector
# from .recorder import save_snapshot, save_clip_from_stream
# from .utils import log_detection

# # Optional MQTT listener toggle (kept off for testing)
# ENABLE_MQTT = os.getenv("ENABLE_MQTT", "0") in ("1", "true", "yes", "True")
# if ENABLE_MQTT:
#     from .frigate_listener import run_mqtt_listener  # optional import

# # ──────────────────────────────
# # Media paths
# # ──────────────────────────────
# MEDIA_ROOT = Path(STORAGE["captures_dir"]).resolve()
# SNAP_DIR = MEDIA_ROOT / "snapshots"
# CLIP_DIR = MEDIA_ROOT / "clips"
# SNAP_DIR.mkdir(parents=True, exist_ok=True)
# CLIP_DIR.mkdir(parents=True, exist_ok=True)

# # ──────────────────────────────
# # Init model + per-camera state
# # ──────────────────────────────
# detector = TFDetector()

# state = {
#     cam["name"]: {
#         "present": False,
#         "present_start": None,
#         "last_seen": 0,
#         "light_on": False,
#         "last_alert_time": 0,
#         "last_snapshot": None,
#         "last_clip": None,
#     }
#     for cam in CAMERAS
# }

# _LOOP: asyncio.AbstractEventLoop | None = None
# active_clients: list[WebSocket] = []

# # ──────────────────────────────
# # Helper: file→URL under /media
# # ──────────────────────────────
# def to_media_url(path_str: str | None) -> str | None:
#     if not path_str:
#         return None
#     p = Path(path_str).resolve()
#     try:
#         rel = p.relative_to(MEDIA_ROOT)
#     except ValueError:
#         # file not under MEDIA_ROOT; serve raw name
#         rel = p.name
#         return f"/media/{rel}"
#     return f"/media/{rel.as_posix()}"

# # ──────────────────────────────
# # WebSocket broadcast (thread-safe)
# # ──────────────────────────────
# async def _broadcast_now(data: dict):
#     to_remove = []
#     tasks = []
#     for ws in active_clients:
#         tasks.append(_safe_send(ws, data, to_remove))
#     if tasks:
#         await asyncio.gather(*tasks, return_exceptions=True)
#     for ws in to_remove:
#         if ws in active_clients:
#             active_clients.remove(ws)

# async def _safe_send(ws: WebSocket, data: dict, to_remove: list):
#     try:
#         await ws.send_json(data)
#     except Exception:
#         to_remove.append(ws)

# def broadcast_ws(data: dict):
#     global _LOOP
#     if _LOOP and _LOOP.is_running():
#         _LOOP.call_soon_threadsafe(asyncio.create_task, _broadcast_now(data))

# # ──────────────────────────────
# # Presence handlers (HA disabled)
# # ──────────────────────────────
# def handle_presence_start(cam_name, frame, rtsp):
#     # Save snapshot
#     snap_path = save_snapshot(frame, cam_name)
#     state[cam_name]["last_snapshot"] = snap_path
#     snap_url = to_media_url(snap_path)

#     # Kick off clip recording (5s) in the background
#     def make_clip():
#         try:
#             clip_path = save_clip_from_stream(rtsp, duration=5, camera_name=cam_name)
#             state[cam_name]["last_clip"] = clip_path
#             clip_url = to_media_url(clip_path)
#             # Notify UI when clip is ready
#             broadcast_ws({
#                 "event": "clip_ready",
#                 "camera": cam_name,
#                 "clip": clip_url
#             })
#             print(f"[DEBUG] 🎞️ Clip saved for {cam_name}: {clip_path}")
#         except Exception as e:
#             print(f"[DEBUG] Clip error for {cam_name}: {e}")

#     threading.Thread(target=make_clip, daemon=True).start()

#     # fire_person_detected(cam_name, snap_path)  # Disabled
#     print(f"[DEBUG] 🚶 Person detected on {cam_name}, snapshot: {snap_path}")

#     log_detection(f"Presence started on {cam_name}. Snapshot: {snap_path}")
#     broadcast_ws({"event": "person_started", "camera": cam_name, "snapshot": snap_url})
#     return snap_path

# def handle_alert(cam_name, snap_path):
#     msg = f"🚨 Alert: Person detected by {cam_name} at {time.ctime()}."
#     alert_all(msg, snapshot_url=to_media_url(snap_path))
#     log_detection(f"Alerts sent for {cam_name}")
#     broadcast_ws({
#         "event": "alert",
#         "camera": cam_name,
#         "snapshot": to_media_url(snap_path),
#         "clip": to_media_url(state[cam_name].get("last_clip"))
#     })
#     print(f"[DEBUG] Alert triggered for {cam_name}")

# def handle_presence_end(cam_name):
#     # fire_person_left(cam_name)  # Disabled
#     print(f"[DEBUG] 👋 Person left camera {cam_name}")
#     log_detection(f"Presence ended on {cam_name}")
#     broadcast_ws({"event": "person_ended", "camera": cam_name})

# # ──────────────────────────────
# # Core detection loop
# # ──────────────────────────────
# def process_frame(cam):
#     name, rtsp = cam["name"], cam["rtsp"]
#     cap = cv2.VideoCapture(rtsp)
#     s = state[name]

#     try:
#         while True:
#             ret, frame = cap.read()
#             if not ret:
#                 time.sleep(1)
#                 continue

#             detections = detector.detect(frame)
#             persons = [
#                 d for d in detections
#                 if d.get("class") == 1 and d.get("score", 0) >= CONF["confidence_threshold"]
#             ]
#             now = time.time()

#             if persons:
#                 if not s["present"]:
#                     s["present"], s["present_start"], s["last_seen"] = True, now, now
#                     snap = handle_presence_start(name, frame, rtsp)
#                     s["last_snapshot"] = snap
#                 else:
#                     s["last_seen"] = now

#                 if (
#                     (now - s["present_start"]) >= CONF["consecutive_seconds_for_presence"]
#                     and (now - s["last_alert_time"]) >= CONF["cooldown_seconds_after_alert"]
#                 ):
#                     # fire_event("turn_on_light", {"camera": name})  # Disabled
#                     s["light_on"] = True
#                     handle_alert(name, s.get("last_snapshot"))
#                     s["last_alert_time"] = now
#             else:
#                 if s["present"] and (now - s["last_seen"]) >= CONF["absent_seconds_to_clear"]:
#                     handle_presence_end(name)
#                     if s["light_on"]:
#                         # fire_event("turn_off_light", {"camera": name})  # Disabled
#                         s["light_on"] = False
#                     s.update({"present": False, "present_start": None})
#     finally:
#         cap.release()

# # ──────────────────────────────
# # FastAPI app + routes
# # ──────────────────────────────
# app = FastAPI(title="AI Security API (Video+Image)", version="1.1")

# app.add_middleware(
#     CORSMiddleware,
#     allow_origins=["*"],
#     allow_methods=["*"],
#     allow_headers=["*"],
# )

# # Serve saved media (snapshots & clips)
# app.mount("/media", StaticFiles(directory=str(MEDIA_ROOT)), name="media")

# @app.websocket("/api/ws")
# async def ws_endpoint(ws: WebSocket):
#     await ws.accept()
#     active_clients.append(ws)
#     try:
#         while True:
#             await ws.receive_text()  # keepalive
#     except WebSocketDisconnect:
#         pass
#     finally:
#         if ws in active_clients:
#             active_clients.remove(ws)

# @app.get("/")
# def root():
#     return {"status": "ok", "message": "AI Security API active (HA disabled; MQTT optional)"}

# @app.get("/api/stream/{cam_name}")
# def stream_camera(cam_name: str):
#     cam = next((c for c in CAMERAS if c["name"] == cam_name), None)
#     if not cam:
#         return {"error": "camera not found"}

#     cap = cv2.VideoCapture(cam["rtsp"])
#     def gen():
#         try:
#             while True:
#                 ret, frame = cap.read()
#                 if not ret:
#                     time.sleep(0.2)
#                     continue
#                 ok, buf = cv2.imencode(".jpg", frame)
#                 if not ok:
#                     continue
#                 yield (
#                     b"--frame\r\n"
#                     b"Content-Type: image/jpeg\r\n\r\n" + buf.tobytes() + b"\r\n"
#                 )
#         finally:
#             cap.release()
#     return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame")

# @app.get("/api/alerts")
# def alerts():
#     log_path = Path("captured/logs/detections.log")
#     if not log_path.exists():
#         return {"alerts": []}
#     lines = log_path.read_text().splitlines()[-50:]
#     return {"alerts": lines}

# @app.get("/api/latest/{cam_name}")
# def latest_media(cam_name: str):
#     """Return latest snapshot + clip URLs for this camera."""
#     s = state.get(cam_name)
#     if not s:
#         return {"error": "camera not found"}
#     return {
#         "camera": cam_name,
#         "snapshot": to_media_url(s.get("last_snapshot")),
#         "clip": to_media_url(s.get("last_clip")),
#     }

# # ──────────────────────────────
# # Startup / Shutdown
# # ──────────────────────────────
# def start_detectors():
#     for cam in CAMERAS:
#         threading.Thread(target=process_frame, args=(cam,), daemon=True).start()

# def start_mqtt_listener():
#     t = threading.Thread(target=run_mqtt_listener, daemon=True)
#     t.start()
#     return t

# @asynccontextmanager
# async def lifespan(app: FastAPI):
#     global _LOOP
#     _LOOP = asyncio.get_running_loop()

#     start_detectors()
#     if ENABLE_MQTT:
#         start_mqtt_listener()
#         print("[INFO] MQTT listener started.")
#     else:
#         print("[INFO] MQTT listener disabled (ENABLE_MQTT=0).")

#     print("[INFO] Detection threads started.")
#     try:
#         yield
#     finally:
#         print("Shutting down...")

# app.router.lifespan_context = lifespan

# # ──────────────────────────────
# # CLI entrypoint (optional)
# # ──────────────────────────────
# def main():
#     start_detectors()
#     if ENABLE_MQTT:
#         start_mqtt_listener()
#     print("Detection threads running. Use `uvicorn src.main:app` to start API.")
#     try:
#         while True:
#             time.sleep(1)
#     except KeyboardInterrupt:
#         print("Stopping...")

# if __name__ == "__main__":
#     main()

# src/main.py
import os
import time
import threading
import asyncio
from pathlib import Path
from contextlib import asynccontextmanager

import cv2
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .settings import CONFIG, CAMERAS, CONF, STORAGE
# from .home_assistant_trigger import fire_event, fire_person_detected, fire_person_left  # ⛔ Disabled for now
from .alert_system import alert_all
from .detection_model import TFDetector
from .recorder import save_snapshot, save_clip_from_stream
from .utils import log_detection

# Optional MQTT listener toggle (kept off for testing)
ENABLE_MQTT = os.getenv("ENABLE_MQTT", "0") in ("1", "true", "yes", "True")
if ENABLE_MQTT:
    from .frigate_listener import run_mqtt_listener  # optional import

# ──────────────────────────────
# Tunables (can be overridden via env)
# ──────────────────────────────
DEBUG_DET_INTERVAL = float(os.getenv("DET_DEBUG_SECS", "5.0"))  # periodic detection sample logs
DET_THRESHOLD = float(os.getenv("DET_THRESHOLD", "0.30"))       # lower for testing
PRESENT_SECS   = float(os.getenv("PRESENT_SECS", "1.0"))        # quicker presence trigger for testing

# NEW: time-budgeted detection + resize
DETECT_EVERY_MS = int(os.getenv("DETECT_EVERY_MS", "250"))      # run detection ~4 fps
INFER_WIDTH     = int(os.getenv("INFER_WIDTH", "640"))          # 320 for max speed

# ──────────────────────────────
# Media paths
# ──────────────────────────────
MEDIA_ROOT = Path(STORAGE["captures_dir"]).resolve()
SNAP_DIR = MEDIA_ROOT / "snapshots"   # not strictly required if your save_snapshot writes elsewhere
CLIP_DIR = MEDIA_ROOT / "clips"
SNAP_DIR.mkdir(parents=True, exist_ok=True)
CLIP_DIR.mkdir(parents=True, exist_ok=True)

# ──────────────────────────────
# Init model + per-camera state
# ──────────────────────────────
detector = TFDetector()

state = {
    cam["name"]: {
        "present": False,
        "present_start": None,
        "last_seen": 0,
        "light_on": False,
        "last_alert_time": 0,
        "last_snapshot": None,
        "last_clip": None,
    }
    for cam in CAMERAS
}

_LOOP: asyncio.AbstractEventLoop | None = None
active_clients: list[WebSocket] = []

# ──────────────────────────────
# Helpers
# ──────────────────────────────
def to_media_url(path_str: str | None) -> str | None:
    """Map a saved file path under MEDIA_ROOT to a /media URL."""
    if not path_str:
        return None
    p = Path(path_str).resolve()
    try:
        rel = p.relative_to(MEDIA_ROOT)
        return f"/media/{rel.as_posix()}"
    except ValueError:
        # Not under MEDIA_ROOT; still try to serve by filename (best-effort)
        return f"/media/{p.name}"

def is_person(det: dict) -> bool:
    """
    Accept multiple detector output shapes:
      - {'class': 1, 'score': ...}          # COCO index (often 1 for person)
      - {'label': 'person', 'score': ...}
      - {'class_name': 'person', ...}
    Heuristic: if class is 0 or 1 and no label is provided, treat as person.
    """
    c = det.get("class")
    lbl = (det.get("label") or det.get("class_name") or "").lower()
    if isinstance(c, (int, float)):
        if int(c) in (0, 1) and not lbl:
            return True
    if lbl:
        return lbl == "person"
    return False

def conf(det: dict) -> float:
    v = det.get("score") or det.get("confidence") or det.get("prob") or 0.0
    try:
        return float(v)
    except Exception:
        return 0.0

def _resize_for_infer(frame, target_w):
    """Resize keeping aspect ratio for faster inference."""
    h, w = frame.shape[:2]
    if w == target_w:
        return frame
    scale = target_w / float(w)
    new_size = (target_w, max(1, int(h * scale)))
    return cv2.resize(frame, new_size, interpolation=cv2.INTER_AREA)

# ──────────────────────────────
# WebSocket broadcast (thread-safe)
# ──────────────────────────────
async def _broadcast_now(data: dict):
    to_remove = []
    tasks = []
    for ws in active_clients:
        tasks.append(_safe_send(ws, data, to_remove))
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)
    for ws in to_remove:
        if ws in active_clients:
            active_clients.remove(ws)

async def _safe_send(ws: WebSocket, data: dict, to_remove: list):
    try:
        await ws.send_json(data)
    except Exception:
        to_remove.append(ws)

def broadcast_ws(data: dict):
    """Thread-safe enqueue of a WS broadcast on the FastAPI loop."""
    global _LOOP
    if _LOOP and _LOOP.is_running():
        _LOOP.call_soon_threadsafe(asyncio.create_task, _broadcast_now(data))

# ──────────────────────────────
# Presence handlers (HA disabled)
# ──────────────────────────────
def handle_presence_start(cam_name, frame, rtsp):
    # Save snapshot
    snap_path = save_snapshot(frame, cam_name)
    state[cam_name]["last_snapshot"] = snap_path
    snap_url = to_media_url(snap_path)

    # Kick off clip recording (5s) in the background
    def make_clip():
        try:
            clip_path = save_clip_from_stream(rtsp, duration=5, camera_name=cam_name)
            state[cam_name]["last_clip"] = clip_path
            if clip_path:
                clip_url = to_media_url(clip_path)
                broadcast_ws({"event": "clip_ready", "camera": cam_name, "clip": clip_url})
                print(f"[DEBUG] 🎞️ Clip saved for {cam_name}: {clip_path}")
            else:
                print(f"[DEBUG] Clip not saved for {cam_name} (see recorder logs).")
        except Exception as e:
            print(f"[DEBUG] Clip error for {cam_name}: {e}")

    threading.Thread(target=make_clip, daemon=True).start()

    # HA disabled:
    # fire_person_detected(cam_name, snap_path)
    print(f"[DEBUG] 🚶 Person detected on {cam_name}, snapshot: {snap_path}")

    log_detection(f"Presence started on {cam_name}. Snapshot: {snap_path}")
    broadcast_ws({"event": "person_started", "camera": cam_name, "snapshot": snap_url})
    return snap_path

def handle_alert(cam_name, snap_path):
    msg = f"🚨 Alert: Person detected by {cam_name} at {time.ctime()}."
    alert_all(msg, snapshot_url=to_media_url(snap_path))
    log_detection(f"Alerts sent for {cam_name}")
    broadcast_ws({
        "event": "alert",
        "camera": cam_name,
        "snapshot": to_media_url(snap_path),
        "clip": to_media_url(state[cam_name].get("last_clip")) if state[cam_name].get("last_clip") else None
    })
    print(f"[DEBUG] Alert triggered for {cam_name}")

def handle_presence_end(cam_name):
    # fire_person_left(cam_name)  # Disabled
    print(f"[DEBUG] 👋 Person left camera {cam_name}")
    log_detection(f"Presence ended on {cam_name}")
    broadcast_ws({"event": "person_ended", "camera": cam_name})

# ──────────────────────────────
# Core detection loop (FAST + low latency)
# ──────────────────────────────
def process_frame(cam):
    name, rtsp = cam["name"], cam["rtsp"]
    s = state[name]

    # Latest-frame grabber thread to avoid buffering/lag
    latest_lock = threading.Lock()
    latest_frame = {"frame": None, "ok": False}

    def open_cap():
        cap = cv2.VideoCapture(rtsp)
        # Try to shrink internal buffer (some backends ignore this, but it helps when supported)
        try:
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass
        if not cap.isOpened():
            print(f"[WARN] Camera '{name}' failed to open RTSP. Retrying in 2s...")
        return cap

    stop_flag = {"stop": False}

    def grabber():
        cap = open_cap()
        while not stop_flag["stop"]:
            if not cap or not cap.isOpened():
                time.sleep(1)
                cap = open_cap()
                continue
            ok, frame = cap.read()
            if not ok or frame is None:
                print(f"[WARN] Camera '{name}' read failed (grabber). Reopening...")
                try:
                    cap.release()
                except Exception:
                    pass
                time.sleep(0.5)
                cap = open_cap()
                continue

            # Keep only the newest frame
            with latest_lock:
                latest_frame["frame"] = frame
                latest_frame["ok"] = True
        try:
            cap.release()
        except Exception:
            pass

    gthread = threading.Thread(target=grabber, daemon=True)
    gthread.start()

    last_det_ts = 0.0
    last_debug = 0.0

    try:
        while True:
            # Run detection at most every DETECT_EVERY_MS
            now = time.time()
            if (now - last_det_ts) * 1000.0 < DETECT_EVERY_MS:
                time.sleep(0.005)
                continue

            # Pull the latest frame
            with latest_lock:
                ok = latest_frame["ok"]
                frame = latest_frame["frame"]

            if not ok or frame is None:
                # No frame yet
                time.sleep(0.02)
                continue

            # Resize for faster inference
            infer_frame = _resize_for_infer(frame, INFER_WIDTH)

            # Detect
            detections = detector.detect(infer_frame) or []
            last_det_ts = now

            # Periodic debug
            if now - last_debug >= DEBUG_DET_INTERVAL:
                sample = detections[:2]
                print(f"[DBG] {name}: got {len(detections)} detections (thr={DET_THRESHOLD}). "
                      f"Sample: {repr(sample)}")
                last_debug = now

            persons = [d for d in detections if is_person(d) and conf(d) >= DET_THRESHOLD]

            if persons:
                if not s["present"]:
                    s["present"], s["present_start"], s["last_seen"] = True, now, now
                    # Save full-res snapshot for quality
                    snap = handle_presence_start(name, frame, rtsp)
                    s["last_snapshot"] = snap
                else:
                    s["last_seen"] = now

                if (
                    (now - (s["present_start"] or now)) >= PRESENT_SECS
                    and (now - s["last_alert_time"]) >= CONF["cooldown_seconds_after_alert"]
                ):
                    s["light_on"] = True
                    handle_alert(name, s.get("last_snapshot"))
                    s["last_alert_time"] = now
            else:
                if s["present"] and (now - s["last_seen"]) >= CONF["absent_seconds_to_clear"]:
                    handle_presence_end(name)
                    if s["light_on"]:
                        s["light_on"] = False
                    s.update({"present": False, "present_start": None})
    finally:
        stop_flag["stop"] = True

# ──────────────────────────────
# FastAPI app + routes
# ──────────────────────────────
app = FastAPI(title="AI Security API (Video+Image)", version="1.1")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve saved media (snapshots & clips)
app.mount("/media", StaticFiles(directory=str(MEDIA_ROOT)), name="media")

@app.websocket("/api/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    active_clients.append(ws)
    try:
        while True:
            await ws.receive_text()  # keepalive
    except WebSocketDisconnect:
        pass
    finally:
        if ws in active_clients:
            active_clients.remove(ws)

@app.get("/")
def root():
    return {"status": "ok", "message": "AI Security API active (HA disabled; MQTT optional)"}

@app.get("/api/stream/{cam_name}")
def stream_camera(cam_name: str):
    cam = next((c for c in CAMERAS if c["name"] == cam_name), None)
    if not cam:
        return {"error": "camera not found"}

    cap = cv2.VideoCapture(cam["rtsp"])

    def gen():
        try:
            while True:
                ret, frame = cap.read()
                if not ret:
                    time.sleep(0.2)
                    continue
                ok, buf = cv2.imencode(".jpg", frame)
                if not ok:
                    continue
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n\r\n" + buf.tobytes() + b"\r\n"
                )
        finally:
            cap.release()

    return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame")

@app.get("/api/alerts")
def alerts():
    log_path = Path("captured/logs/detections.log")
    if not log_path.exists():
        return {"alerts": []}
    lines = log_path.read_text().splitlines()[-50:]
    return {"alerts": lines}

@app.get("/api/latest/{cam_name}")
def latest_media(cam_name: str):
    """Return latest snapshot + clip URLs for this camera."""
    s = state.get(cam_name)
    if not s:
        return {"error": "camera not found"}
    return {
        "camera": cam_name,
        "snapshot": to_media_url(s.get("last_snapshot")),
        "clip": to_media_url(s.get("last_clip")),
    }

# ──────────────────────────────
# Startup / Shutdown
# ──────────────────────────────
def start_detectors():
    for cam in CAMERAS:
        threading.Thread(target=process_frame, args=(cam,), daemon=True).start()

def start_mqtt_listener():
    t = threading.Thread(target=run_mqtt_listener, daemon=True)
    t.start()
    return t

@asynccontextmanager
async def lifespan(app: FastAPI):
    global _LOOP
    _LOOP = asyncio.get_running_loop()

    start_detectors()
    if ENABLE_MQTT:
        start_mqtt_listener()
        print("[INFO] MQTT listener started.")
    else:
        print("[INFO] MQTT listener disabled (ENABLE_MQTT=0).")

    print("[INFO] Detection threads started.")
    try:
        yield
    finally:
        print("Shutting down...")

app.router.lifespan_context = lifespan

# ──────────────────────────────
# CLI entrypoint (optional)
# ──────────────────────────────
def main():
    start_detectors()
    if ENABLE_MQTT:
        start_mqtt_listener()
    print("Detection threads running. Use `uvicorn src.main:app` to start API.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("Stopping...")

if __name__ == "__main__":
    main()

