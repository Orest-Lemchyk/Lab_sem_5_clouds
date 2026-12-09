import math
import re
from datetime import datetime, timedelta, timezone

SENSOR_TYPES = ("temperature", "humidity", "light")
SENSOR_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
MIN_YEAR = 2000
MAX_YEAR = 2100


def parse_iso_utc(value):
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError("must be an ISO 8601 string")
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        raise ValueError("invalid ISO 8601 timestamp")
    if dt.tzinfo is None or dt.utcoffset() != timedelta(0):
        raise ValueError("must be in UTC (suffix Z or +00:00)")
    dt = dt.astimezone(timezone.utc)
    if not MIN_YEAR <= dt.year <= MAX_YEAR:
        raise ValueError(f"year must be between {MIN_YEAR} and {MAX_YEAR}")
    return dt


def format_utc(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z"


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def validate_measurement(payload):
    errors = []

    def err(field, message):
        errors.append({"field": field, "message": message})

    if not isinstance(payload, dict):
        return None, [{"field": "$", "message": "body must be a JSON object"}]

    sensor_id = payload.get("sensor_id")
    if sensor_id is None:
        err("sensor_id", "is required")
    elif not isinstance(sensor_id, str) or not SENSOR_ID_RE.match(sensor_id):
        err("sensor_id", "must be a string of 1-64 characters: letters, digits, _ . : -")

    sensor_type = payload.get("sensor_type")
    if sensor_type is None:
        err("sensor_type", "is required")
    elif sensor_type not in SENSOR_TYPES:
        err("sensor_type", "must be one of: " + ", ".join(SENSOR_TYPES))

    value = payload.get("value")
    if value is None:
        err("value", "is required")
    elif not _is_number(value):
        err("value", "must be a finite number")

    unit = payload.get("unit")
    if unit is None:
        err("unit", "is required")
    elif not isinstance(unit, str) or not 1 <= len(unit.strip()) <= 16:
        err("unit", "must be a non-empty string of at most 16 characters")

    lat = lon = None
    location = payload.get("location")
    if location is None:
        err("location", "is required")
    elif not isinstance(location, dict):
        err("location", "must be an object with lat and lon")
    else:
        lat, lon = location.get("lat"), location.get("lon")
        if not _is_number(lat) or not -90 <= lat <= 90:
            err("location.lat", "must be a number between -90 and 90")
        if not _is_number(lon) or not -180 <= lon <= 180:
            err("location.lon", "must be a number between -180 and 180")

    measured_at = None
    raw_time = payload.get("measured_at")
    if raw_time is None:
        err("measured_at", "is required")
    else:
        try:
            measured_at = parse_iso_utc(raw_time)
        except ValueError as e:
            err("measured_at", str(e))

    if errors:
        return None, errors

    return {
        "sensor_id": sensor_id,
        "sensor_type": sensor_type,
        "value": float(value),
        "unit": unit.strip(),
        "location": {"lat": float(lat), "lon": float(lon)},
        "measured_at": measured_at,
    }, []
