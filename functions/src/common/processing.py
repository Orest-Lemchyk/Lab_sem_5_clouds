import json
import math

from .validation import validate_measurement


class ProcessingError(Exception):
    pass


def _identity(v):
    return v


RULES = {
    "temperature": {
        "unit": "celsius",
        "range": (-50.0, 60.0),
        "max_step": 5.0,
        "conversions": {
            "celsius": _identity,
            "°c": _identity,
            "c": _identity,
            "fahrenheit": lambda v: (v - 32.0) * 5.0 / 9.0,
            "°f": lambda v: (v - 32.0) * 5.0 / 9.0,
            "f": lambda v: (v - 32.0) * 5.0 / 9.0,
            "kelvin": lambda v: v - 273.15,
            "k": lambda v: v - 273.15,
        },
    },
    "humidity": {
        "unit": "percent",
        "range": (0.0, 100.0),
        "max_step": 20.0,
        "conversions": {
            "percent": _identity,
            "%": _identity,
            "pct": _identity,
            "fraction": lambda v: v * 100.0,
        },
    },
    "light": {
        "unit": "lux",
        "range": (0.0, 100000.0),
        "max_step": 20000.0,
        "conversions": {
            "lux": _identity,
            "lx": _identity,
            "klx": lambda v: v * 1000.0,
            "kilolux": lambda v: v * 1000.0,
        },
    },
}


def parse_message(body):
    try:
        payload = json.loads(body)
    except (TypeError, json.JSONDecodeError):
        raise ProcessingError("message body is not valid JSON")
    clean, errors = validate_measurement(payload)
    if errors:
        raise ProcessingError("invalid message: " + "; ".join(f"{e['field']} {e['message']}" for e in errors))
    clean["message_id"] = str(payload.get("message_id") or "")[:32] or None
    return clean


def process(msg, previous_value):
    rule = RULES[msg["sensor_type"]]
    convert = rule["conversions"].get(msg["unit"].lower())
    if convert is None:
        raise ProcessingError(f"unit '{msg['unit']}' is not supported for {msg['sensor_type']}")

    value = round(convert(msg["value"]), 4)
    if not math.isfinite(value):
        raise ProcessingError("converted value is not finite")

    reasons = []
    low, high = rule["range"]
    if not low <= value <= high:
        reasons.append("out_of_range")

    delta = None
    if previous_value is not None:
        delta = round(value - previous_value, 4)
        if abs(delta) > rule["max_step"]:
            reasons.append("step_exceeded")

    return {
        "sensor_id": msg["sensor_id"],
        "sensor_type": msg["sensor_type"],
        "measured_at": msg["measured_at"].replace(tzinfo=None),
        "value": value,
        "unit": rule["unit"],
        "raw_value": msg["value"],
        "raw_unit": msg["unit"],
        "lat": msg["location"]["lat"],
        "lon": msg["location"]["lon"],
        "delta": delta,
        "is_anomaly": 1 if reasons else 0,
        "anomaly_reason": ",".join(reasons) if reasons else None,
        "message_id": msg["message_id"],
    }
