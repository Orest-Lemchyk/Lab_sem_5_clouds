import re
from datetime import timezone

from common import db
from common.http import authorized, json_response
from common.log import log
from common.validation import SENSOR_ID_RE, format_utc, parse_iso_utc

DEFAULT_LIMIT = 100
MAX_LIMIT = 1000


def _parse_limit(raw):
    if raw is None:
        return DEFAULT_LIMIT
    if not re.fullmatch(r"\d{1,6}", str(raw)) or not 1 <= int(raw) <= MAX_LIMIT:
        raise ValueError(f"must be an integer between 1 and {MAX_LIMIT}")
    return int(raw)


def _serialize(row):
    return {
        "sensor_id": row["sensor_id"],
        "sensor_type": row["sensor_type"],
        "value": row["value"],
        "unit": row["unit"],
        "location": {"lat": float(row["lat"]), "lon": float(row["lon"])},
        "measured_at": format_utc(row["measured_at"].replace(tzinfo=timezone.utc)),
        "delta": row["delta"],
        "is_anomaly": bool(row["is_anomaly"]),
        "anomaly_reason": row["anomaly_reason"],
    }


def get_history(event):
    params = event.get("pathParameters") or {}
    query = event.get("queryStringParameters") or {}
    sensor_id = params.get("sensor_id", "")
    errors = []

    if not SENSOR_ID_RE.match(sensor_id):
        errors.append({"field": "sensor_id", "message": "must be a string of 1-64 characters: letters, digits, _ . : -"})

    time_from = time_to = None
    for name in ("from", "to"):
        if name in query:
            try:
                parsed = parse_iso_utc(query[name]).replace(tzinfo=None)
                if name == "from":
                    time_from = parsed
                else:
                    time_to = parsed
            except ValueError as e:
                errors.append({"field": name, "message": str(e)})

    try:
        limit = _parse_limit(query.get("limit"))
    except ValueError as e:
        limit = DEFAULT_LIMIT
        errors.append({"field": "limit", "message": str(e)})

    if time_from and time_to and time_from > time_to:
        errors.append({"field": "from", "message": "must not be later than 'to'"})

    if errors:
        return json_response(400, {"error": "validation_failed", "details": errors})

    sql = (
        "SELECT sensor_id, sensor_type, `value`, unit, lat, lon, measured_at, delta, is_anomaly, anomaly_reason "
        "FROM measurements WHERE sensor_id = %s"
    )
    args = [sensor_id]
    if time_from:
        sql += " AND measured_at >= %s"
        args.append(time_from)
    if time_to:
        sql += " AND measured_at <= %s"
        args.append(time_to)
    sql += " ORDER BY measured_at DESC LIMIT %s"
    args.append(limit)

    conn = db.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, args)
            rows = cur.fetchall()
        conn.rollback()
    except Exception:
        db.reset_conn()
        raise
    return json_response(200, [_serialize(r) for r in rows])


def get_stats(event):
    conn = db.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT sensor_id, MIN(sensor_type) AS sensor_type, COUNT(*) AS count, "
                "MIN(measured_at) AS first_at, MAX(measured_at) AS last_at, SUM(is_anomaly) AS anomalies "
                "FROM measurements GROUP BY sensor_id ORDER BY sensor_id"
            )
            rows = cur.fetchall()
        conn.rollback()
    except Exception:
        db.reset_conn()
        raise
    tz = timezone.utc
    return json_response(
        200,
        [
            {
                "sensor_id": r["sensor_id"],
                "sensor_type": r["sensor_type"],
                "count": int(r["count"]),
                "anomalies": int(r["anomalies"] or 0),
                "first_at": format_utc(r["first_at"].replace(tzinfo=tz)),
                "last_at": format_utc(r["last_at"].replace(tzinfo=tz)),
            }
            for r in rows
        ],
    )


def handler(event, context):
    if not authorized(event):
        return json_response(401, {"error": "unauthorized", "message": "missing or invalid x-api-key"})
    route = event.get("routeKey", "")
    try:
        if route == "GET /stats":
            return get_stats(event)
        return get_history(event)
    except Exception as e:
        log("history_error", error=repr(e))
        return json_response(500, {"error": "internal_error"})
