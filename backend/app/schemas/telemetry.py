from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from pydantic import model_validator

from app.schemas.common import ORMModel

# Column names of the ESP32 data logger (Dataset_PJU_ML) -> telemetry fields.
# Units stay as the device sends them: V, mA, mW, lux, degC.
LOGGER_KEYS = {
    "Timestamp": "timestamp",
    "V1_Solar": "solar_voltage",
    "I1_Solar": "solar_current",
    "P1_Solar": "solar_power",
    "V2_Batt": "battery_voltage",
    "I2_Batt": "battery_current",
    "V3_Load": "voltage",
    "I3_Load": "current",
    "P3_Load": "power",
    "Lux": "lux",
    "Temp_C": "temperature_ambient",  # DS18B20 hangs in open air
}
# JSON keys of the ESP32 MQTT sketch (topic polman/kkn-indrakila/pju/<chipId>/telemetry), e.g.
# {"device_id":"kkn-indrakila-F8DAD4D4","uptime_ms":700248,"v1_solar":0.78,"i1_solar_ma":0.00,...}.
# The sketch sends no wall-clock time, so the server stamps the reading when it arrives.
FIRMWARE_KEYS = {
    "v1_solar": "solar_voltage",
    "i1_solar_ma": "solar_current",
    "p1_solar_mw": "solar_power",
    "v2_batt": "battery_voltage",
    "i2_batt_ma": "battery_current",
    "v3_load": "voltage",
    "i3_load_ma": "current",
    "p3_load_mw": "power",
    "temp_c": "temperature_ambient",
}
WIB = timezone(timedelta(hours=7))


def _logger_timestamp(value: Any) -> Any:
    """Logger time ``22/10/2026 8:04:55`` (local WIB) -> aware datetime; other values unchanged."""
    if isinstance(value, str):
        try:
            return datetime.strptime(value.strip(), "%d/%m/%Y %H:%M:%S").replace(tzinfo=WIB)
        except ValueError:
            return value
    return value


class TelemetryCreate(ORMModel):
    lamp_code: str | None = None
    timestamp: datetime | None = None
    voltage: float | None = None
    current: float | None = None
    power: float | None = None
    energy: float | None = None
    solar_voltage: float | None = None
    solar_current: float | None = None
    solar_power: float | None = None
    solar_energy_today: float | None = None
    battery_level: float | None = None
    battery_voltage: float | None = None
    battery_current: float | None = None
    temperature_internal: float | None = None
    temperature_ambient: float | None = None
    lux: float | None = None
    motion_count: int = 0
    signal_strength: float | None = None
    mqtt_latency_ms: int | None = None
    brightness: float | None = None

    @model_validator(mode="before")
    @classmethod
    def _accept_logger_format(cls, data: Any) -> Any:
        """Accept the data logger's own column names, so firmware can publish rows as logged."""
        if isinstance(data, dict) and any(key in data for key in LOGGER_KEYS):
            data = {LOGGER_KEYS.get(key, key): value for key, value in data.items()}
            data["timestamp"] = _logger_timestamp(data.get("timestamp"))
        if isinstance(data, dict) and any(key in data for key in FIRMWARE_KEYS):
            data = {FIRMWARE_KEYS.get(key, key): value for key, value in data.items()}
        return data


class TelemetryRead(TelemetryCreate):
    id: int
    lamp_id: UUID
    time: datetime
    anomaly_score: float | None = None
