import base64
import hmac
import json
import os

MAX_BODY_BYTES = 8192


class BadRequest(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def json_response(status, body):
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(body, ensure_ascii=False, default=str),
    }


def get_header(event, name):
    headers = event.get("headers") or {}
    for key, value in headers.items():
        if key.lower() == name:
            return value
    return ""


def authorized(event):
    expected = os.environ.get("API_KEY", "")
    given = get_header(event, "x-api-key")
    if not expected or not given:
        return False
    return hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8"))


def read_json_body(event):
    raw = event.get("body")
    if raw is None or raw == "":
        raise BadRequest("request body is empty")
    if event.get("isBase64Encoded"):
        try:
            raw = base64.b64decode(raw).decode("utf-8")
        except Exception:
            raise BadRequest("body is not valid base64 UTF-8")
    if len(raw.encode("utf-8")) > MAX_BODY_BYTES:
        raise BadRequest("body is too large", status=413)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        raise BadRequest("body is not valid JSON")
