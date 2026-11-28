from app.services.anomaly_service import calculate_anomaly_score
import asyncio

from app.schemas.telemetry import TelemetryCreate
from app.services import mqtt_service
from app.services.mqtt_service import MQTTService, parse_topic, subscription_topics

# One reading at night: battery on the bus at 3.28 V feeding the LED (device units: V, mA).
NIGHT = {"battery_voltage": 3.28, "battery_current": 141.0, "solar_current": 0.0, "current": 140.0,
         "lux": 1.67, "temperature_ambient": 25.9}


def test_normal_readings_score_zero() -> None:
    assert calculate_anomaly_score(NIGHT) == 0.0
    # full battery in sun: the bus shows the panel's 7.2 V, which is normal
    assert calculate_anomaly_score({**NIGHT, "battery_voltage": 7.2, "battery_current": 0.0, "current": 0.0,
                                    "solar_current": 4.0, "lux": 30000}) == 0.0
    # charging at 1.8 A reads a high bus voltage because of the I*R drop, also normal
    assert calculate_anomaly_score({**NIGHT, "battery_voltage": 4.1, "battery_current": -1755.0,
                                    "solar_current": 1764.0, "current": 0.0, "lux": 20000}) == 0.0
    # a PWM "off" snapshot of the LED is not a fault
    assert calculate_anomaly_score({**NIGHT, "current": 0.0}) == 0.0


def test_empty_battery_marks_the_lamp() -> None:
    assert calculate_anomaly_score({**NIGHT, "battery_voltage": 0.75}) == 1.0
    assert 0 < calculate_anomaly_score({**NIGHT, "battery_voltage": 3.05}) < 0.7


def test_sensor_error_and_lamp_in_sun_do_not_mark_the_lamp_alone() -> None:
    assert calculate_anomaly_score({**NIGHT, "temperature_ambient": -127.0}) == 0.5
    sunny_lit = {**NIGHT, "battery_voltage": 7.2, "battery_current": 0.0, "lux": 30000, "solar_current": 144.0}
    assert calculate_anomaly_score(sunny_lit) == 0.4


def test_anomaly_score_stays_in_range() -> None:
    score = calculate_anomaly_score({"battery_voltage": 12.0, "battery_current": 0.0, "solar_current": 3000.0,
                                     "current": 0.0, "temperature_internal": 85.0, "lux": 0.0})
    assert 0 <= score <= 1


def test_mqtt_payload_decode_accepts_bytes() -> None:
    service = MQTTService()
    decoded = service._decode_payload(b'{"lamp_code":"SL-001","battery_level":88}')
    assert decoded["lamp_code"] == "SL-001"
    assert decoded["battery_level"] == 88


# A message as the ESP32 sketch publishes it (MQTT Web Client, 7 Nov 2026).
SKETCH_TOPIC = "polman/kkn-indrakila/pju/F8DAD4D4/telemetry"
SKETCH_PAYLOAD = ('{"device_id":"kkn-indrakila-F8DAD4D4","uptime_ms":700248,"v1_solar":0.78,"i1_solar_ma":0.00,'
                  '"p1_solar_mw":0.00,"v2_batt":0.79,"i2_batt_ma":-12.5,"p2_batt_mw":0.00,"v3_load":0.00,'
                  '"i3_load_ma":140.9,"p3_load_mw":462.0,"lux":5.83,"temp_c":27.31}')


def test_both_topic_layouts_are_routed() -> None:
    assert parse_topic("pju/default/PJU-IDK-01/telemetry") == ("PJU-IDK-01", "telemetry")
    assert parse_topic(SKETCH_TOPIC) == ("F8DAD4D4", "telemetry")
    assert parse_topic("pju/default/PJU-IDK-01/cmd/brightness") == ("PJU-IDK-01", "cmd")
    assert parse_topic("other/topic") is None


def test_default_subscription_covers_the_sketch_topic() -> None:
    assert subscription_topics(None) == ["pju/#", "+/+/pju/+/telemetry"]
    assert subscription_topics("pju/#") == ["pju/#"]
    assert subscription_topics(" pju/#, a/+/pju/+/telemetry ,") == ["pju/#", "a/+/pju/+/telemetry"]


def test_sketch_payload_maps_to_telemetry_fields() -> None:
    t = TelemetryCreate(**MQTTService()._decode_payload(SKETCH_PAYLOAD))
    assert (t.solar_voltage, t.solar_current, t.solar_power) == (0.78, 0.0, 0.0)
    assert (t.battery_voltage, t.battery_current) == (0.79, -12.5)     # mA, negative = charging
    assert (t.voltage, t.current, t.power) == (0.0, 140.9, 462.0)
    assert (t.lux, t.temperature_ambient) == (5.83, 27.31)
    assert t.timestamp is None                                         # stamped by the server on arrival


def test_sketch_message_is_ingested_under_its_device_id(monkeypatch) -> None:
    seen = []

    class _Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    async def fake_ingest(db, payload):
        seen.append(payload)

    monkeypatch.setattr(mqtt_service, "AsyncSessionLocal", _Session)
    monkeypatch.setattr(mqtt_service, "ingest_telemetry_payload", fake_ingest)
    asyncio.run(MQTTService().handle_message(SKETCH_TOPIC, SKETCH_PAYLOAD.encode()))
    assert len(seen) == 1
    assert seen[0].lamp_code == "kkn-indrakila-F8DAD4D4"
    assert seen[0].current == 140.9
