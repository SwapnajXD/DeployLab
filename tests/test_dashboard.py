from deploylab import create_app
from deploylab.config import Settings
from deploylab.runtime import Runtime


def test_root_negotiates_html_without_changing_health_contract(monkeypatch):
    monkeypatch.setattr(Runtime, "start_discovery", lambda self: None)
    app = create_app(Settings.load({}))
    client = app.test_client()
    browser = {"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}
    for ready, status in ((True, 200), (False, 503)):
        app.extensions["deploylab_runtime"].ready = ready
        for accept in ({}, {"Accept": "*/*"}, {"Accept": "application/json,text/html;q=0.5"}):
            root = client.get("/", headers=accept)
            assert root.status_code == status
            assert root.json == {"status": "ready" if ready else "not-ready"}
            assert "Accept" in root.vary
        page = client.get("/", headers=browser)
        assert page.status_code == status
        assert page.mimetype == "text/html"
        assert "Accept" in page.vary
        assert page.headers["Cache-Control"] == "no-store"
        assert "script-src 'self'" in page.headers["Content-Security-Policy"]
        assert b"Infrastructure playground" in page.data
        assert b'data-experiments="disabled"' in page.data
        assert client.get("/readyz", headers=browser).is_json
        assert client.get("/healthz", headers=browser).status_code == 200


def test_dashboard_serves_local_assets_without_rendering_secrets(monkeypatch):
    monkeypatch.setattr(Runtime, "start_discovery", lambda self: None)
    token = "private-token-for-dashboard-test-only"
    app = create_app(Settings.load({"ENABLE_EXPERIMENTS": "true", "EXPERIMENT_TOKEN": token}))
    client = app.test_client()
    page = client.get("/", headers={"Accept": "text/html"})
    assert b'data-experiments="enabled"' in page.data
    assert b'id="experiment-inputs" disabled' in page.data
    for suffix in ("css", "js"):
        path = f"/static/dashboard.{suffix}"
        assert path.encode() in page.data
        asset = client.get(path)
        assert asset.status_code == 200
        assert token.encode() not in asset.data
    assert token.encode() not in page.data
