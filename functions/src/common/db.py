import os
import time

import pymysql

SCHEMA = """
CREATE TABLE IF NOT EXISTS measurements (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sensor_id VARCHAR(64) NOT NULL,
  sensor_type VARCHAR(16) NOT NULL,
  measured_at DATETIME(6) NOT NULL,
  `value` DOUBLE NOT NULL,
  unit VARCHAR(16) NOT NULL,
  raw_value DOUBLE NOT NULL,
  raw_unit VARCHAR(16) NOT NULL,
  lat DECIMAL(8,6) NOT NULL,
  lon DECIMAL(9,6) NOT NULL,
  delta DOUBLE NULL,
  is_anomaly TINYINT(1) NOT NULL DEFAULT 0,
  anomaly_reason VARCHAR(64) NULL,
  message_id CHAR(32) NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uq_sensor_time (sensor_id, measured_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

INSERT_SQL = """
INSERT INTO measurements
  (sensor_id, sensor_type, measured_at, `value`, unit, raw_value, raw_unit,
   lat, lon, delta, is_anomaly, anomaly_reason, message_id)
VALUES
  (%(sensor_id)s, %(sensor_type)s, %(measured_at)s, %(value)s, %(unit)s, %(raw_value)s, %(raw_unit)s,
   %(lat)s, %(lon)s, %(delta)s, %(is_anomaly)s, %(anomaly_reason)s, %(message_id)s)
ON DUPLICATE KEY UPDATE sensor_id = sensor_id
"""

_conn = None
_schema_ready = False


def _connect():
    return pymysql.connect(
        host=os.environ["DB_HOST"],
        port=int(os.getenv("DB_PORT", "3306")),
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        database=os.environ["DB_NAME"],
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=False,
        connect_timeout=5,
        read_timeout=10,
        write_timeout=10,
    )


def ensure_schema(conn):
    global _schema_ready
    if _schema_ready:
        return
    with conn.cursor() as cur:
        cur.execute(SCHEMA)
    conn.commit()
    _schema_ready = True


def get_conn():
    global _conn
    if _conn is not None:
        try:
            _conn.ping(reconnect=True)
            return _conn
        except Exception:
            reset_conn()
    last_error = None
    for attempt in range(3):
        try:
            _conn = _connect()
            ensure_schema(_conn)
            return _conn
        except pymysql.err.OperationalError as e:
            last_error = e
            reset_conn()
            time.sleep(1 + attempt)
    raise last_error


def reset_conn():
    global _conn
    if _conn is not None:
        try:
            _conn.close()
        except Exception:
            pass
    _conn = None


def fetch_previous(conn, sensor_id, measured_at):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT `value` FROM measurements WHERE sensor_id = %s AND measured_at < %s "
            "ORDER BY measured_at DESC LIMIT 1",
            (sensor_id, measured_at),
        )
        row = cur.fetchone()
    return row["value"] if row else None


def insert_measurements(conn, rows):
    inserted = 0
    with conn.cursor() as cur:
        for row in rows:
            cur.execute(INSERT_SQL, row)
            inserted += 1 if cur.rowcount == 1 else 0
    conn.commit()
    return inserted
