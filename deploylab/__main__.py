import logging
from time import monotonic

from gunicorn.app.base import BaseApplication
from gunicorn.glogging import Logger
from gunicorn.workers.gthread import ThreadWorker

from . import create_app
from .config import Settings
from .observability import event_logger


_LIFECYCLE_EVENTS = {
    "Starting gunicorn %s": "server_starting",
    "Listening at: %s (%s)": "server_listening",
    "Using worker: %s": "worker_configured",
    "Booting worker with pid: %s": "worker_starting",
    "Handling signal: %s": "server_signal",
    "Worker exiting (pid: %s)": "worker_stopping",
    "Shutting down: %s": "server_stopped",
    "Connection in use: %s": "bind_conflict",
    "Can't connect to %s": "bind_failed",
}


def _describe_server_event(record):
    # Gunicorn diagnostics can contain raw request data. Format only known lifecycle messages.
    event = _LIFECYCLE_EVENTS.get(record.msg) if isinstance(record.msg, str) else None
    if event:
        record.event = event
        record.fields = {"message": record.getMessage()}
    return event is not None or record.levelno >= logging.WARNING


class Worker(ThreadWorker):
    def handle_exit(self, sig, frame):
        app = getattr(self, "wsgi", None)
        if app is not None:
            app.extensions["deploylab_runtime"].ready = False
        super().handle_exit(sig, frame)


class ServerLogger(Logger):
    def setup(self, cfg):
        self.error_log = event_logger("gunicorn.error", cfg.loglevel)
        self.error_log.addFilter(_describe_server_event)


class Server(BaseApplication):
    def __init__(self, settings):
        self.settings = settings
        self.started_at = monotonic()
        super().__init__()

    def load_config(self):
        self.cfg.set("bind", f"0.0.0.0:{self.settings.port}")
        self.cfg.set("workers", 1)
        self.cfg.set("worker_class", Worker)
        self.cfg.set("threads", 4)
        self.cfg.set("graceful_timeout", 10)
        self.cfg.set("loglevel", self.settings.log_level.lower())
        self.cfg.set("logger_class", ServerLogger)

    def load(self):
        return create_app(self.settings, started_at=self.started_at)


if __name__ == "__main__":
    Server(Settings.load()).run()
