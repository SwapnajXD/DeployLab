import json
from contextlib import contextmanager, suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from time import monotonic, sleep

from deploylab import create_app, runtime
from deploylab.config import Settings
from deploylab.runtime import Placement


@contextmanager
def metadata_server(monkeypatch, token_status=200, *, slow_body=False):
    requests = []
    token = "imds-test-token"
    document = json.dumps({"region": "ap-south-1", "availabilityZone": "ap-south-1a",
                           "instanceId": "i-0123456789abcdef0", "accountId": "private"}).encode()

    class MetadataHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_PUT(self):
            requests.append((self.command, self.path, self.headers.get("X-aws-ec2-metadata-token-ttl-seconds")))
            self.send_response(token_status)
            self.send_header("Content-Length", str(len(token)))
            self.send_header("Location", "/must-not-follow")
            self.end_headers()
            self.wfile.write(token.encode())

        def do_GET(self):
            requests.append((self.command, self.path, self.headers.get("X-aws-ec2-metadata-token")))
            self.send_response(200)
            self.send_header("Content-Length", str(len(document)))
            self.end_headers()
            with suppress(BrokenPipeError, ConnectionResetError):
                if slow_body:
                    for byte in document:
                        self.wfile.write(bytes([byte]))
                        sleep(0.02)
                else:
                    self.wfile.write(document)

    with ThreadingHTTPServer(("127.0.0.1", 0), MetadataHandler) as server:
        monkeypatch.setattr(runtime, "_IMDS_HOST", "127.0.0.1")
        monkeypatch.setattr(runtime, "_IMDS_PORT", server.server_port)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        try:
            yield requests
        finally:
            server.shutdown()
            thread.join()


def test_imds_v2_only(monkeypatch):
    with metadata_server(monkeypatch) as requests:
        assert runtime.discover_placement() == Placement("ap-south-1", "ap-south-1a", "i-0123456789abcdef0")
        assert requests == [("PUT", "/latest/api/token", "60"),
                            ("GET", "/latest/dynamic/instance-identity/document", "imds-test-token")]
    with metadata_server(monkeypatch, token_status=302) as requests:
        assert runtime.discover_placement() == Placement()
        assert requests == [("PUT", "/latest/api/token", "60")]


def test_imds_total_deadline_even_when_bytes_keep_arriving(monkeypatch):
    monkeypatch.setattr(runtime, "_IMDS_TIMEOUT", 0.2)
    with metadata_server(monkeypatch, slow_body=True) as requests:
        start = monotonic()
        assert runtime.discover_placement() == Placement()
        assert monotonic() - start < 0.8
        assert len(requests) == 2


def test_probes_and_runtime_use_one_background_discovery(monkeypatch):
    started, release = Event(), Event()
    calls = []

    def lookup():
        calls.append("lookup")
        started.set()
        release.wait(2)
        return Placement()

    monkeypatch.setattr(runtime, "discover_placement", lookup)
    client = create_app(Settings.load({})).test_client()
    try:
        assert started.wait(1)
        assert client.get("/healthz").status_code == 200
        assert client.get("/readyz").status_code == 200
        for _ in range(2):
            assert client.get("/api/runtime").json["availabilityZone"] is None
        assert calls == ["lookup"]
    finally:
        release.set()
