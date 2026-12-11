from flask import Blueprint, g, make_response, render_template, request


def core_routes(settings, runtime):
    routes = Blueprint("core", __name__)

    @routes.get("/")
    def index():
        accepted = request.accept_mimetypes
        if accepted["text/html"] > accepted["application/json"]:
            response = make_response(render_template("dashboard.html", experiments=settings.experiments),
                                     200 if runtime.ready else 503)
            response.headers["Content-Security-Policy"] = (
                "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
            )
        else:
            response = make_response(*ready())
        response.vary.add("Accept")
        return response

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
