from common import db
from common.log import log
from common.processing import ProcessingError, parse_message, process


def handler(event, context):
    failures = []
    parsed = []

    for record in event.get("Records", []):
        try:
            parsed.append((record["messageId"], parse_message(record["body"])))
        except ProcessingError as e:
            log("message_invalid", message_id=record["messageId"], error=str(e))
            failures.append({"itemIdentifier": record["messageId"]})

    if not parsed:
        return {"batchItemFailures": failures}

    parsed.sort(key=lambda item: item[1]["measured_at"])

    try:
        conn = db.get_conn()
        rows = []
        accepted_ids = []
        last_in_batch = {}
        for record_id, msg in parsed:
            sensor_id = msg["sensor_id"]
            try:
                if sensor_id in last_in_batch:
                    previous = last_in_batch[sensor_id]
                else:
                    previous = db.fetch_previous(conn, sensor_id, msg["measured_at"].replace(tzinfo=None))
                row = process(msg, previous)
            except ProcessingError as e:
                log("message_rejected", message_id=record_id, error=str(e))
                failures.append({"itemIdentifier": record_id})
                continue
            last_in_batch[sensor_id] = row["value"]
            rows.append(row)
            accepted_ids.append(record_id)

        inserted = db.insert_measurements(conn, rows) if rows else 0
    except Exception as e:
        log("batch_failed", error=repr(e), size=len(parsed))
        db.reset_conn()
        failed_ids = {f["itemIdentifier"] for f in failures}
        failures.extend(
            {"itemIdentifier": rid} for rid, _ in parsed if rid not in failed_ids
        )
        return {"batchItemFailures": failures}

    anomalies = sum(r["is_anomaly"] for r in rows)
    log(
        "batch_processed",
        received=len(event.get("Records", [])),
        stored=inserted,
        duplicates=len(rows) - inserted,
        anomalies=anomalies,
        failed=len(failures),
    )
    return {"batchItemFailures": failures}
