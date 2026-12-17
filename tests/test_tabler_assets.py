"""The NAS image must serve the pinned UI kit without a network dependency."""
from pathlib import Path

from fastapi.testclient import TestClient

from web_app import app


def test_tabler_assets_are_local_and_licensed():
    root = Path(__file__).resolve().parents[1]
    html = (root / "static/index.html").read_text(encoding="utf-8")
    assert "/static/vendor/tabler/tabler.min.css?v=1.8.1" in html
    assert "/static/vendor/tabler/tabler.min.js?v=1.8.1" in html
    assert "cdn.jsdelivr.net" not in html
    vendor = root / "static/vendor/tabler"
    assert "MIT" in (vendor / "LICENSE-core").read_text(encoding="utf-8")
    assert "MIT" in (vendor / "LICENSE-icons").read_text(encoding="utf-8")
    assert "static/" not in (root / ".dockerignore").read_text(encoding="utf-8")
    client = TestClient(app)
    for path in ("tabler.min.css", "tabler.min.js", "icons/chart-bar.svg"):
        response = client.get(f"/static/vendor/tabler/{path}")
        assert response.status_code == 200 and response.content
