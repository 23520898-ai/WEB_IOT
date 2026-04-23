from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class SensorData(BaseModel):
    """Model chung cho dữ liệu cảm biến từ mọi nguồn (MQTT hoặc HTTP)"""
    device_id: str
    temperature: Optional[float] = None
    humidity: Optional[float] = None
    pressure: Optional[float] = None
    timestamp: Optional[datetime] = None
    source: Optional[str] = "unknown"  # "mqtt" | "http"


class WemosData(BaseModel):
    """Model cho dữ liệu gửi từ Wemos D1 Mini qua HTTP POST /api/wemos/data"""
    device_id: str = Field(default="wemos_01", description="ID thiết bị")
    temperature: float = Field(..., ge=-40, le=85, description="Nhiệt độ (°C)")
    humidity: float = Field(..., ge=0, le=100, description="Độ ẩm (%)")
    pressure: Optional[float] = Field(default=None, ge=800, le=1200, description="Áp suất (hPa)")


class CommandPayload(BaseModel):
    """Model cho lệnh điều khiển gửi xuống thiết bị qua MQTT"""
    action: str = Field(..., description="Hành động: turn_on, turn_off, toggle, set_value")
    payload: Optional[dict] = Field(default=None, description="Dữ liệu đính kèm (tuỳ chọn)")
