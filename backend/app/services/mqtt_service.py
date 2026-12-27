"""Secure MQTT Communication Service for ProofVend 2.0 (Phase 6).

Structured MQTT Topics (configurable prefix `proofvend`):
  - proofvend/devices/{device_id}/telemetry   (device -> backend)
  - proofvend/devices/{device_id}/commands    (backend -> device)
  - proofvend/devices/{device_id}/ack         (device -> backend)
  - proofvend/devices/{device_id}/status      (device -> backend, supports LWT offline!)

Security:
  - Broker TLS + username/password configured strictly via env vars.
  - Every incoming payload MUST carry `device_key` verified with SHA-256 + hmac.compare_digest
    (except LWT offline status payloads which are restricted to marking a device OFFLINE only).
  - Never fabricates readings when MQTT is disabled or disconnected.
"""

from datetime import datetime, timezone
import json
import logging
import ssl
from typing import Any
import uuid

from ..config import get_settings
from ..database import SessionLocal
from ..models_v2 import FaultEvent, Machine, MachineCommand, V2Device
from ..security import verify_api_key
from .delivery_verification import DeliveryVerificationError, verify_and_record_telemetry

logger = logging.getLogger("proofvend.mqtt")


def topic_map(prefix: str = "proofvend") -> dict[str, str]:
    return {
        "telemetry": f"{prefix}/devices/{{device_id}}/telemetry",
        "commands": f"{prefix}/devices/{{device_id}}/commands",
        "ack": f"{prefix}/devices/{{device_id}}/ack",
        "status": f"{prefix}/devices/{{device_id}}/status",
    }


def parse_device_topic(topic: str, prefix: str | None = None) -> tuple[str, str] | None:
    pfx = prefix or get_settings().mqtt_topic_prefix
    parts = topic.strip("/").split("/")
    if len(parts) != 4 or parts[0] != pfx or parts[1] != "devices":
        return None
    device_uid, channel = parts[2], parts[3]
    if channel not in {"telemetry", "commands", "ack", "status"}:
        return None
    return device_uid, channel


def handle_incoming_mqtt_message(topic: str, raw_payload: bytes) -> dict[str, Any]:
    """Authenticate, validate, and persist an incoming MQTT message into the database."""
    parsed = parse_device_topic(topic)
    if not parsed:
        return {"ok": False, "error": "INVALID_TOPIC", "topic": topic}

    device_uid, channel = parsed
    try:
        payload = json.loads(raw_payload.decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("Payload must be a JSON object.")
    except Exception as exc:
        logger.warning("Rejected malformed MQTT JSON on %s: %s", topic, exc)
        return {"ok": False, "error": "INVALID_JSON", "detail": str(exc)}

    device_key = str(payload.get("device_key") or "").strip()

    with SessionLocal() as db:
        if channel == "telemetry":
            try:
                res = verify_and_record_telemetry(
                    db=db,
                    device_uid=device_uid,
                    api_key=device_key,
                    payload=payload,
                    transport_source="ESP32_MQTT",
                )
                # Publish fail-safe stop command if verification requested it
                if res.auto_stop_command_id:
                    mqtt_service.publish_command(
                        device_uid,
                        {
                            "command_id": res.auto_stop_command_id,
                            "command_type": "STOP_PUMP" if res.auto_stop_reason == "TARGET_VOLUME_REACHED" else "EMERGENCY_SHUTDOWN",
                            "reason": res.auto_stop_reason,
                        },
                    )
                return {
                    "ok": True,
                    "channel": "telemetry",
                    "telemetry_id": res.telemetry_id,
                    "delivered_litres": str(res.calculated_litres),
                    "faults_triggered": res.faults_triggered,
                    "auto_stop_reason": res.auto_stop_reason,
                }
            except DeliveryVerificationError as exc:
                logger.warning("MQTT telemetry rejected [%s] %s: %s", device_uid, exc.code, exc.message)
                return {"ok": False, "error": exc.code, "detail": exc.message, "status_code": exc.status_code}

        dev = db.query(V2Device).filter(V2Device.device_uid == device_uid).first()
        if not dev:
            return {"ok": False, "error": "DEVICE_NOT_FOUND"}

        if channel == "status":
            state = str(payload.get("status") or payload.get("connection_status") or "").upper()
            # LWT offline transitions are permitted to fail-safe mark a device offline without exposing control
            if state == "OFFLINE":
                dev.connection_status = "OFFLINE"
                dev.pump_status = "SAFE_SHUTDOWN" if dev.pump_status == "RUNNING" else "IDLE"
                machine = db.get(Machine, dev.machine_id)
                if machine and machine.status == "DISPENSING":
                    db.add(
                        FaultEvent(
                            machine_id=machine.id,
                            device_id=dev.id,
                            fault_code="DEVICE_DISCONNECTED",
                            severity="CRITICAL",
                            message=f"MQTT disconnect/LWT received from {device_uid} during active dispense.",
                            safe_shutdown_triggered=True,
                            is_simulated=dev.is_simulated,
                        )
                    )
                    machine.status = "FAULT_LOCKED"
                elif machine and not dev.is_simulated:
                    machine.status = "OFFLINE"
                db.commit()
                return {"ok": True, "channel": "status", "connection_status": "OFFLINE"}

            if not verify_api_key(device_key, dev.api_key_hash):
                return {"ok": False, "error": "DEVICE_UNAUTHORIZED"}

            dev.connection_status = "ONLINE"
            dev.last_heartbeat_at = datetime.now(timezone.utc)
            if payload.get("rssi_dbm") is not None:
                dev.rssi_dbm = int(payload["rssi_dbm"])
            if payload.get("firmware_version"):
                dev.firmware_version = str(payload["firmware_version"])
            if payload.get("pump_status"):
                dev.pump_status = str(payload["pump_status"]).upper()
            if payload.get("sensor_status"):
                dev.sensor_status = str(payload["sensor_status"]).upper()
            if not dev.is_simulated:
                dev.hardware_verified = True
                machine = db.get(Machine, dev.machine_id)
                if machine and machine.status == "OFFLINE":
                    machine.status = "AVAILABLE"
            db.commit()
            return {"ok": True, "channel": "status", "connection_status": "ONLINE"}

        if channel == "ack":
            if not verify_api_key(device_key, dev.api_key_hash):
                return {"ok": False, "error": "DEVICE_UNAUTHORIZED"}
            cmd_id = payload.get("command_id")
            if not cmd_id:
                return {"ok": False, "error": "MISSING_COMMAND_ID"}
            try:
                cmd = db.get(MachineCommand, uuid.UUID(str(cmd_id)))
            except ValueError:
                return {"ok": False, "error": "INVALID_COMMAND_ID"}
            if not cmd or cmd.device_id != dev.id:
                return {"ok": False, "error": "COMMAND_NOT_FOUND"}
            cmd.status = "ACKNOWLEDGED"
            cmd.ack_message = str(payload.get("ack_message") or "ACK_OK")[:240]
            cmd.acknowledged_at = datetime.now(timezone.utc)
            db.commit()
            return {"ok": True, "channel": "ack", "command_id": str(cmd.id), "status": "ACKNOWLEDGED"}

    return {"ok": False, "error": "UNHANDLED_CHANNEL"}


class MqttService:
    def __init__(self) -> None:
        self._client = None
        self.connected = False
        self.last_error: str | None = None

    def start(self) -> None:
        settings = get_settings()
        if not settings.mqtt_enabled:
            logger.info("MQTT disabled (MQTT_ENABLED=false). Running in HTTP + WebSocket mode.")
            return
        try:
            import paho.mqtt.client as mqtt

            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="proofvend-backend")
            if settings.mqtt_username:
                client.username_pw_set(settings.mqtt_username, settings.mqtt_password)
            if settings.mqtt_use_tls:
                client.tls_set(cert_reqs=ssl.CERT_REQUIRED)

            prefix = settings.mqtt_topic_prefix

            def on_connect(_c, _u, _f, rc, _props=None):
                self.connected = rc == 0
                if self.connected:
                    self.last_error = None
                    logger.info("Connected to MQTT broker %s:%s", settings.mqtt_broker_host, settings.mqtt_broker_port)
                    for suffix in ("telemetry", "ack", "status"):
                        client.subscribe(f"{prefix}/devices/+/{suffix}", qos=1)
                else:
                    self.last_error = f"Broker connection refused (rc={rc})"
                    logger.warning("MQTT connection failed: %s", self.last_error)

            def on_disconnect(_c, _u, _f, _rc, _props=None):
                self.connected = False
                logger.warning("MQTT disconnected from broker.")

            def on_message(_c, _u, msg):
                res = handle_incoming_mqtt_message(msg.topic, msg.payload)
                if not res.get("ok"):
                    logger.debug("MQTT message dropped on %s: %s", msg.topic, res)

            client.on_connect = on_connect
            client.on_disconnect = on_disconnect
            client.on_message = on_message
            client.reconnect_delay_set(min_delay=2, max_delay=30)
            client.connect_async(settings.mqtt_broker_host, settings.mqtt_broker_port, keepalive=60)
            client.loop_start()
            self._client = client
        except Exception as exc:
            self.last_error = str(exc)
            self.connected = False
            logger.warning("Could not start MQTT client: %s", exc)

    def stop(self) -> None:
        if self._client is not None:
            try:
                self._client.loop_stop()
                self._client.disconnect()
            except Exception:
                pass
            self._client = None
            self.connected = False

    def publish_command(self, device_uid: str, command_payload: dict[str, Any]) -> bool:
        settings = get_settings()
        if not self._client or not self.connected:
            logger.debug("MQTT offline; command persisted in DB for %s", device_uid)
            return False
        topic = f"{settings.mqtt_topic_prefix}/devices/{device_uid}/commands"
        info = self._client.publish(topic, json.dumps(command_payload), qos=1)
        return info.rc == 0


mqtt_service = MqttService()
