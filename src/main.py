import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from src.api.endpoints import router
from src.services.influx_service import influx_service
from src.services.mqtt_service import mqtt_service
from src.api.websocket_manager import ws_manager
from src.config.settings import settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s - %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)


# =============================================================================
# MQTT Data Handler
# Được gọi từ paho thread thông qua asyncio.run_coroutine_threadsafe
# Luồng: Raspberry Pi MQTT -> Broker -> paho callback -> (bridge) -> đây
# =============================================================================
async def handle_mqtt_data(payload: dict):
    """
    Xử lý trung tâm cho dữ liệu MQTT:
        1. Ghi từng sensor field vào InfluxDB.
        2. Broadcast JSON sang tất cả WebSocket client (frontend).

    payload ví dụ:
        {"device_id": "raspi_01", "temperature": 29.1, "humidity": 68.3, "source": "mqtt"}
    """
    device_id = payload.get("device_id", "unknown")

    # Ghi tất cả sensor fields được hỗ trợ
    for field in ("temperature", "humidity", "pressure"):
        if field in payload and payload[field] is not None:
            influx_service.write_sensor_data(device_id, field, payload[field])

    # Push realtime lên frontend qua WebSocket
    await ws_manager.broadcast(payload)
    logger.info("MQTT data from '%s' persisted and broadcast.", device_id)


# =============================================================================
# FastAPI Lifespan - Khởi động và tắt các service
# =============================================================================
@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Chạy khi FastAPI start/stop.
    Thứ tự start: InfluxDB connect -> MQTT connect
    Thứ tự stop:  MQTT disconnect -> InfluxDB disconnect
    """
    logger.info("=" * 60)
    logger.info("  IoT Web Server - NHOM02  |  Starting up...")
    logger.info("=" * 60)

    # 1. Kết nối InfluxDB, tự động tạo bucket "sensor_data"
    influx_service.connect()

    # 2. Kết nối MQTT Broker, đăng ký callback và event loop
    loop = asyncio.get_event_loop()
    mqtt_service.set_event_loop(loop)
    mqtt_service.set_data_callback(handle_mqtt_data)
    mqtt_service.connect()

    logger.info("All services started. Dashboard ready at http://localhost:%d", settings.app_port)

    yield  # Server đang chạy

    # Shutdown
    logger.info("Shutting down services...")
    mqtt_service.disconnect()
    influx_service.disconnect()
    logger.info("Goodbye!")


# =============================================================================
# FastAPI App
# =============================================================================
app = FastAPI(
    title="IoT Dashboard - NHOM02",
    description="Nền tảng IoT tự xây: FastAPI + InfluxDB + MQTT + WebSocket",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# Serve static files (frontend dashboard)
static_dir = Path(__file__).parent.parent / "static"
if static_dir.exists():
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

# Đăng ký tất cả REST + WebSocket routes
app.include_router(router)


@app.get("/", include_in_schema=False)
async def root():
    """Trả về trang dashboard chính."""
    index_file = static_dir / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return {"message": "IoT Server NHOM02 is running. Place index.html in /static/"}


# =============================================================================
# Entry point cho `uv run iot-server`
# =============================================================================
def main():
    uvicorn.run(
        "src.main:app",
        host=settings.app_host,
        port=settings.app_port,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()
