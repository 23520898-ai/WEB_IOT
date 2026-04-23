#!/usr/bin/env python3
"""
raspberry_pi_mqtt.py
Code mẫu chạy trên Raspberry Pi để đọc cảm biến và gửi qua MQTT.

Luồng dữ liệu:
    Raspberry Pi (cảm biến DHT22 / BMP280)
        --> paho-mqtt publish
        --> MQTT Broker (Mosquitto, port 1883)
        --> FastAPI MQTT Subscriber (_on_message)
        --> InfluxDB write + WebSocket broadcast
        --> Dashboard cập nhật realtime

Cài đặt trên Raspberry Pi:
    pip install paho-mqtt RPi.GPIO adafruit-circuitpython-dht
    sudo apt-get install libgpiod2

Cấu hình:
    Thay MQTT_BROKER, DEVICE_ID, DHT_PIN bên dưới.
"""

import json
import time
import logging
import random  # Dùng để demo nếu không có cảm biến thật

import paho.mqtt.client as mqtt

# ── Logging ───────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("raspi-mqtt")

# ── Config ────────────────────────────────────────────────────
MQTT_BROKER   = "192.168.1.100"   # IP máy chạy Mosquitto broker
MQTT_PORT     = 1883
MQTT_USERNAME = ""                # Để trống nếu không dùng auth
MQTT_PASSWORD = ""
DEVICE_ID     = "raspi_01"
TOPIC_PUBLISH = f"raspberry/{DEVICE_ID}/sensors"
TOPIC_CONTROL = f"raspberry/{DEVICE_ID}/control"
SEND_INTERVAL = 5  # giây

# ── Cảm biến (DHT22) ──────────────────────────────────────────
USE_REAL_SENSOR = False  # Đặt True nếu có cảm biến DHT22 thật
DHT_PIN         = 4      # GPIO BCM pin (GPIO4 = board pin 7)

if USE_REAL_SENSOR:
    import board
    import adafruit_dht
    dht_device = adafruit_dht.DHT22(board.D4, use_pulseio=False)


def read_sensor() -> dict:
    """
    Đọc dữ liệu từ cảm biến DHT22.
    Nếu USE_REAL_SENSOR=False, trả về dữ liệu giả để test.
    """
    if USE_REAL_SENSOR:
        try:
            temp = dht_device.temperature
            hum  = dht_device.humidity
            return {"temperature": round(temp, 2), "humidity": round(hum, 2)}
        except RuntimeError as e:
            logger.warning("DHT read error (sẽ thử lại): %s", e)
            return {}
    else:
        # Demo: sinh số ngẫu nhiên có biến thiên nhẹ
        temp = round(25.0 + random.uniform(-3, 5), 2)
        hum  = round(60.0 + random.uniform(-10, 15), 2)
        return {"temperature": temp, "humidity": hum}


# ── MQTT Callbacks ────────────────────────────────────────────
def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code == 0:
        logger.info("MQTT connected to broker %s:%d", MQTT_BROKER, MQTT_PORT)
        # Subscribe topic điều khiển
        client.subscribe(TOPIC_CONTROL, qos=1)
        logger.info("Subscribed to: %s", TOPIC_CONTROL)
    else:
        logger.error("MQTT connection failed: reason_code=%s", reason_code)


def on_message(client, userdata, msg: mqtt.MQTTMessage):
    """Nhận lệnh từ server (FastAPI POST /api/control/{device_id})."""
    try:
        payload = json.loads(msg.payload.decode())
        action  = payload.get("action", "")
        data    = payload.get("payload", {})
        logger.info("Nhận lệnh [%s]: action='%s' data=%s", msg.topic, action, data)

        # TODO: Xử lý lệnh thực tế với GPIO
        # Ví dụ:
        # if action == "turn_on" and data.get("device") == "led":
        #     GPIO.output(LED_PIN, GPIO.HIGH)
        # elif action == "turn_off":
        #     GPIO.output(LED_PIN, GPIO.LOW)

    except Exception as e:
        logger.error("Error handling control message: %s", e)


def on_disconnect(client, userdata, flags, reason_code, properties):
    logger.warning("MQTT disconnected (code=%s), paho sẽ tự reconnect.", reason_code)


# ── Main ──────────────────────────────────────────────────────
def main():
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.on_connect    = on_connect
    client.on_message    = on_message
    client.on_disconnect = on_disconnect

    if MQTT_USERNAME:
        client.username_pw_set(MQTT_USERNAME, MQTT_PASSWORD)

    # Tự động reconnect
    client.reconnect_delay_set(min_delay=1, max_delay=30)

    try:
        client.connect(MQTT_BROKER, MQTT_PORT, keepalive=60)
    except Exception as e:
        logger.error("Không thể kết nối broker: %s", e)
        return

    client.loop_start()

    logger.info("=== Raspberry Pi MQTT Publisher === Device: %s ===", DEVICE_ID)
    logger.info("Gửi dữ liệu mỗi %d giây lên topic: %s", SEND_INTERVAL, TOPIC_PUBLISH)

    try:
        while True:
            sensor_data = read_sensor()
            if sensor_data:
                payload = {
                    "device_id": DEVICE_ID,
                    **sensor_data,
                }
                info = client.publish(TOPIC_PUBLISH, json.dumps(payload), qos=1)
                if info.rc == mqtt.MQTT_ERR_SUCCESS:
                    logger.info("Published: %s", payload)
                else:
                    logger.error("Publish failed rc=%d", info.rc)
            time.sleep(SEND_INTERVAL)

    except KeyboardInterrupt:
        logger.info("Đã dừng bởi người dùng (Ctrl+C)")
    finally:
        client.loop_stop()
        client.disconnect()
        if USE_REAL_SENSOR:
            dht_device.exit()
        logger.info("Cleanup xong. Goodbye!")


if __name__ == "__main__":
    main()
