from flask import Blueprint, g


def core_routes(settings, runtime):
    routes = Blueprint("core", __name__)

    @routes.get("/")
    @routes.get("/readyz")
    def ready():
        if runtime.ready:
            return {"status": "ready"}, 200
        return {"status": "not-ready"}, 503

    @routes.get("/healthz")
    def live():
        return {"status": "ok"}

    @routes.get("/version")
    def version():
        return {
            "version": settings.version,
            "gitSha": settings.git_sha,
            "buildTime": settings.build_time,
            "environment": settings.environment,
            "hostname": runtime.hostname,
            "imageDigest": settings.image_digest,
        }

    @routes.get("/api/runtime")
    def identity():
        return {**runtime.snapshot(), "requestId": g.request_id}

    return routes
