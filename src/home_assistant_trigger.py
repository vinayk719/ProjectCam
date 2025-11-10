import requests
from .settings import CONFIG

HA = CONFIG['alerts']['ha']
HEADERS = {
    "Authorization": f"Bearer {HA['token']}",
    "Content-Type": "application/json"
}

def fire_event(event_type, data):
    """
    Send a custom event to Home Assistant.

    Parameters:
        event_type (str): Name of the event (e.g., 'person_presence_started')
        data (dict): Payload to send (e.g., {'camera': 'front', 'snapshot': 'url'})

    Returns:
        status_code, response_text
    """
    url = f"{HA['base_url']}/api/events/{event_type}"
    try:
        r = requests.post(url, headers=HEADERS, json=data, timeout=5)
        print(f"✅ Home Assistant Event Sent: {event_type}, Status: {r.status_code}")
        return r.status_code, r.text
    except requests.exceptions.RequestException as e:
        print(f"❌ Error sending HA event: {e}")
        return None, str(e)

def fire_person_detected(camera_name, snapshot_url=None):
    """
    Convenience function to fire 'person_presence_started' event.
    """
    payload = {
        "camera": camera_name,
        "snapshot": snapshot_url or ""
    }
    return fire_event("person_presence_started", payload)

def fire_person_left(camera_name):
    """
    Convenience function to fire 'person_presence_ended' event.
    """
    payload = {
        "camera": camera_name
    }
    return fire_event("person_presence_ended", payload)
