import os, time
from pathlib import Path
LOG = Path("captured/logs/detections.log")
LOG.parent.mkdir(parents=True, exist_ok=True)

def log_detection(msg):
    with open(LOG, "a") as f:
        f.write(f"{time.ctime()} - {msg}\n")
    print(msg)
