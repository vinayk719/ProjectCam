import os, time
from twilio.rest import Client
from .settings import CONFIG
import requests

TW = CONFIG['alerts']['twilio']
client = Client(TW['account_sid'], TW['auth_token'])
FROM = TW['from_number']
WHATSAPP_FROM = "whatsapp:" + TW.get('whatsapp_number', FROM)

def send_sms(to, body):
    return client.messages.create(body=body, from_=FROM, to=to)

def send_whatsapp(to, body, media_url=None):
    to_ = "whatsapp:" + to
    kwargs = {"body": body, "from_": WHATSAPP_FROM, "to": to_}
    if media_url:
        kwargs["media_url"] = [media_url]
    return client.messages.create(**kwargs)

def make_call(to, text):
    twiml = f'<Response><Say voice="alice">{text}</Say></Response>'
    return client.calls.create(twiml=twiml, to=to, from_=FROM)

def alert_all(message, snapshot_url=None, clip_url=None):
    results = []
    for number in TW['trusted_numbers']:
        try:
            sms = send_sms(number, message + (f" Clip:{clip_url}" if clip_url else ""))
            results.append(("sms", number, sms.sid))
        except Exception as e:
            results.append(("sms_error", number, str(e)))
        try:
            wa = send_whatsapp(number, message, media_url=snapshot_url or clip_url)
            results.append(("whatsapp", number, wa.sid))
        except Exception as e:
            results.append(("whatsapp_error", number, str(e)))
        # call is optional (comment out if undesired)
        try:
            call = make_call(number, message)
            results.append(("call", number, call.sid))
        except Exception as e:
            results.append(("call_error", number, str(e)))
    return results
