import json
import os
import random
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from emulator import load_env_file

load_env_file()

API_KEY = os.getenv("MOCK_API_KEY") or os.getenv("API_KEY") or "dev-key"
FAIL_RATE = float(os.getenv("MOCK_FAIL_RATE", "0"))
PORT = int(os.getenv("MOCK_PORT", "8080"))
TYPES = {"temperature", "humidity", "light"}
REQUIRED = ("sensor_id", "sensor_type", "value", "unit", "location", "measured_at")

lock = threading.Lock()
counts = {"accepted": 0, "rejected": 0, "unauthorized": 0, "failed": 0}
per_sensor = {}


def problems(body):
    if not isinstance(body, dict):
        return ["body must be an object"]
    found = [f"{f} is required" for f in REQUIRED if f not in body]
    if body.get("sensor_type") not in TYPES:
        found.append("sensor_type is invalid")
    if not isinstance(body.get("value"), (int, float)) or isinstance(body.get("value"), bool):
        found.append("value must be a number")
    loc = body.get("location")
    if not isinstance(loc, dict) or "lat" not in loc or "lon" not in loc:
        found.append("location must contain lat and lon")
    return found


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _reply(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        length = int(self.headers.get("content-length") or 0)
        raw = self.rfile.read(length)
        if self.path != "/measurements":
            return self._reply(404, {"error": "not_found"})
        if self.headers.get("x-api-key") != API_KEY:
            with lock:
                counts["unauthorized"] += 1
            return self._reply(401, {"error": "unauthorized"})
        if random.random() < FAIL_RATE:
            with lock:
                counts["failed"] += 1
            return self._reply(503, {"error": "simulated_failure"})
        try:
            body = json.loads(raw)
        except json.JSONDecodeError:
            body = None
        found = problems(body)
        if found:
            with lock:
                counts["rejected"] += 1
            return self._reply(400, {"error": "validation_failed", "details": found})
        with lock:
            counts["accepted"] += 1
            per_sensor[body["sensor_id"]] = per_sensor.get(body["sensor_id"], 0) + 1
        self._reply(202, {"message_id": uuid.uuid4().hex})


def report():
    while True:
        time.sleep(5)
        with lock:
            print(f"[mock] {counts} per_sensor={per_sensor}", flush=True)


if __name__ == "__main__":
    threading.Thread(target=report, daemon=True).start()
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"mock receiver on http://0.0.0.0:{PORT}/measurements, api key '{API_KEY}'", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
