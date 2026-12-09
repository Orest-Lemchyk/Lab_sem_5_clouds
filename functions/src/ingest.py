import json
import os
import uuid
from datetime import datetime, timezone

import boto3

from common.http import BadRequest, authorized, json_response, read_json_body
from common.log import log
from common.validation import format_utc, validate_measurement

_sqs = None


def get_sqs():
    global _sqs
    if _sqs is None:
        _sqs = boto3.client("sqs")
    return _sqs


def handler(event, context):
    if not authorized(event):
        log("ingest_unauthorized")
        return json_response(401, {"error": "unauthorized", "message": "missing or invalid x-api-key"})

    try:
        payload = read_json_body(event)
    except BadRequest as e:
        return json_response(e.status, {"error": "bad_request", "message": str(e)})

    clean, errors = validate_measurement(payload)
    if errors:
        log("ingest_rejected", errors=errors)
        return json_response(400, {"error": "validation_failed", "details": errors})

    message_id = uuid.uuid4().hex
    body = {
        "message_id": message_id,
        "received_at": format_utc(datetime.now(timezone.utc)),
        "sensor_id": clean["sensor_id"],
        "sensor_type": clean["sensor_type"],
        "value": clean["value"],
        "unit": clean["unit"],
        "location": clean["location"],
        "measured_at": format_utc(clean["measured_at"]),
    }

    try:
        get_sqs().send_message(
            QueueUrl=os.environ["QUEUE_URL"],
            MessageBody=json.dumps(body, ensure_ascii=False),
            MessageAttributes={"sensor_type": {"DataType": "String", "StringValue": clean["sensor_type"]}},
        )
    except Exception as e:
        log("ingest_queue_error", error=repr(e))
        return json_response(503, {"error": "queue_unavailable", "message": "could not enqueue the message"})

    return json_response(202, {"message_id": message_id})
