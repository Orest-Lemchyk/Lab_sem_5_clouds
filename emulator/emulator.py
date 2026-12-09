import logging
import os
import random
import signal
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import requests

MIN_INTERVAL_MS = 20
MAX_INTERVAL_MS = 100

log = logging.getLogger("emulator")


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class SensorConfig:
    sensor_id: str
    sensor_type: str
    unit: str
    interval_ms: int
    lat: float
    lon: float
    start: float
    walk: float
    low: float
    high: float
    spike: float


@dataclass(frozen=True)
class Config:
    api_url: str
    api_key: str
    sensors: tuple
    duration_sec: int
    anomaly_rate: float
    workers: int
    max_in_flight: int
    request_timeout: float
    log_interval: float


def _env_number(name, default, cast, minimum=None, maximum=None):
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = cast(raw)
    except ValueError:
        raise ConfigError(f"{name}={raw!r} is not a valid {cast.__name__}")
    if minimum is not None and value < minimum:
        raise ConfigError(f"{name}={value} must be >= {minimum}")
    if maximum is not None and value > maximum:
        raise ConfigError(f"{name}={value} must be <= {maximum}")
    return value


def load_env_file():
    here = Path(__file__).resolve().parent
    for candidate in (here / ".env", here.parent / ".env"):
        if not candidate.is_file():
            continue
        for raw in candidate.read_text(encoding="utf-8-sig").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and value:
                os.environ.setdefault(key, value)


def load_config():
    api_url = os.getenv("API_URL", "").strip().rstrip("/")
    api_key = os.getenv("API_KEY", "").strip()
    if not api_url:
        raise ConfigError("API_URL is required (for example https://xxxx.execute-api.eu-north-1.amazonaws.com)")
    if not api_key:
        raise ConfigError("API_KEY is required")
    if not api_url.startswith(("http://", "https://")):
        raise ConfigError("API_URL must start with http:// or https://")

    def interval(prefix, default):
        return _env_number(
            f"{prefix}_INTERVAL_MS", default, int, MIN_INTERVAL_MS, MAX_INTERVAL_MS
        )

    sensors = (
        SensorConfig(
            sensor_id=os.getenv("TEMPERATURE_SENSOR_ID", "temp-01"),
            sensor_type="temperature",
            unit="celsius",
            interval_ms=interval("TEMPERATURE", 50),
            lat=_env_number("TEMPERATURE_LAT", 50.4501, float, -90, 90),
            lon=_env_number("TEMPERATURE_LON", 30.5234, float, -180, 180),
            start=22.0, walk=0.15, low=15.0, high=30.0, spike=95.0,
        ),
        SensorConfig(
            sensor_id=os.getenv("HUMIDITY_SENSOR_ID", "hum-01"),
            sensor_type="humidity",
            unit="percent",
            interval_ms=interval("HUMIDITY", 70),
            lat=_env_number("HUMIDITY_LAT", 50.4547, float, -90, 90),
            lon=_env_number("HUMIDITY_LON", 30.5238, float, -180, 180),
            start=45.0, walk=0.4, low=30.0, high=70.0, spike=130.0,
        ),
        SensorConfig(
            sensor_id=os.getenv("LIGHT_SENSOR_ID", "light-01"),
            sensor_type="light",
            unit="lux",
            interval_ms=interval("LIGHT", 100),
            lat=_env_number("LIGHT_LAT", 50.4486, float, -90, 90),
            lon=_env_number("LIGHT_LON", 30.5190, float, -180, 180),
            start=400.0, walk=15.0, low=100.0, high=800.0, spike=-50.0,
        ),
    )

    return Config(
        api_url=api_url,
        api_key=api_key,
        sensors=sensors,
        duration_sec=_env_number("DURATION_SEC", 0, int, 0),
        anomaly_rate=_env_number("ANOMALY_RATE", 0.005, float, 0.0, 1.0),
        workers=_env_number("WORKERS", 16, int, 1, 256),
        max_in_flight=_env_number("MAX_IN_FLIGHT", 200, int, 1),
        request_timeout=_env_number("REQUEST_TIMEOUT_SEC", 5.0, float, 0.1),
        log_interval=_env_number("LOG_INTERVAL_SEC", 5.0, float, 0.5),
    )


class ValueGenerator:
    def __init__(self, sensor, anomaly_rate, rng=None):
        self.sensor = sensor
        self.anomaly_rate = anomaly_rate
        self.rng = rng or random.Random()
        self.current = sensor.start

    def next(self):
        s = self.sensor
        self.current += self.rng.uniform(-s.walk, s.walk)
        self.current = min(s.high, max(s.low, self.current))
        if self.rng.random() < self.anomaly_rate:
            return round(s.spike, 3)
        return round(self.current, 3)


def build_payload(sensor, value, now=None):
    now = now or datetime.now(timezone.utc)
    return {
        "sensor_id": sensor.sensor_id,
        "sensor_type": sensor.sensor_type,
        "value": value,
        "unit": sensor.unit,
        "location": {"lat": sensor.lat, "lon": sensor.lon},
        "measured_at": now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z",
    }


class Stats:
    def __init__(self, sensor_ids):
        self._lock = threading.Lock()
        self.sent = {s: 0 for s in sensor_ids}
        self.errors = {s: 0 for s in sensor_ids}
        self.dropped = {s: 0 for s in sensor_ids}
        self.last_error = None

    def ok(self, sensor_id):
        with self._lock:
            self.sent[sensor_id] += 1

    def error(self, sensor_id, reason):
        with self._lock:
            self.sent[sensor_id] += 1
            self.errors[sensor_id] += 1
            self.last_error = reason

    def drop(self, sensor_id):
        with self._lock:
            self.dropped[sensor_id] += 1

    def snapshot(self):
        with self._lock:
            return dict(self.sent), dict(self.errors), dict(self.dropped), self.last_error

    def summary(self):
        sent, errors, dropped, last_error = self.snapshot()
        parts = [f"{k}: sent={sent[k]} errors={errors[k]} dropped={dropped[k]}" for k in sent]
        line = f"TOTAL sent={sum(sent.values())} errors={sum(errors.values())} dropped={sum(dropped.values())} | " + " | ".join(parts)
        if last_error:
            line += f" | last_error={last_error}"
        return line


class Emulator:
    def __init__(self, config):
        self.config = config
        self.stop = threading.Event()
        self.stats = Stats([s.sensor_id for s in config.sensors])
        self._local = threading.local()
        self._slots = threading.BoundedSemaphore(config.max_in_flight)
        self._executor = ThreadPoolExecutor(max_workers=config.workers, thread_name_prefix="http")
        self._url = config.api_url + "/measurements"

    def _session(self):
        session = getattr(self._local, "session", None)
        if session is None:
            session = requests.Session()
            session.headers.update({"x-api-key": self.config.api_key, "content-type": "application/json"})
            self._local.session = session
        return session

    def _send(self, sensor_id, payload):
        try:
            response = self._session().post(self._url, json=payload, timeout=self.config.request_timeout)
            if response.status_code == 202:
                self.stats.ok(sensor_id)
            else:
                self.stats.error(sensor_id, f"HTTP {response.status_code}: {response.text[:200]}")
        except requests.RequestException as e:
            self.stats.error(sensor_id, f"{type(e).__name__}: {e}")
        finally:
            self._slots.release()

    def _run_sensor(self, sensor):
        generator = ValueGenerator(sensor, self.config.anomaly_rate)
        interval = sensor.interval_ms / 1000.0
        next_tick = time.monotonic()
        while not self.stop.is_set():
            payload = build_payload(sensor, generator.next())
            if self._slots.acquire(blocking=False):
                self._executor.submit(self._send, sensor.sensor_id, payload)
            else:
                self.stats.drop(sensor.sensor_id)
            next_tick += interval
            delay = next_tick - time.monotonic()
            if delay > 0:
                self.stop.wait(delay)
            elif delay < -1.0:
                next_tick = time.monotonic()

    def _report_loop(self):
        while not self.stop.wait(self.config.log_interval):
            log.info(self.stats.summary())

    def run(self):
        started = time.monotonic()
        log.info(
            "starting: url=%s sensors=%s duration=%s",
            self._url,
            ", ".join(f"{s.sensor_id}({s.sensor_type}) every {s.interval_ms} ms" for s in self.config.sensors),
            f"{self.config.duration_sec}s" if self.config.duration_sec else "until stopped",
        )
        threads = [
            threading.Thread(target=self._run_sensor, args=(s,), name=s.sensor_id, daemon=True)
            for s in self.config.sensors
        ]
        threads.append(threading.Thread(target=self._report_loop, name="report", daemon=True))
        for t in threads:
            t.start()

        deadline = started + self.config.duration_sec if self.config.duration_sec else None
        while not self.stop.is_set():
            if deadline and time.monotonic() >= deadline:
                log.info("duration reached, stopping")
                self.stop.set()
                break
            self.stop.wait(0.2)

        for t in threads:
            t.join(timeout=2)
        self._executor.shutdown(wait=True)
        log.info("stopped after %.1f s", time.monotonic() - started)
        log.info(self.stats.summary())
        return 0 if sum(self.stats.snapshot()[1].values()) == 0 else 1


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    load_env_file()
    try:
        config = load_config()
    except ConfigError as e:
        log.error("configuration error: %s", e)
        return 2

    emulator = Emulator(config)

    def handle_signal(signum, frame):
        log.info("signal %s received, stopping", signum)
        emulator.stop.set()

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)
    return emulator.run()


if __name__ == "__main__":
    sys.exit(main())
