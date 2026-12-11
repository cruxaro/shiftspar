import sqlite3
import sys

import paho.mqtt.client as mqtt
from pydantic import ValidationError

from .domain import DomainError, decode, fingerprint

TOPIC = "shiftspar/simulation/reading"


def subscribe(workspace, port, username=None, password=None, on_ready=None):
    if not 1024 <= port <= 65535:
        raise DomainError("choose a valid local broker port")
    client_id = "shiftspar-" + fingerprint(str(workspace.path))[:12]
    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=client_id,
        protocol=mqtt.MQTTv311,
        clean_session=False,
        manual_ack=True,
    )
    if username:
        client.username_pw_set(username, password)
    failure = []

    def connected(client, _data, _flags, code, _properties):
        if code.is_failure:
            failure.append("broker refused the connection")
            client.disconnect()
        else:
            client.subscribe(TOPIC, qos=1)

    def subscribed(_client, _data, _mid, codes, _properties):
        if any(code.is_failure for code in codes):
            failure.append("broker refused the telemetry subscription")
            _client.disconnect()
        elif on_ready:
            on_ready()

    def received(client, _data, message):
        if message.topic != TOPIC:
            return
        try:
            data = decode(message.payload, limit=8192)
            if not isinstance(data, dict) or message.retain:
                raise DomainError("invalid or retained telemetry payload")
            workspace.ingest([data])
        except (ValidationError, DomainError):
            print("rejected invalid simulation telemetry", file=sys.stderr)
        except sqlite3.Error:
            failure.append("storage unavailable, telemetry was not acknowledged")
            client.disconnect()
            return
        if message.qos:
            client.ack(message.mid, message.qos)

    client.on_connect = connected
    client.on_subscribe = subscribed
    client.on_message = received
    client.connect("127.0.0.1", port, keepalive=20)
    try:
        client.loop_forever()
    finally:
        client.disconnect()
    if failure:
        raise DomainError(failure[0])
