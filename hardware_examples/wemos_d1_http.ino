/*
 * wemos_d1_http.ino
 * Code mẫu cho Wemos D1 Mini gửi dữ liệu DHT22 qua HTTP POST
 *
 * Luồng: Wemos --> WiFi --> HTTP POST /api/wemos/data --> FastAPI --> InfluxDB + WebSocket --> Dashboard
 *
 * Libraries cần cài (Arduino Library Manager):
 *   - DHT sensor library by Adafruit
 *   - Adafruit Unified Sensor
 *   - ArduinoJson (version 6.x)
 */

#include <ESP8266WiFi.h>
#include <ESP8266HTTPClient.h>
#include <WiFiClient.h>
#include <DHT.h>
#include <ArduinoJson.h>

// ── WiFi Config ───────────────────────────────────────────────
const char* WIFI_SSID     = "YOUR_WIFI_SSID";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";

// ── Server Config ─────────────────────────────────────────────
const char* SERVER_URL    = "http://192.168.1.100:8000/api/wemos/data"; // Thay IP của máy chạy server
const char* DEVICE_ID     = "wemos_01";

// ── DHT Sensor ────────────────────────────────────────────────
#define DHTPIN  D4       // GPIO pin kết nối DHT22
#define DHTTYPE DHT22
DHT dht(DHTPIN, DHTTYPE);

// ── Interval ──────────────────────────────────────────────────
const unsigned long SEND_INTERVAL_MS = 5000; // Gửi mỗi 5 giây
unsigned long lastSend = 0;

// ─────────────────────────────────────────────────────────────
void setup() {
  Serial.begin(115200);
  dht.begin();

  Serial.println("\n[WEMOS] Connecting to WiFi: " + String(WIFI_SSID));
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }

  Serial.println("\n[WEMOS] WiFi connected! IP: " + WiFi.localIP().toString());
}

void loop() {
  unsigned long now = millis();
  if (now - lastSend < SEND_INTERVAL_MS) return;
  lastSend = now;

  // Đọc cảm biến
  float temp = dht.readTemperature();
  float hum  = dht.readHumidity();

  if (isnan(temp) || isnan(hum)) {
    Serial.println("[WEMOS] DHT read failed!");
    return;
  }

  Serial.printf("[WEMOS] Temp=%.1f°C  Hum=%.1f%%\n", temp, hum);

  // Tạo JSON payload
  StaticJsonDocument<200> doc;
  doc["device_id"]   = DEVICE_ID;
  doc["temperature"] = temp;
  doc["humidity"]    = hum;

  String body;
  serializeJson(doc, body);

  // Gửi HTTP POST
  if (WiFi.status() == WL_CONNECTED) {
    WiFiClient client;
    HTTPClient http;
    http.begin(client, SERVER_URL);
    http.addHeader("Content-Type", "application/json");

    int code = http.POST(body);
    if (code == 200) {
      Serial.println("[WEMOS] Data sent OK: " + http.getString());
    } else {
      Serial.printf("[WEMOS] HTTP POST failed, code=%d\n", code);
    }
    http.end();
  } else {
    Serial.println("[WEMOS] WiFi disconnected, reconnecting...");
    WiFi.reconnect();
  }
}
