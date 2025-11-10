# import yaml, os
# from pathlib import Path

# ROOT = Path(__file__).resolve().parents[1]
# CFG_PATH = ROOT / "config.yaml"

# def load_config():
#     with open(CFG_PATH, "r") as f:
#         cfg = yaml.safe_load(f)
#         # allow env overrice for HA Token etc
#     ha_token = os.environ.get("HA_TOKEN")
#     if ha_token:
#         cfg['alerts']['ha']['token'] = ha_token
#     return cfg

# CONFIG = load_config()

import yaml, os
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]  # project root
CFG_PATH = ROOT / "config/config.yaml"

def load_config():
    with open(CFG_PATH, "r") as f:
        cfg = yaml.safe_load(f)
    # allow environment override for HA token
    ha_token = os.environ.get("HA_TOKEN")
    if ha_token:
        cfg['alerts']['ha']['token'] = ha_token
    return cfg

CONFIG = load_config()

# Optional: directly expose common shortcuts
CAMERAS = CONFIG['cameras']
CONF = CONFIG['detection']
STORAGE = CONFIG['storage']
ALERTS = CONFIG['alerts']

