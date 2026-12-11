from os import environ
from time import monotonic

from flask import Flask
from werkzeug.exceptions import HTTPException

from .config import Settings
from .experiments import experiment_routes
from .observability import instrument
from .routes import core_routes
from .runtime import Runtime


def create_app(settings=None, *, started_at=None):
    if "PROMETHEUS_MULTIPROC_DIR" in environ or "prometheus_multiproc_dir" in environ:
        raise ValueError("DeployLab requires a single Gunicorn worker and an in-memory metrics registry")
    settings = settings if settings is not None else Settings.load()
    runtime = Runtime(settings, monotonic() if started_at is None else started_at)
    app = Flask(__name__, static_folder=None)
    app.config.update(PORT=settings.port)
    app.extensions["deploylab_runtime"] = runtime
    instrument(app, settings, runtime)
    app.register_blueprint(core_routes(settings, runtime))
    if settings.experiments:
        app.register_blueprint(experiment_routes(settings, runtime))

    @app.errorhandler(Exception)
    def handle_error(error):
        if isinstance(error, HTTPException):
            response = error.get_response()
            response.set_data(app.json.dumps({"error": error.name}))
            response.content_type = "application/json"
            return response
        return {"error": "Internal Server Error"}, 500

    runtime.start_discovery()
    runtime.ready = True
    return app
