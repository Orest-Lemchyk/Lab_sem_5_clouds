import json

import ingest
import history
import processor


class FakeSqs:
    def __init__(self, fail=False):
        self.sent = []
        self.fail = fail

    def send_message(self, **kwargs):
        if self.fail:
            raise RuntimeError("sqs down")
        self.sent.append(kwargs)
        return {"MessageId": "m-1"}


def http_event(body=None, key="test-key", **extra):
    event = {"headers": {"X-Api-Key": key} if key else {}, "body": json.dumps(body) if body is not None else None}
    event.update(extra)
    return event


def payload(**overrides):
    base = {
        "sensor_id": "temp-01",
        "sensor_type": "temperature",
        "value": 22.5,
        "unit": "celsius",
        "location": {"lat": 50.45, "lon": 30.52},
        "measured_at": "2026-12-09T10:00:00.000Z",
    }
    base.update(overrides)
    return base


def sqs_record(i, body):
    return {"messageId": f"rec-{i}", "body": body if isinstance(body, str) else json.dumps(body)}


def queue_body(**overrides):
    base = payload(**overrides)
    base["message_id"] = "b" * 32
    return base


def test_ingest_accepts_and_enqueues(monkeypatch):
    sqs = FakeSqs()
    monkeypatch.setattr(ingest, "_sqs", sqs)
    resp = ingest.handler(http_event(payload()), None)
    assert resp["statusCode"] == 202
    message_id = json.loads(resp["body"])["message_id"]
    assert len(sqs.sent) == 1
    queued = json.loads(sqs.sent[0]["MessageBody"])
    assert queued["message_id"] == message_id
    assert queued["measured_at"] == "2026-12-09T10:00:00.000000Z"
    assert sqs.sent[0]["MessageAttributes"]["sensor_type"]["StringValue"] == "temperature"


def test_ingest_rejects_missing_or_wrong_key(monkeypatch):
    sqs = FakeSqs()
    monkeypatch.setattr(ingest, "_sqs", sqs)
    assert ingest.handler(http_event(payload(), key=None), None)["statusCode"] == 401
    assert ingest.handler(http_event(payload(), key="wrong"), None)["statusCode"] == 401
    assert sqs.sent == []


def test_ingest_validation_error_returns_400_and_does_not_enqueue(monkeypatch):
    sqs = FakeSqs()
    monkeypatch.setattr(ingest, "_sqs", sqs)
    resp = ingest.handler(http_event(payload(sensor_type="pressure", value="x")), None)
    assert resp["statusCode"] == 400
    fields = {d["field"] for d in json.loads(resp["body"])["details"]}
    assert fields == {"sensor_type", "value"}
    assert sqs.sent == []


def test_ingest_bad_json_and_empty_body(monkeypatch):
    monkeypatch.setattr(ingest, "_sqs", FakeSqs())
    assert ingest.handler({"headers": {"x-api-key": "test-key"}, "body": "{oops"}, None)["statusCode"] == 400
    assert ingest.handler({"headers": {"x-api-key": "test-key"}}, None)["statusCode"] == 400


def test_ingest_queue_failure_returns_503(monkeypatch):
    monkeypatch.setattr(ingest, "_sqs", FakeSqs(fail=True))
    assert ingest.handler(http_event(payload()), None)["statusCode"] == 503


def test_processor_stores_and_is_idempotent(db_env):
    event = {"Records": [sqs_record(1, queue_body())]}
    assert processor.handler(event, None) == {"batchItemFailures": []}
    assert processor.handler(event, None) == {"batchItemFailures": []}
    conn = db_env.get_conn()
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM measurements")
        assert cur.fetchone()["n"] == 1
    conn.rollback()


def test_processor_duplicate_inside_one_batch(db_env):
    body = queue_body()
    event = {"Records": [sqs_record(1, body), sqs_record(2, body)]}
    assert processor.handler(event, None)["batchItemFailures"] == []
    conn = db_env.get_conn()
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM measurements")
        assert cur.fetchone()["n"] == 1
    conn.rollback()


def test_processor_computes_delta_and_anomaly(db_env):
    first = queue_body(measured_at="2026-12-09T10:00:00.000Z", value=20.0)
    second = queue_body(measured_at="2026-12-09T10:00:00.050Z", value=30.0)
    processor.handler({"Records": [sqs_record(1, first)]}, None)
    processor.handler({"Records": [sqs_record(2, second)]}, None)
    conn = db_env.get_conn()
    with conn.cursor() as cur:
        cur.execute("SELECT `value`, delta, is_anomaly, anomaly_reason FROM measurements ORDER BY measured_at")
        rows = cur.fetchall()
    conn.rollback()
    assert rows[0]["delta"] is None
    assert rows[1]["delta"] == 10.0
    assert rows[1]["anomaly_reason"] == "step_exceeded"


def test_processor_bad_message_does_not_block_good_ones(db_env):
    event = {
        "Records": [
            sqs_record(1, "{not json"),
            sqs_record(2, queue_body(sensor_type="humidity", unit="celsius", value=40.0)),
            sqs_record(3, queue_body()),
        ]
    }
    result = processor.handler(event, None)
    assert {f["itemIdentifier"] for f in result["batchItemFailures"]} == {"rec-1", "rec-2"}
    conn = db_env.get_conn()
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM measurements")
        assert cur.fetchone()["n"] == 1
    conn.rollback()


def test_processor_database_down_fails_whole_batch(monkeypatch):
    from common import db

    def boom():
        raise RuntimeError("db down")

    monkeypatch.setattr(db, "get_conn", boom)
    event = {"Records": [sqs_record(1, queue_body()), sqs_record(2, queue_body(measured_at="2026-12-09T10:00:01Z"))]}
    result = processor.handler(event, None)
    assert {f["itemIdentifier"] for f in result["batchItemFailures"]} == {"rec-1", "rec-2"}


def seed(db_env, count=5):
    records = [
        sqs_record(i, queue_body(measured_at=f"2026-12-09T10:00:0{i}.000Z", value=20.0 + i * 0.1))
        for i in range(count)
    ]
    processor.handler({"Records": records}, None)


def history_event(sensor_id="temp-01", query=None, key="test-key"):
    return {
        "headers": {"x-api-key": key},
        "routeKey": "GET /sensors/{sensor_id}/history",
        "pathParameters": {"sensor_id": sensor_id},
        "queryStringParameters": query,
    }


def test_history_reverse_chronological_and_limit(db_env):
    seed(db_env)
    resp = history.handler(history_event(query={"limit": "3"}), None)
    assert resp["statusCode"] == 200
    items = json.loads(resp["body"])
    assert [i["measured_at"] for i in items] == [
        "2026-12-09T10:00:04.000000Z",
        "2026-12-09T10:00:03.000000Z",
        "2026-12-09T10:00:02.000000Z",
    ]
    assert items[0]["unit"] == "celsius"
    assert items[0]["location"] == {"lat": 50.45, "lon": 30.52}


def test_history_time_range(db_env):
    seed(db_env)
    query = {"from": "2026-12-09T10:00:01Z", "to": "2026-12-09T10:00:03Z"}
    items = json.loads(history.handler(history_event(query=query), None)["body"])
    assert [i["measured_at"][17:19] for i in items] == ["03", "02", "01"]


def test_history_unknown_sensor_is_empty_array(db_env):
    assert json.loads(history.handler(history_event("nope"), None)["body"]) == []


def test_history_validation_and_auth():
    bad = history.handler(history_event(query={"from": "x", "limit": "0"}), None)
    assert bad["statusCode"] == 400
    assert {d["field"] for d in json.loads(bad["body"])["details"]} == {"from", "limit"}
    reversed_range = history.handler(
        history_event(query={"from": "2026-12-10T00:00:00Z", "to": "2026-12-09T00:00:00Z"}), None
    )
    assert reversed_range["statusCode"] == 400
    assert history.handler(history_event(key="bad"), None)["statusCode"] == 401


def test_stats(db_env):
    seed(db_env)
    resp = history.handler({"headers": {"x-api-key": "test-key"}, "routeKey": "GET /stats"}, None)
    stats = json.loads(resp["body"])
    assert stats[0]["sensor_id"] == "temp-01" and stats[0]["count"] == 5


def test_insert_counts_only_new_rows(db_env):
    from common.processing import parse_message, process

    row = process(parse_message(json.dumps(queue_body())), None)
    conn = db_env.get_conn()
    assert db_env.insert_measurements(conn, [row]) == 1
    assert db_env.insert_measurements(conn, [row]) == 0
