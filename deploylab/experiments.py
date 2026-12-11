import hmac
import logging
import subprocess
import sys
from threading import Lock
from time import monotonic

from flask import Blueprint, abort, g, request

from .observability import event_logger, log_event


_COOLDOWN = 5
_WALL_LIMIT = 2
_BODY_LIMIT = 1024
_CPU_PROGRAM = """
import resource
import sys
from time import process_time

resource.setrlimit(resource.RLIMIT_CPU, (1, 1))
deadline = min(0.99, process_time() + int(sys.argv[1]) / 1000)
while process_time() < deadline:
    pass
"""


class Admission:
    def __init__(self):
        self.lock = Lock()
        self.next_start = 0
        self.active = False

    def acquire(self):
        with self.lock:
            now = monotonic()
            if self.active or now < self.next_start:
                return False
            self.active = True
            self.next_start = now + _COOLDOWN
            return True

    def release(self):
        with self.lock:
            self.active = False


def run_cpu(duration_ms, runtime):
    deadline = monotonic() + _WALL_LIMIT
    with subprocess.Popen(
        [sys.executable, "-I", "-c", _CPU_PROGRAM, str(duration_ms)],
        env={}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    ) as process:
        try:
            while runtime.ready and (remaining := deadline - monotonic()) > 0:
                try:
                    return process.wait(timeout=min(remaining, 0.05)) == 0
                except subprocess.TimeoutExpired:
                    continue
            return False
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()


def experiment_routes(settings, runtime):
    routes = Blueprint("experiments", __name__, url_prefix="/api/experiments")
    admission = Admission()
    logger = event_logger("deploylab.experiments", "INFO")
    expected_auth = f"Bearer {settings.experiment_token}".encode()

    @routes.before_request
    def authenticate():
        authorization = request.headers.get("Authorization", "").encode()
        if not hmac.compare_digest(authorization, expected_auth):
            return {"error": "unauthorized"}, 401, {"WWW-Authenticate": "Bearer"}
        if not runtime.ready:
            abort(503)

    def admit(field, maximum):
        if not request.is_json:
            abort(415)
        # Read one extra byte to detect oversized chunked bodies without Content-Length.
        request.max_content_length = _BODY_LIMIT + 1
        if len(request.get_data()) > _BODY_LIMIT:
            abort(413)
        body = request.get_json()
        if not isinstance(body, dict) or set(body) != {field}:
            abort(400)
        value = body[field]
        if type(value) is not int or not 1 <= value <= maximum:
            abort(400)
        if not admission.acquire():
            abort(429)
        return value

    @routes.post("/cpu")
    def cpu():
        duration = admit("durationMs", 1000)
        try:
            if not run_cpu(duration, runtime):
                return {"status": "interrupted"}, 503
            return {"status": "complete"}
        finally:
            admission.release()

    @routes.post("/logs")
    def test_logs():
        count = admit("count", 10)
        try:
            for sequence in range(1, count + 1):
                log_event(logger, logging.INFO, "test_log", sequence=sequence,
                          requestId=g.request_id, hostname=runtime.hostname,
                          version=settings.version, gitSha=settings.git_sha)
            return {"records": count}
        finally:
            admission.release()

    return routes
