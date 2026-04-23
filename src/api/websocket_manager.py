import logging
from fastapi import WebSocket
from typing import List

logger = logging.getLogger(__name__)


class WebSocketManager:
    """
    Quản lý tất cả kết nối WebSocket đang hoạt động.

    Khi backend nhận dữ liệu mới (từ MQTT hoặc HTTP POST),
    gọi broadcast() để đẩy ngay đến tất cả trình duyệt đang mở dashboard.
    """

    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        """Chấp nhận kết nối WebSocket mới."""
        await websocket.accept()
        self.active_connections.append(websocket)
        logger.info(
            "WebSocket connected. Total active: %d", len(self.active_connections)
        )

    def disconnect(self, websocket: WebSocket):
        """Xóa WebSocket khi client ngắt kết nối."""
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
        logger.info(
            "WebSocket disconnected. Total active: %d", len(self.active_connections)
        )

    async def broadcast(self, data: dict):
        """
        Gửi dữ liệu JSON đến tất cả client đang kết nối.
        Tự động dọn dẹp connection đã đóng.
        """
        dead_connections = []
        for ws in self.active_connections:
            try:
                await ws.send_json(data)
            except Exception as exc:
                logger.warning("Broadcast failed for a client, removing: %s", exc)
                dead_connections.append(ws)

        for ws in dead_connections:
            self.disconnect(ws)

    @property
    def connection_count(self) -> int:
        return len(self.active_connections)


# Singleton dùng chung toàn app
ws_manager = WebSocketManager()
