from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # InfluxDB
    influx_url: str = "http://localhost:8086"
    influx_token: str = "my-super-secret-token"
    influx_org: str = "iot-org"
    influx_bucket: str = "sensor_data"

    # MQTT Broker
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_username: str = ""
    mqtt_password: str = ""
    mqtt_topic: str = "raspberry/+/sensors"

    # App
    app_host: str = "0.0.0.0"
    app_port: int = 8000

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


# Singleton - dùng chung toàn app
settings = Settings()
