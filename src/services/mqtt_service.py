import asyncio
import json
import logging
import threading
from typing import Callable, Coroutine, Any

import paho.mqtt.client as mqtt

from src.config.settings import settings

logger = logging.getLogger(__name__)


class MQTTService:
    """
    MQTT Subscriber chạy trong thread riêng (paho-mqtt), không chặn asyncio event loop.

    Luồng dữ liệu:
        Raspberry Pi  -->  MQTT Broker (Mosquitto)
            topic: raspberry/{device_id}/sensors
            payload: {"temperature": 30.5, "humidity": 65.2, "pressure": 1013}
        -->  _on_message callback (MQTT thread)
        -->  asyncio.run_coroutine_threadsafe (bridge sang async)
        -->  handle_mqtt_data() trong FastAPI lifespan
        -->  InfluxDB write + WebSocket broadcast
    """

    def __init__(self):
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self._data_callback: Callable[[dict], Coroutine[Any, Any, None]] | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._connected = False

    def set_data_callback(self, callback: Callable[[dict], Coroutine[Any, Any, None]]):
        """Đăng ký async callback xử lý dữ liệu nhận được."""
        self._data_callback = callback

    def set_event_loop(self, loop: asyncio.AbstractEventLoop):
        """Lưu event loop của asyncio để bridge từ paho thread."""
        self._loop = loop

    # -------- paho callbacks --------

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code == 0:
            self._connected = True
            logger.info("MQTT connected, subscribing to '%s'", settings.mqtt_topic)
            client.subscribe(settings.mqtt_topic, qos=1)
        else:
            logger.error("MQTT connection refused, reason_code=%s", reason_code)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties):
        self._connected = False
        logger.warning("MQTT disconnected (reason=%s), will auto-reconnect.", reason_code)

    def _on_message(self, client, userdata, msg: mqtt.MQTTMessage):
        """
        Được gọi trong paho thread khi nhận message.
        Parse JSON, thêm device_id từ topic, rồi schedule coroutine sang asyncio thread.
        """
        try:
            # topic format: raspberry/{device_id}/sensors
            parts = msg.topic.split("/")
            device_id = parts[1] if len(parts) >= 3 else "unknown"

            payload = json.loads(msg.payload.decode("utf-8"))
            payload["device_id"] = device_id
            payload["source"] = "mqtt"

            logger.info("MQTT recv [%s]: %s", device_id, payload)

            # Bridge sang asyncio event loop
            if self._data_callback and self._loop and self._loop.is_running():
                asyncio.run_coroutine_threadsafe(
                    self._data_callback(payload), self._loop
                )
        except json.JSONDecodeError as exc:
            logger.error("MQTT invalid JSON from %s: %s", msg.topic, exc)
        except Exception as exc:
            logger.error("MQTT message handling error: %s", exc)

    # -------- public methods --------

    def connect(self):
        """Kết nối MQTT broker và chạy loop trong daemon thread."""
        try:
            self.client.on_connect = self._on_connect
            self.client.on_disconnect = self._on_disconnect
            self.client.on_message = self._on_message

            if settings.mqtt_username:
                self.client.username_pw_set(
                    settings.mqtt_username, settings.mqtt_password
                )

            self.client.connect(settings.mqtt_host, settings.mqtt_port, keepalive=60)

            # Chạy loop trong daemon thread - không block asyncio
            thread = threading.Thread(
                target=self.client.loop_forever,
                name="mqtt-loop",
                daemon=True,
            )
            thread.start()
            logger.info(
                "MQTT service started on %s:%s",
                settings.mqtt_host,
                settings.mqtt_port,
            )
        except Exception as exc:
            logger.error("MQTT connect FAILED: %s", exc)
            logger.warning("Server starts without MQTT. Check broker and .env settings.")

    def publish(self, topic: str, payload: dict, qos: int = 1):
        """
        Gửi lệnh điều khiển xuống thiết bị.
        Ví dụ: publish("raspberry/wemos_01/control", {"action": "turn_on", "payload": {"led": 1}})
        """
        try:
            self.client.publish(topic, json.dumps(payload), qos=qos)
            logger.info("MQTT publish -> [%s]: %s", topic, payload)
        except Exception as exc:
            logger.error("MQTT publish error: %s", exc)

    def disconnect(self):
        """Ngắt kết nối khi shutdown server."""
        try:
            self.client.disconnect()
            logger.info("MQTT disconnected.")
        except Exception:
            pass

    @property
    def is_connected(self) -> bool:
        return self._connected


# Singleton dùng chung toàn app
mqtt_service = MQTTService()
