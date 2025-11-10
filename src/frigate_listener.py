# frigate_listener.py
import json
import paho.mqtt.client as mqtt
from .settings import CONFIG
from .home_assistant_trigger import fire_event
from .alert_system import alert_all
from .detection_model import TFDetector
from .recorder import save_snapshot, save_clip_from_stream
from .utils import log_detection


FRIGATE_IP = "192.168.1.50"  # Replace with your Frigate server IP
FRIGATE_PORT = 1883
TOPIC = "frigate/events"

def on_message(client, userdata, msg):
    try:
        event = json.loads(msg.payload)
        print("Received Frigate event:", event)

        # Only handle person detections
        if event.get("type") == "person":
            camera = event.get("camera", "unknown")
            snapshot_url = event.get("snapshot", None)  # if Frigate provides snapshot URL
            
            # Fire Home Assistant event
            fire_event("person_presence_started", {"camera": camera, "snapshot": snapshot_url})
            
            # Send alerts
            msg_text = f"Person detected by {camera} at {event.get('time', '')}"
            alert_all(msg_text, snapshot_url=snapshot_url)
    except Exception as e:
        print("Error handling Frigate event:", e)

def run_mqtt_listener():
    client = mqtt.Client()
    client.connect(FRIGATE_IP, FRIGATE_PORT, 60)
    client.subscribe(TOPIC)
    client.on_message = on_message
    client.loop_forever()

if __name__ == "__main__":
    run_mqtt_listener()
