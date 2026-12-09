import pytest

from common.validation import parse_iso_utc, validate_measurement


def good():
    return {
        "sensor_id": "temp-01",
        "sensor_type": "temperature",
        "value": 22.5,
        "unit": "celsius",
        "location": {"lat": 50.45, "lon": 30.52},
        "measured_at": "2026-12-09T10:00:00.123Z",
    }


def test_valid_payload():
    clean, errors = validate_measurement(good())
    assert errors == []
    assert clean["value"] == 22.5
    assert clean["measured_at"].microsecond == 123000


def test_missing_fields_are_all_reported():
    clean, errors = validate_measurement({})
    assert clean is None
    assert {e["field"] for e in errors} == {"sensor_id", "sensor_type", "value", "unit", "location", "measured_at"}


@pytest.mark.parametrize(
    "field,value",
    [
        ("sensor_id", "bad id!"),
        ("sensor_id", ""),
        ("sensor_type", "pressure"),
        ("value", "22"),
        ("value", True),
        ("value", float("nan")),
        ("unit", ""),
        ("unit", "x" * 17),
        ("location", {"lat": 91, "lon": 0}),
        ("location", {"lat": 0, "lon": 181}),
        ("location", "kyiv"),
        ("measured_at", "2026-12-09T10:00:00"),
        ("measured_at", "2026-12-09T10:00:00+02:00"),
        ("measured_at", "yesterday"),
        ("measured_at", 12345),
        ("measured_at", "1999-01-01T00:00:00Z"),
    ],
)
def test_invalid_fields(field, value):
    payload = good()
    payload[field] = value
    clean, errors = validate_measurement(payload)
    assert clean is None
    assert errors and errors[0]["field"].startswith(field)


def test_body_must_be_object():
    assert validate_measurement([1, 2])[1][0]["field"] == "$"


def test_utc_offset_zero_is_accepted():
    assert parse_iso_utc("2026-12-09T10:00:00+00:00").hour == 10
