"""Tests for awspace deploy (live runnable App Spaces)."""

from __future__ import annotations

import io
import json
import urllib.request
from pathlib import Path

import pytest

from awspace.cli import main
from awspace.publisher import bundle_html_app, deploy_app_space


def test_bundle_html_app_inlines_css_and_js(tmp_path: Path) -> None:
    (tmp_path / "style.css").write_text("body { background: #07080b; }", encoding="utf-8")
    (tmp_path / "app.js").write_text("console.log('ready');", encoding="utf-8")
    (tmp_path / "index.html").write_text(
        '<!doctype html><html><head><link rel="stylesheet" href="./style.css"></head>'
        '<body><h1>Demo</h1><script src="./app.js"></script></body></html>',
        encoding="utf-8",
    )
    html, sha = bundle_html_app(tmp_path)
    assert "<style>" in html and "#07080b" in html
    assert "<script>" in html and "console.log('ready')" in html
    assert len(sha) == 64


def test_bundle_html_app_rejects_path_traversal(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text(
        '<html><script src="../secret.js"></script></html>',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="traversal"):
        bundle_html_app(tmp_path)


def test_bundle_html_app_enforces_size_cap(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("x" * (513 * 1024), encoding="utf-8")
    with pytest.raises(ValueError, match="exceeding"):
        bundle_html_app(tmp_path)


def test_deploy_a30_run_requires_https_url() -> None:
    with pytest.raises(ValueError, match="https://"):
        deploy_app_space(
            handle="david",
            slug="bad-demo",
            runtime="a30-run",
            deployed_url="javascript:alert(1)",
            dry_run=True,
        )


def test_cli_deploy_dry_run_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "index.html").write_text("<h1>Live</h1>", encoding="utf-8")
    rc = main([
        "deploy", str(tmp_path),
        "--handle", "david",
        "--slug", "zeal-demo",
        "--name", "Zeal Demo",
        "--tags", "llm,local",
        "--dry-run", "--json",
    ])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True
    assert out["dry_run"] is True
    assert out["endpoint"] == "https://spaces.aitherium.com/api/myspace/david/apps"
    assert out["payload"]["slug"] == "zeal-demo"
    assert out["payload"]["tags"] == ["llm", "local"]


def test_deploy_app_space_posts_with_bearer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "index.html").write_text("<h1>Hello</h1>", encoding="utf-8")
    captured: dict = {}

    class _FakeResp:
        status = 200

        def read(self) -> bytes:
            return json.dumps({"ok": True, "app_url": "/spaces/david/hello-app"}).encode("utf-8")

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *args: object) -> None:
            return None

    def _fake_urlopen(req: urllib.request.Request, timeout: int = 20) -> _FakeResp:
        captured["url"] = req.full_url
        captured["auth"] = req.get_header("Authorization")
        captured["body"] = json.loads(req.data.decode("utf-8")) if req.data else {}
        return _FakeResp()

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)
    res = deploy_app_space(
        tmp_path,
        handle="david",
        slug="hello-app",
        name="Hello App",
        token="tok-test-123",
    )
    assert res["ok"] is True
    assert captured["url"] == "https://spaces.aitherium.com/api/myspace/david/apps"
    assert captured["auth"] == "Bearer tok-test-123"
    assert captured["body"]["slug"] == "hello-app"
    assert "<h1>Hello</h1>" in captured["body"]["html"]
    _ = io.StringIO()
