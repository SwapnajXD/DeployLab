import json
import os
import platform
import socket
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic, sleep
from urllib.error import URLError
from urllib.request import Request, urlopen
from uuid import UUID

import pytest
from prometheus_client.parser import text_string_to_metric_families

import experiments
from config import Settings
from deploylab import create_app
from runtime import Placement, Runtime


TOKEN = "test-token-for-deploylab-experiments"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture(autouse=True)
def avoid_live_metadata(monkeypatch):
    monkeypatch.setattr(Runtime, "start_discovery", lambda self: None)


def make_app(**env):
    return create_app(Settings.load(env))


def enabled_app(**env):
    return make_app(ENABLE_EXPERIMENTS="true", EXPERIMENT_TOKEN=TOKEN, **env)


def test_port_release_and_probes():
    assert Settings.load({}).port == 80
    with pytest.raises(ValueError, match="PORT"):
        Settings.load({"PORT": "65536"})
    app = make_app(PORT="3000", APP_ENV="dev", APP_VERSION="v1.2.3", GIT_SHA="a" * 40,
                   BUILD_TIME="2026-12-11T12:30:00Z", IMAGE_DIGEST="sha256:" + "b" * 64)
    client = app.test_client()
    assert app.config["PORT"] == 3000
    assert client.get("/version").json == {
        "version": "v1.2.3", "gitSha": "a" * 40, "buildTime": "2026-12-11T12:30:00Z",
        "environment": "dev", "hostname": socket.gethostname(), "imageDigest": "sha256:" + "b" * 64,
    }
    assert [client.get(path).status_code for path in ("/", "/readyz", "/healthz")] == [200, 200, 200]
    app.extensions["deploylab_runtime"].ready = False
    assert [client.get(path).status_code for path in ("/", "/readyz", "/healthz")] == [503, 503, 200]


def test_runtime_identity_and_fallback(monkeypatch):
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "never-expose-me")
    app = make_app(POD_NAME="deploylab-f8c", AWS_REGION="ap-south-1")
    client = app.test_client()
    first = client.get("/api/runtime", headers={"X-Request-ID": "client-supplied"})
    assert first.json == {
        "hostname": socket.gethostname(), "platform": platform.system(), "instanceId": None,
        "podName": "deploylab-f8c", "respondingInstance": "deploylab-f8c", "requestId": first.headers["X-Request-ID"],
        "uptimeSeconds": first.json["uptimeSeconds"], "environment": None,
        "region": "ap-south-1", "availabilityZone": None,
    }
    assert UUID(first.json["requestId"]).version == 4
    assert first.headers["Cache-Control"] == "no-store"
    assert first.json["uptimeSeconds"] >= 0
    app.extensions["deploylab_runtime"].placement = Placement("us-east-1", "us-east-1a", "i-0123456789abcdef0")
    second = client.get("/api/runtime")
    assert second.json["requestId"] != first.json["requestId"]
    assert second.json["respondingInstance"] == "i-0123456789abcdef0"
    assert second.json["region"] == "ap-south-1"
    assert second.json["availabilityZone"] == "us-east-1a"
    assert second.json["uptimeSeconds"] >= first.json["uptimeSeconds"]
    assert make_app().test_client().get("/api/runtime").json["respondingInstance"] == socket.gethostname()


@pytest.mark.parametrize(("configured", "expected"), [
    ("i-0123456789abcdef0", "i-0123456789abcdef0"),
    (" \ti-0123abcd\t ", "i-0123abcd"),
    (None, None),
    ("", None),
    ("i-0123abc", None),
    ("i-0123ABCD", None),
    ("i-0123abcd\n", None),
])
def test_ec2_instance_identity_override(configured, expected):
    env = {} if configured is None else {"EC2_INSTANCE_ID": configured}
    app = make_app(POD_NAME="deploylab-f8c", **env)
    client = app.test_client()
    assert client.get("/readyz").status_code == 200
    identity = client.get("/api/runtime").json
    assert identity["instanceId"] == expected
    assert identity["respondingInstance"] == (expected or "deploylab-f8c")

    discovered_id = "i-76543210"
    app.extensions["deploylab_runtime"].placement = Placement("us-east-1", "us-east-1a", discovered_id)
    identity = client.get("/api/runtime").json
    assert identity["instanceId"] == identity["respondingInstance"] == (expected or discovered_id)
    assert (identity["region"], identity["availabilityZone"]) == ("us-east-1", "us-east-1a")


def test_metrics_and_json_logs(capsys):
    client = make_app().test_client()
    response = client.get("/api/runtime?secret=private-query", headers=AUTH)
    client.open("/private-user-path", method="PRIVATE-METHOD")
    client.get("/healthz")
    client.get("/readyz")
    metrics = client.get("/metrics")
    samples = {sample.name: sample for family in text_string_to_metric_families(metrics.text)
               for sample in family.samples}
    assert samples["http_requests_total"].labels == {"method": "OTHER", "route": "unmatched", "status": "404"}
    assert samples["http_request_errors_total"].value == 1
    assert "http_request_duration_seconds_bucket" in samples
    assert "process_cpu_seconds_total" in samples
    assert all(value not in metrics.text for value in ("/healthz", "/readyz", "/metrics", "private-user-path"))
    stdout = capsys.readouterr().out
    records = [json.loads(line) for line in stdout.splitlines()]
    assert records[0]["event"] == "http_request"
    assert records[0]["requestId"] == response.headers["X-Request-ID"]
    assert all(value not in stdout for value in (TOKEN, "private-query", "private-user-path", "PRIVATE-METHOD"))


def test_experiments_disabled_or_unauthenticated():
    for endpoint in ("cpu", "logs"):
        path = f"/api/experiments/{endpoint}"
        assert make_app().test_client().post(path, headers=AUTH).status_code == 404
        client = enabled_app().test_client()
        assert client.post(path).status_code == 401
        assert client.post(path, headers={"Authorization": "Bearer wrong"}).status_code == 401
    with pytest.raises(ValueError, match="EXPERIMENT_TOKEN"):
        make_app(ENABLE_EXPERIMENTS="true")


def test_experiment_bounds_and_cooldown(monkeypatch, capsys):
    clock = [100]
    monkeypatch.setattr(experiments, "monotonic", lambda: clock[0])
    client = enabled_app(LOG_LEVEL="warning").test_client()
    logs = "/api/experiments/logs"
    cpu = "/api/experiments/cpu"
    for body in ({"durationMs": 1001}, {"durationMs": True}, {"durationMs": 0}, {"durationMs": 1, "extra": 1}):
        assert client.post(cpu, json=body, headers=AUTH).status_code == 400
    assert client.post(logs, json={"count": 11}, headers=AUTH).status_code == 400
    assert client.post(logs, data="{}", headers=AUTH).status_code == 415
    oversized = '{"count": 1}' + " " * 1024
    assert client.post(logs, data=oversized, content_type="application/json", headers=AUTH).status_code == 413
    response = client.post(logs, data=oversized, content_type="application/json", headers=AUTH,
                           environ_overrides={"CONTENT_LENGTH": "", "wsgi.input_terminated": True})
    assert response.status_code == 413
    response = client.post(logs, json={"count": 10}, headers=AUTH)
    assert response.json == {"records": 10}
    assert client.post(cpu, json={"durationMs": 1}, headers=AUTH).status_code == 429
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [record["sequence"] for record in records] == list(range(1, 11))
    assert all(record["event"] == "test_log" and record["requestId"] == response.headers["X-Request-ID"]
               for record in records)
    clock[0] += 5
    assert client.post(logs, json={"count": 1}, headers=AUTH).status_code == 200


def test_experiment_concurrency_and_probe_responsiveness(monkeypatch):
    clock = [100]
    started, finish = Event(), Event()
    monkeypatch.setattr(experiments, "monotonic", lambda: clock[0])

    def hold_job(*args):
        started.set()
        return finish.wait(2)

    monkeypatch.setattr(experiments, "run_cpu", hold_job)
    app = enabled_app()
    with ThreadPoolExecutor(1) as executor:
        active = executor.submit(app.test_client().post, "/api/experiments/cpu", json={"durationMs": 5}, headers=AUTH)
        try:
            assert started.wait(1)
            clock[0] += 5
            client = app.test_client()
            assert client.get("/readyz").status_code == 200
            assert client.post("/api/experiments/logs", json={"count": 1}, headers=AUTH).status_code == 429
        finally:
            finish.set()
        assert active.result().status_code == 200


def test_cpu_job_wall_timeout(monkeypatch):
    monkeypatch.setattr(experiments, "_CPU_PROGRAM", "from time import sleep; sleep(10)")
    monkeypatch.setattr(experiments, "_WALL_LIMIT", 0.15)
    start = monotonic()
    response = enabled_app().test_client().post("/api/experiments/cpu", json={"durationMs": 5}, headers=AUTH)
    assert response.status_code == 503
    assert monotonic() - start < 1


def test_gunicorn_entry_point(tmp_path):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    script = ("import runpy; import runtime; "
              "runtime.discover_placement = runtime.Placement; "
              "runpy.run_module('deploylab', run_name='__main__')")
    env = {**os.environ, "PORT": str(port), "LOG_LEVEL": "info", "ENABLE_EXPERIMENTS": "true",
           "EXPERIMENT_TOKEN": TOKEN, "WEB_CONCURRENCY": "3"}
    base = f"http://127.0.0.1:{port}"
    with (tmp_path / "stdout.jsonl").open("w+") as stdout:
        with subprocess.Popen([sys.executable, "-B", "-c", script], env=env, stdout=stdout) as server:
            try:
                deadline = monotonic() + 5
                while True:
                    try:
                        with urlopen(base + "/readyz", timeout=1) as response:
                            assert response.status == 200
                            break
                    except URLError:
                        assert server.poll() is None and monotonic() < deadline
                        sleep(0.03)
                for _ in range(3):
                    with urlopen(base + "/api/runtime", timeout=1) as response:
                        assert response.status == 200
                with urlopen(base + "/metrics", timeout=1) as response:
                    assert b'http_requests_total{method="GET",route="/api/runtime",status="200"} 3.0' in response.read()
                cpu = Request(base + "/api/experiments/cpu", data=b'{"durationMs":5}',
                              headers={**AUTH, "Content-Type": "application/json"})
                with urlopen(cpu, timeout=3) as response:
                    assert json.load(response) == {"status": "complete"}
            finally:
                server.terminate()
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()
                    raise
            assert server.returncode == 0
        stdout.seek(0)
        assert all(json.loads(line)["timestamp"] for line in stdout)
