import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from os import environ


REGION = r"[a-z]{2}(?:-[a-z0-9]+)+-\d+"
ZONE = rf"{REGION}(?:[a-z]|-[a-z0-9-]+)"
INSTANCE_ID = r"i-(?:[a-f0-9]{8}|[a-f0-9]{17})"
NAME = r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,127}"
TOKEN = r"[A-Za-z0-9._~+/=-]{32,256}"


def optional_value(env, name, pattern):
    value = env.get(name) or None
    if value is not None and re.fullmatch(pattern, value) is None:
        raise ValueError(f"Invalid {name}")
    return value


@dataclass(frozen=True)
class Settings:
    port: int
    environment: str | None
    log_level: str
    region: str | None
    availability_zone: str | None
    pod_name: str | None
    version: str | None
    git_sha: str | None
    build_time: str | None
    image_digest: str | None
    experiments: bool
    experiment_token: str = field(repr=False)
    instance_id: str | None = None

    @classmethod
    def load(cls, env=None):
        env = environ if env is None else env
        port = optional_value(env, "PORT", r"[0-9]{1,5}")
        port = int(port) if port else 80
        if not 1 <= port <= 65535:
            raise ValueError("Invalid PORT")
        build_time = optional_value(env, "BUILD_TIME", r"[0-9:T.+Z-]{1,40}")
        if build_time:
            try:
                utc = datetime.fromisoformat(build_time.replace("Z", "+00:00")).utcoffset()
            except ValueError:
                utc = None
            if utc != timedelta(0):
                raise ValueError("BUILD_TIME must be an ISO 8601 UTC timestamp")
        log_level = env.get("LOG_LEVEL", "info").upper()
        if log_level == "WARN":
            log_level = "WARNING"
        if log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("Invalid LOG_LEVEL")
        enabled = env.get("ENABLE_EXPERIMENTS", "false").lower()
        if enabled not in {"true", "false"}:
            raise ValueError("Invalid ENABLE_EXPERIMENTS")
        token = ""
        if enabled == "true":
            token = optional_value(env, "EXPERIMENT_TOKEN", TOKEN)
            if not token:
                raise ValueError("ENABLE_EXPERIMENTS requires EXPERIMENT_TOKEN")
        instance_id = (env.get("EC2_INSTANCE_ID") or "").strip(" \t")
        return cls(
            port=port,
            environment=optional_value(env, "APP_ENV", NAME),
            log_level=log_level,
            region=optional_value(env, "AWS_REGION", REGION),
            availability_zone=optional_value(env, "AVAILABILITY_ZONE", ZONE),
            pod_name=optional_value(env, "POD_NAME", NAME),
            version=optional_value(env, "APP_VERSION", NAME),
            git_sha=optional_value(env, "GIT_SHA", r"[0-9a-f]{40}"),
            build_time=build_time,
            image_digest=optional_value(env, "IMAGE_DIGEST", r"sha256:[0-9a-f]{64}"),
            experiments=enabled == "true",
            experiment_token=token,
            instance_id=instance_id if re.fullmatch(INSTANCE_ID, instance_id) else None,
        )
