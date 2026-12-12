import http.client
import json
import platform
import re
import socket
from contextlib import closing, suppress
from dataclasses import dataclass
from threading import Thread, Timer
from time import monotonic

from config import INSTANCE_ID, REGION, ZONE


_IMDS_HOST = "169.254.169.254"
_IMDS_PORT = 80
_IMDS_TIMEOUT = 0.5


@dataclass(frozen=True)
class Placement:
    region: str | None = None
    zone: str | None = None
    instance_id: str | None = None


def _interrupt(transport):
    with suppress(OSError):
        transport.shutdown(socket.SHUT_RDWR)


def _imds_request(method, path, headers, limit, deadline):
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError
    with closing(http.client.HTTPConnection(_IMDS_HOST, _IMDS_PORT, timeout=remaining)) as connection:
        connection.connect()
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError
        # A socket timeout alone resets on each read. Interrupt even a slow trickle.
        timer = Timer(remaining, _interrupt, args=(connection.sock,))
        timer.daemon = True
        timer.start()
        try:
            connection.request(method, path, headers=headers)
            with connection.getresponse() as response:
                if response.status != 200:
                    raise ValueError("IMDS rejected request")
                data = response.read(limit + 1)
                if len(data) > limit or monotonic() >= deadline:
                    raise ValueError("IMDS response exceeded limits")
                return data
        finally:
            timer.cancel()


def discover_placement():
    deadline = monotonic() + _IMDS_TIMEOUT
    try:
        token = _imds_request("PUT", "/latest/api/token", {
            "X-aws-ec2-metadata-token-ttl-seconds": "60",
        }, 2048, deadline).decode("ascii")
        if re.fullmatch(r"[!-~]{1,2048}", token) is None:
            return Placement()
        document = json.loads(_imds_request("GET", "/latest/dynamic/instance-identity/document", {
            "X-aws-ec2-metadata-token": token,
        }, 8192, deadline))
    except (OSError, ValueError, http.client.HTTPException, RecursionError):
        return Placement()
    if not isinstance(document, dict):
        return Placement()

    def field(name, pattern):
        value = document.get(name)
        return value if isinstance(value, str) and re.fullmatch(pattern, value) else None

    return Placement(field("region", REGION), field("availabilityZone", ZONE),
                     field("instanceId", INSTANCE_ID))


class Runtime:
    def __init__(self, settings, started_at):
        self.settings = settings
        self.started_at = started_at
        self.hostname = socket.gethostname() or None
        self.platform = platform.system() or None
        self.placement = Placement()
        self.ready = False

    def start_discovery(self):
        Thread(target=self._discover, name="imds-discovery", daemon=True).start()

    def _discover(self):
        self.placement = discover_placement()

    def snapshot(self):
        placement = self.placement
        settings = self.settings
        instance_id = settings.instance_id or placement.instance_id
        return {
            "hostname": self.hostname,
            "platform": self.platform,
            "instanceId": instance_id,
            "podName": settings.pod_name,
            "respondingInstance": instance_id or settings.pod_name or self.hostname,
            "uptimeSeconds": round(monotonic() - self.started_at, 3),
            "environment": settings.environment,
            "region": settings.region or placement.region,
            "availabilityZone": settings.availability_zone or placement.zone,
        }
