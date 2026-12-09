import json

import pytest

from common.processing import ProcessingError, parse_message, process


def msg(sensor_type="temperature", value=22.0, unit="celsius"):
    return parse_message(
        json.dumps(
            {
                "message_id": "a" * 32,
                "sensor_id": "s-1",
                "sensor_type": sensor_type,
                "value": value,
                "unit": unit,
                "location": {"lat": 50.0, "lon": 30.0},
                "measured_at": "2026-12-09T10:00:00Z",
            }
        )
    )


def test_normal_temperature():
    row = process(msg(), 21.5)
    assert row["value"] == 22.0
    assert row["delta"] == 0.5
    assert row["is_anomaly"] == 0
    assert row["anomaly_reason"] is None


def test_fahrenheit_is_converted_to_celsius():
    row = process(msg(value=212.0, unit="°F"), None)
    assert row["value"] == 100.0
    assert row["unit"] == "celsius"
    assert row["raw_value"] == 212.0
    assert row["raw_unit"] == "°F"
    assert row["anomaly_reason"] == "out_of_range"


def test_temperature_out_of_range_and_step():
    row = process(msg(value=95.0), 22.0)
    assert row["is_anomaly"] == 1
    assert row["anomaly_reason"] == "out_of_range,step_exceeded"


def test_humidity_fraction_is_converted_to_percent():
    row = process(msg("humidity", 0.45, "fraction"), None)
    assert row["value"] == 45.0
    assert row["unit"] == "percent"


def test_humidity_above_100_is_anomaly():
    assert process(msg("humidity", 130.0, "percent"), 50.0)["anomaly_reason"] == "out_of_range,step_exceeded"


def test_light_kilolux_is_converted_to_lux():
    row = process(msg("light", 1.5, "klx"), None)
    assert row["value"] == 1500.0
    assert row["unit"] == "lux"


def test_light_negative_is_anomaly():
    assert process(msg("light", -5.0, "lux"), 100.0)["anomaly_reason"] == "out_of_range"


def test_light_big_jump_is_anomaly():
    assert process(msg("light", 60000.0, "lux"), 100.0)["anomaly_reason"] == "step_exceeded"


def test_unit_incompatible_with_type_is_rejected():
    with pytest.raises(ProcessingError):
        process(msg("humidity", 45.0, "celsius"), None)


def test_malformed_json_is_rejected():
    with pytest.raises(ProcessingError):
        parse_message("{not json")


def test_missing_fields_is_rejected():
    with pytest.raises(ProcessingError):
        parse_message(json.dumps({"sensor_id": "s-1"}))
