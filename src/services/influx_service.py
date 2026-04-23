import logging
from datetime import datetime, timezone
from influxdb_client import InfluxDBClient, Point, WritePrecision
from influxdb_client.client.write_api import SYNCHRONOUS
from src.config.settings import settings

logger = logging.getLogger(__name__)


class InfluxService:
    """
    Service quản lý kết nối và thao tác với InfluxDB.

    Luồng ghi:
        Wemos HTTP / Raspberry MQTT
            --> FastAPI endpoint / MQTT callback
            --> influx_service.write_sensor_data()
            --> InfluxDB bucket "sensor_data"
            --> measurement="environment", tag=device_id, field=sensor_field

    Luồng đọc:
        Frontend Chart.js
            --> GET /api/history/{device_id}
            --> influx_service.query_history()
            --> Flux query
            --> InfluxDB
            --> JSON trả về frontend
    """

    def __init__(self):
        self.client: InfluxDBClient | None = None
        self.write_api = None
        self.query_api = None

    def connect(self):
        """Kết nối đến InfluxDB và đảm bảo bucket tồn tại."""
        try:
            self.client = InfluxDBClient(
                url=settings.influx_url,
                token=settings.influx_token,
                org=settings.influx_org,
            )
            self.write_api = self.client.write_api(write_options=SYNCHRONOUS)
            self.query_api = self.client.query_api()

            # Kiểm tra kết nối
            self.client.ping()
            logger.info("InfluxDB connected: %s", settings.influx_url)

            # Tự động tạo bucket nếu chưa có
            self._ensure_bucket()
        except Exception as exc:
            logger.error("InfluxDB connection FAILED: %s", exc)
            logger.warning("Server will start but data persistence is disabled.")

    def _ensure_bucket(self):
        """Tạo bucket 'sensor_data' nếu chưa tồn tại (retention 30 ngày)."""
        try:
            buckets_api = self.client.buckets_api()
            bucket = buckets_api.find_bucket_by_name(settings.influx_bucket)
            if bucket is None:
                buckets_api.create_bucket(
                    bucket_name=settings.influx_bucket,
                    org=settings.influx_org,
                    retention_rules=[
                        {"type": "expire", "everySeconds": 60 * 60 * 24 * 30}
                    ],
                )
                logger.info("Bucket '%s' created (30-day retention)", settings.influx_bucket)
            else:
                logger.info("Bucket '%s' already exists", settings.influx_bucket)
        except Exception as exc:
            logger.error("Failed to ensure bucket: %s", exc)

    def write_sensor_data(self, device_id: str, field: str, value: float):
        """
        Ghi một điểm dữ liệu vào InfluxDB.

        Args:
            device_id: ID thiết bị (tag, dùng để filter khi query).
            field:     Tên trường ("temperature", "humidity", "pressure").
            value:     Giá trị số thực.
        """
        if self.write_api is None:
            logger.warning("InfluxDB not connected, skipping write.")
            return
        try:
            point = (
                Point("environment")
                .tag("device_id", device_id)
                .field(field, float(value))
                .time(datetime.now(timezone.utc), WritePrecision.NANOSECONDS)
            )
            self.write_api.write(
                bucket=settings.influx_bucket,
                org=settings.influx_org,
                record=point,
            )
            logger.debug("Wrote [%s] %s=%s", device_id, field, value)
        except Exception as exc:
            logger.error("InfluxDB write error: %s", exc)

    def query_history(
        self, device_id: str, field: str = "temperature", limit: int = 100
    ) -> list[dict]:
        """
        Truy vấn lịch sử bằng Flux query, trả về list dict để frontend vẽ Chart.js.

        Returns:
            [{"time": "ISO8601", "value": float, "device_id": str}, ...]
        """
        if self.query_api is None:
            logger.warning("InfluxDB not connected, returning empty history.")
            return []

        # Flux query: lấy 24h gần nhất, lọc theo device_id và field, giới hạn 100 bản ghi
        flux = f"""
from(bucket: "{settings.influx_bucket}")
  |> range(start: -24h)
  |> filter(fn: (r) => r._measurement == "environment")
  |> filter(fn: (r) => r.device_id == "{device_id}")
  |> filter(fn: (r) => r._field == "{field}")
  |> sort(columns: ["_time"], desc: true)
  |> limit(n: {limit})
  |> sort(columns: ["_time"], desc: false)
"""
        try:
            result = self.query_api.query(flux, org=settings.influx_org)
            records = []
            for table in result:
                for record in table.records:
                    records.append(
                        {
                            "time": record.get_time().isoformat(),
                            "value": record.get_value(),
                            "field": record.get_field(),
                            "device_id": record.values.get("device_id"),
                        }
                    )
            return records
        except Exception as exc:
            logger.error("InfluxDB query error: %s", exc)
            return []

    def disconnect(self):
        """Đóng kết nối khi shutdown server."""
        if self.client:
            self.client.close()
            logger.info("InfluxDB disconnected.")


# Singleton dùng chung toàn app
influx_service = InfluxService()
