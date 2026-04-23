import logging
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect, Query

from src.models.sensor_data import WemosData, CommandPayload
from src.services.influx_service import influx_service
from src.services.mqtt_service import mqtt_service
from src.api.websocket_manager import ws_manager

logger = logging.getLogger(__name__)

router = APIRouter()


# =============================================================================
# POST /api/wemos/data
# Nhận dữ liệu từ Wemos D1 Mini gửi lên qua HTTP
# Luồng: Wemos (HTTP POST) -> FastAPI -> InfluxDB + WebSocket broadcast -> Chart.js
# =============================================================================
@router.post("/api/wemos/data", summary="Nhận dữ liệu từ Wemos D1 Mini (HTTP)")
async def receive_wemos_data(data: WemosData):
    """
    Endpoint dành cho Wemos D1 Mini gửi dữ liệu cảm biến qua HTTP POST.

    Body JSON mẫu:
    ```json
    {
      "device_id": "wemos_01",
      "temperature": 30.5,
      "humidity": 65.2,
      "pressure": 1013.0
    }
    ```
    """
    try:
        # 1. Ghi vào InfluxDB time-series database
        influx_service.write_sensor_data(data.device_id, "temperature", data.temperature)
        influx_service.write_sensor_data(data.device_id, "humidity", data.humidity)
        if data.pressure is not None:
            influx_service.write_sensor_data(data.device_id, "pressure", data.pressure)

        # 2. Broadcast realtime qua WebSocket đến toàn bộ frontend đang mở
        broadcast_payload = {
            "device_id": data.device_id,
            "temperature": data.temperature,
            "humidity": data.humidity,
            "pressure": data.pressure,
            "source": "http",
        }
        await ws_manager.broadcast(broadcast_payload)

        logger.info("Wemos data from '%s' saved and broadcast.", data.device_id)
        return {"status": "ok", "message": "Data received", "device_id": data.device_id}

    except Exception as exc:
        logger.error("Error processing Wemos data: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc))


# =============================================================================
# GET /api/history/{device_id}
# Truy vấn lịch sử từ InfluxDB để vẽ biểu đồ Chart.js
# =============================================================================
@router.get("/api/history/{device_id}", summary="Lấy lịch sử dữ liệu cảm biến")
async def get_history(
    device_id: str,
    field: str = Query(default="temperature", description="Trường dữ liệu: temperature | humidity | pressure"),
    limit: int = Query(default=100, ge=1, le=500, description="Số bản ghi tối đa"),
):
    """
    Trả về list các điểm dữ liệu lịch sử dùng để vẽ Line Chart.

    Response mẫu:
    ```json
    {
      "device_id": "wemos_01",
      "field": "temperature",
      "data": [
        {"time": "2024-01-01T12:00:00+00:00", "value": 30.5, "device_id": "wemos_01"},
        ...
      ]
    }
    ```
    """
    # Chỉ cho phép các field hợp lệ để tránh Flux injection
    allowed_fields = {"temperature", "humidity", "pressure"}
    if field not in allowed_fields:
        raise HTTPException(status_code=400, detail=f"field phải là một trong: {allowed_fields}")

    records = influx_service.query_history(device_id, field, limit)
    return {"device_id": device_id, "field": field, "data": records}


# =============================================================================
# POST /api/control/{device_id}
# Gửi lệnh điều khiển xuống thiết bị qua MQTT
# =============================================================================
@router.post("/api/control/{device_id}", summary="Gửi lệnh điều khiển qua MQTT")
async def control_device(device_id: str, command: CommandPayload):
    """
    Publish lệnh xuống topic `raspberry/{device_id}/control`.

    Body JSON mẫu:
    ```json
    {"action": "turn_on", "payload": {"led": 1}}
    ```
    """
    topic = f"raspberry/{device_id}/control"
    mqtt_service.publish(topic, {
        "action": command.action,
        "payload": command.payload or {},
    })
    return {"status": "ok", "message": f"Command '{command.action}' sent to {device_id}"}


# =============================================================================
# GET /api/status - Health check
# =============================================================================
@router.get("/api/status", summary="Health check")
async def status():
    return {
        "status": "running",
        "mqtt_connected": mqtt_service.is_connected,
        "influx_connected": influx_service.client is not None,
        "ws_connections": ws_manager.connection_count,
    }


# =============================================================================
# WebSocket /ws - Realtime data push
# =============================================================================
@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """
    WebSocket endpoint - giữ kết nối mở để nhận dữ liệu realtime.
    Frontend kết nối tại: ws://localhost:8000/ws
    """
    await ws_manager.connect(websocket)
    try:
        while True:
            # Chờ ping/pong hoặc message từ client để phát hiện ngắt kết nối
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
