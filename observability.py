import json
import logging
import sys
from datetime import datetime, timezone
from time import perf_counter
from uuid import uuid4

from flask import Response, g, request
from prometheus_client import (
    CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Histogram, ProcessCollector, generate_latest,
)


class JsonFormatter(logging.Formatter):
    def format(self, record):
        return json.dumps({
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname.lower(),
            "event": getattr(record, "event", "gunicorn"),
            **getattr(record, "fields", {}),
        }, separators=(",", ":"))


def event_logger(name, level):
    logger = logging.Logger(name, level.upper())
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    return logger


def log_event(logger, level, event, **fields):
    logger.log(level, event, extra={"event": event, "fields": fields})


def instrument(app, settings, runtime):
    registry = CollectorRegistry()
    ProcessCollector(registry=registry)
    labels = ("method", "route", "status")
    requests = Counter("http_requests_total", "HTTP requests", labels, registry=registry)
    latency = Histogram("http_request_duration_seconds", "HTTP request duration", labels, registry=registry)
    errors = Counter("http_request_errors_total", "HTTP responses with error status", labels, registry=registry)
    logger = event_logger("deploylab", settings.log_level)

    @app.before_request
    def identify_request():
        g.request_id = uuid4().hex
        g.request_start = perf_counter()

    @app.after_request
    def record_request(response):
        response.headers["X-Request-ID"] = g.request_id
        response.headers["Cache-Control"] = "no-store"
        route = request.url_rule.rule if request.url_rule else "unmatched"
        if route in {"/healthz", "/readyz", "/metrics"}:
            return response
        method = request.method if request.method in {"GET", "HEAD", "POST", "OPTIONS"} else "OTHER"
        status = response.status_code
        duration = perf_counter() - g.request_start
        requests.labels(method, route, status).inc()
        latency.labels(method, route, status).observe(duration)
        if status >= 400:
            errors.labels(method, route, status).inc()
        log_event(logger, logging.ERROR if status >= 500 else logging.INFO, "http_request",
                  requestId=g.request_id, method=method, route=route, status=status,
                  durationMs=round(duration * 1000, 3), hostname=runtime.hostname,
                  version=settings.version, gitSha=settings.git_sha)
        return response

    @app.get("/metrics")
    def metrics():
        return Response(generate_latest(registry), content_type=CONTENT_TYPE_LATEST)
