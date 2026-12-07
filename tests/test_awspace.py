"""Tests for awspace (frontmatter, XSS-safe markdown, org card, build, publish)."""

from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from awspace.builder import build_space, init_space, resolve_space_config
from awspace.cli import main
from awspace.frontmatter import extract_org_card, parse_frontmatter, render_markdown_safe
from awspace.publisher import pages_url_for, publish_space


def test_frontmatter_and_org_card_extraction():
    md = """---
title: The Aither World
tagline: An operating system for agents.
template: static
accentColor: "#00e5ff"
handle: aitherium
tags: [agents, local-first]
---

# The Aither World

![bricks](https://img.shields.io/badge/bricks-72-blue)

Every brick installs on its own, runs offline, and needs no account.
"""
    meta, body = parse_frontmatter(md)
    assert meta["title"] == "The Aither World"
    assert meta["tags"] == ["agents", "local-first"]

    card = extract_org_card(meta, body)
    assert card["title"] == "The Aither World"
    assert card["tagline"] == "An operating system for agents."
    assert card["template"] == "readme"  # HF sdk: static maps cleanly to readme
    assert card["accentColor"] == "#00e5ff"
    assert card["handle"] == "aitherium"
    assert len(card["badges"]) == 1
    assert card["badges"][0]["alt"] == "bricks"


def test_markdown_renderer_blocks_xss_and_javascript_urls():
    md = """# Hello <script>alert(1)</script>

Click [bad](javascript:alert(1)) or [good](https://aitherium.com).

```html
<img src=x onerror=alert(1)>
```
"""
    rendered = render_markdown_safe(md)
    assert "<script>" not in rendered
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in rendered
    assert "javascript:" not in rendered
    assert 'href="https://aitherium.com"' in rendered
    assert "&lt;img src=x onerror=alert(1)&gt;" in rendered


def test_init_preserves_existing_readme_and_builds_space_json(tmp_path: Path):
    existing = "# My Org\n\nBuilding sovereign tools.\n"
    (tmp_path / "README.md").write_text(existing, encoding="utf-8")

    init_res = init_space(tmp_path, template="readme")
    assert "README.md" not in init_res["created"]
    assert "aither.config.json" in init_res["created"]
    assert ".github/workflows/pages.yml" in init_res["created"]
    assert (tmp_path / "README.md").read_text(encoding="utf-8") == existing

    built = build_space(tmp_path)
    out = Path(built["out_dir"])
    for fname in ("index.html", "space.css", "space.js", "favicon.svg", "aither.config.json", "space.json", ".nojekyll"):
        assert (out / fname).is_file(), f"missing {fname}"

    envelope = json.loads((out / "space.json").read_text(encoding="utf-8"))
    assert envelope["v"] == 1
    assert envelope["signing_prefix"] == "aitherspace.v1."
    decoded = json.loads(base64.b64decode(envelope["payload"]).decode("utf-8"))
    assert decoded["v"] == 1
    assert decoded["config"]["blocks"][0]["type"] == "readme_card"
    assert decoded["config"]["blocks"][0]["config"]["title"] == "My Org"
    assert "Building sovereign tools." in decoded["config"]["blocks"][0]["config"]["markdown"]


def test_signed_space_json_verifies_with_p256_keypair(tmp_path: Path):
    from awspace.signing import derive_anon_handle, generate_keypair

    key_path, pubkey_b64 = generate_keypair(tmp_path / "space.key")
    handle = derive_anon_handle(pubkey_b64)
    assert handle.startswith("s-") and len(handle) == 18

    space_dir = tmp_path / "site-src"
    init_space(space_dir, template="readme", name="Signed Space", handle=handle)
    built = build_space(space_dir, key_path=key_path)
    assert built["signed"] is True
    assert built["pubkey"] == pubkey_b64

    envelope = json.loads((Path(built["out_dir"]) / "space.json").read_text(encoding="utf-8"))
    assert envelope["v"] == 1
    assert envelope["pubkey"] == pubkey_b64
    assert len(base64.b64decode(envelope["sig"], validate=True)) == 64
    assert len(base64.b64decode(envelope["pubkey"], validate=True)) == 65


def test_local_chat_workflow_downloads_release_tarball(tmp_path: Path):
    init_space(tmp_path, template="local-chat", name="Edge Chat", handle="edge")
    wf = (tmp_path / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    assert "Aitherium/space-template-local-chat/releases/latest/download/site.tar.gz" in wf
    cfg = resolve_space_config(tmp_path)["config"]
    assert cfg["template"] == "local-chat"
    assert cfg["endpoint"] == "http://127.0.0.1:8080/v1"


def test_pages_url_for_org_and_project_repos():
    assert pages_url_for("Aitherium/README") == (
        "https://aitherium.github.io/README/",
        "https://aitherium.github.io/README/space.json",
    )
    assert pages_url_for("Aitherium/aitherium.github.io") == (
        "https://aitherium.github.io/",
        "https://aitherium.github.io/space.json",
    )
    with pytest.raises(ValueError):
        pages_url_for("not-a-repo")


def test_publish_dry_run_and_cli_smoke(tmp_path: Path, capsys):
    init_space(tmp_path, template="readme", name="Aitherium", handle="aitherium")
    res = publish_space(tmp_path, repo="Aitherium/README", register=True, dry_run=True)
    assert res["dry_run"] is True
    assert res["site_url"] == "https://aitherium.github.io/README/"
    assert res["space_json_url"] == "https://aitherium.github.io/README/space.json"
    assert [s["step"] for s in res["steps"]] == ["build", "github_pages", "aitherspaces_register"]

    rc = main(["card", str(tmp_path), "--json"])
    assert rc == 0
    captured = json.loads(capsys.readouterr().out)
    assert captured["title"] == "Aitherium"
    assert captured["handle"] == "aitherium"
