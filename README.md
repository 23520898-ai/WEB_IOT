# IoT Web Server — NHOM02

Nền tảng IoT tự xây thay thế Thingsboard, sử dụng **FastAPI + InfluxDB + MQTT + WebSocket**.

---

## Kiến Trúc Hệ Thống

```
Wemos D1 Mini ──── HTTP POST /api/wemos/data ────┐
                                                   ├──► FastAPI ──► InfluxDB
Raspberry Pi ──── MQTT publish ────► Mosquitto ───┘       │
                                                           │ WebSocket broadcast
                                                           ▼
                                               Browser Dashboard (Chart.js)
```

---

## Yêu Cầu

| Thành phần | Phiên bản |
|---|---|
| Python | 3.12+ |
| uv | latest |
| InfluxDB OSS | 2.7 |
| Mosquitto | 2.x |

---

## Cài Đặt Từng Bước

### 1. Cài `uv` (nếu chưa có)

**Windows (PowerShell):**
```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

**Linux / macOS:**
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

---

### 2. Clone / Mở thư mục dự án

```bash
cd iot-web-server
```

---

### 3. Tạo file `.env`

```bash
cp .env.example .env
```

Chỉnh sửa `.env` với token InfluxDB thực tế:

```env
INFLUX_URL=http://localhost:8086
INFLUX_TOKEN=<token-từ-influxdb-ui>
INFLUX_ORG=iot-org
INFLUX_BUCKET=sensor_data

MQTT_HOST=localhost
MQTT_PORT=1883
```

---

### 4. Sync môi trường ảo và cài thư viện

```bash
uv sync
```

> `uv` tự tạo `.venv` và cài tất cả dependencies từ `pyproject.toml` — nhanh hơn pip ~10x.

---

### 5. Chạy InfluxDB và Mosquitto

**Cách A — Docker (khuyên dùng):**

```bash
# InfluxDB
docker run -d --name influxdb \
  -p 8086:8086 \
  -e DOCKER_INFLUXDB_INIT_MODE=setup \
  -e DOCKER_INFLUXDB_INIT_USERNAME=admin \
  -e DOCKER_INFLUXDB_INIT_PASSWORD=password123 \
  -e DOCKER_INFLUXDB_INIT_ORG=iot-org \
  -e DOCKER_INFLUXDB_INIT_BUCKET=sensor_data \
  -e DOCKER_INFLUXDB_INIT_ADMIN_TOKEN=my-super-secret-token \
  influxdb:2.7

# Mosquitto MQTT Broker
docker run -d --name mosquitto \
  -p 1883:1883 \
  eclipse-mosquitto
```

**Cách B — Cài native:**
- InfluxDB: https://docs.influxdata.com/influxdb/v2/install/
- Mosquitto: `sudo apt install mosquitto` hoặc https://mosquitto.org/download/

---

### 6. Khởi động Web Server

```bash
# Dùng script entry point (uvicorn tự động)
uv run iot-server

# Hoặc trực tiếp với reload (phát triển)
uv run uvicorn src.main:app --reload --host 0.0.0.0 --port 8000
```

Mở trình duyệt: **http://localhost:8000**

---

## API Endpoints

| Method | URL | Mô tả |
|--------|-----|-------|
| `GET`  | `/` | Dashboard chính |
| `POST` | `/api/wemos/data` | Nhận dữ liệu từ Wemos (HTTP) |
| `GET`  | `/api/history/{device_id}?field=temperature` | Lịch sử dữ liệu (cho Chart.js) |
| `POST` | `/api/control/{device_id}` | Gửi lệnh điều khiển qua MQTT |
| `GET`  | `/api/status` | Health check |
| `WS`   | `/ws` | WebSocket realtime |
| `GET`  | `/docs` | Swagger UI |

---

## Test Nhanh (Giả Lập Thiết Bị)

**Windows PowerShell (khuyên dùng):**
```powershell
Invoke-RestMethod -Method Post -Uri "http://localhost:8000/api/wemos/data" `
  -ContentType "application/json" `
  -Body '{"device_id":"wemos_01","temperature":30.5,"humidity":65.2}'
```

**Windows (dùng curl thật, không phải alias PowerShell):**
```powershell
curl.exe -X POST "http://localhost:8000/api/wemos/data" `
  -H "Content-Type: application/json" `
  -d "{\"device_id\":\"wemos_01\",\"temperature\":30.5,\"humidity\":65.2}"
```

**Linux / macOS (curl):**
```bash
curl -X POST http://localhost:8000/api/wemos/data \
  -H "Content-Type: application/json" \
  -d '{"device_id":"wemos_01","temperature":30.5,"humidity":65.2}'
```

**Gửi dữ liệu qua MQTT (mosquitto_pub):**
```bash
mosquitto_pub -h localhost -t "raspberry/raspi_01/sensors" \
  -m '{"temperature":28.5,"humidity":72.1}'
```

**Gửi lệnh điều khiển (PowerShell):**
```powershell
Invoke-RestMethod -Method Post -Uri "http://localhost:8000/api/control/wemos_01" `
  -ContentType "application/json" `
  -Body '{"action":"turn_on","payload":{"device":"led"}}'
```

---

## Cấu Trúc Dự Án

```
iot-web-server/
├── pyproject.toml              # UV + dependencies
├── .env.example                # Biến môi trường mẫu
├── src/
│   ├── main.py                 # FastAPI app + lifespan
│   ├── config/settings.py      # Pydantic Settings (.env)
│   ├── models/sensor_data.py   # Pydantic models
│   ├── api/
│   │   ├── endpoints.py        # REST API + WebSocket
│   │   └── websocket_manager.py
│   └── services/
│       ├── influx_service.py   # InfluxDB read/write
│       └── mqtt_service.py     # MQTT subscriber
├── static/
│   ├── index.html              # Dashboard UI
│   ├── style.css               # Dark theme
│   └── dashboard.js            # WebSocket + Chart.js
└── hardware_examples/
    ├── wemos_d1_http.ino       # Arduino code
    └── raspberry_pi_mqtt.py    # Pi MQTT publisher
```

---

## Hardware Examples

- **`hardware_examples/wemos_d1_http.ino`** — Upload lên Wemos D1 Mini, đọc DHT22 gửi HTTP POST mỗi 5 giây.
- **`hardware_examples/raspberry_pi_mqtt.py`** — Chạy trên Raspberry Pi, publish MQTT mỗi 5 giây. Đặt `USE_REAL_SENSOR=True` nếu có DHT22 thật.
