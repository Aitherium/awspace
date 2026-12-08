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


def test_tier2_and_tier3_constellation_and_managed_agents(tmp_path: Path):
    md = """---
title: Aitherium
tagline: Sovereign agent platform.
audience: business
handle: aitherium
workspace_id: ws_aitherium
town_parcel: aitherium
openaw_project: openaw
aionyn_feed: true
relay_channels: ["#space-aitherium"]
shadowbroker_topics: [agents, osint]
managed_agents:
  - slug: support-concierge
    access: public
    handoff_relay: "#space-aitherium"
experiences:
  - slug: darkmatter-stage
    kind: world_space
  - slug: live-research
    kind: app_showcase
---

# Aitherium

Full constellation + managed agents.
"""
    (tmp_path / "README.md").write_text(md, encoding="utf-8")
    built = build_space(tmp_path, sign=False)
    env = json.loads((Path(built["out_dir"]) / "space.json").read_text(encoding="utf-8"))
    blocks = env["config"]["blocks"]
    types = [b["type"] for b in blocks]
    assert types == ["readme_card", "relay_presence", "profile_agent", "app_showcase", "world_space"]
    constellation = blocks[0]["config"]["constellation"]
    assert constellation["audience"] == "business"
    assert constellation["workspace_id"] == "ws_aitherium"
    assert constellation["town_parcel"] == "aitherium"
    assert constellation["openaw_project"] == "openaw"
    assert constellation["aionyn_feed"] is True
    assert constellation["shadowbroker_topics"] == ["agents", "osint"]
    assert blocks[2]["config"]["agent_slug"] == "support-concierge"
    assert blocks[2]["config"]["workspace_id"] == "ws_aitherium"


def test_tier3_cross_verify_and_workspace_ownership_guard(tmp_path: Path):
    import sys

    aitheros_root = Path(__file__).resolve().parents[3]
    if not (aitheros_root / "lib" / "social" / "space_doc.py").exists():
        pytest.skip("monorepo lib.social not present in standalone install")
    if str(aitheros_root) not in sys.path:
        sys.path.insert(0, str(aitheros_root))

    from awspace.signing import derive_anon_handle, generate_keypair
    from lib.social import space_doc
    from lib.social.MySpaceManager import strip_unauthorized_workspace_blocks

    kp, pub = generate_keypair(tmp_path / "space.key")
    h = derive_anon_handle(pub)
    src = tmp_path / "site"
    src.mkdir()
    (src / "README.md").write_text(
        f"---\ntitle: Aitherium\naudience: business\nhandle: {h}\nworkspace_id: ws_aitherium\n"
        'relay_channels: ["#space-aitherium"]\nmanaged_agents:\n  - slug: concierge\n'
        "experiences:\n  - slug: stage\n    kind: world_space\n  - slug: apps\n    kind: app_showcase\n---\n# Aitherium\n",
        encoding="utf-8",
    )
    built = build_space(src, key_path=kp)
    raw = (Path(built["out_dir"]) / "space.json").read_bytes()
    ok, doc, status = space_doc.verify_space_doc(raw, expect_handle=h, expect_pubkey_b64=pub, min_issued_at=0)
    assert ok and status == "ok"

    kept = strip_unauthorized_workspace_blocks(doc["config"], {"ws_aitherium"})
    stripped = strip_unauthorized_workspace_blocks(doc["config"], set())
    assert len(kept["blocks"]) == 5
    assert [b["type"] for b in stripped["blocks"]] == ["readme_card", "relay_presence"]


def test_academy_edu_and_core_gov_audience_lanes(tmp_path: Path):
    edu_dir = tmp_path / "edu"
    edu_dir.mkdir()
    (edu_dir / "README.md").write_text(
        "---\ntitle: Physics 101\naudience: edu\nacademy_id: ac_stem\nclassroom_id: cls_phys101\n---\n# Physics 101\n",
        encoding="utf-8",
    )
    edu_built = build_space(edu_dir, sign=False)
    edu_env = json.loads((Path(edu_built["out_dir"]) / "space.json").read_text(encoding="utf-8"))
    edu_const = edu_env["config"]["blocks"][0]["config"]["constellation"]
    assert edu_const["audience"] == "edu"
    assert edu_const["academy_id"] == "ac_stem"
    assert edu_const["classroom_id"] == "cls_phys101"

    gov_dir = tmp_path / "gov"
    gov_dir.mkdir()
    (gov_dir / "README.md").write_text(
        "---\ntitle: City Open Portal\naudience: gov\nenclave_id: core_muni_01\n---\n# City Open Portal\n",
        encoding="utf-8",
    )
    gov_built = build_space(gov_dir, sign=False)
    gov_env = json.loads((Path(gov_built["out_dir"]) / "space.json").read_text(encoding="utf-8"))
    gov_const = gov_env["config"]["blocks"][0]["config"]["constellation"]
    assert gov_const["audience"] == "gov"
    assert gov_const["enclave_id"] == "core_muni_01"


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


def test_publish_space_defaults_to_api_aitherium_com(tmp_path: Path):
    from awspace.cli import build_parser

    init_space(tmp_path, template="readme", name="Aitherium", handle="aitherium")
    res = publish_space(tmp_path, repo="Aitherium/README", register=True, dry_run=True)
    reg = [s for s in res["steps"] if s["step"] == "aitherspaces_register"][0]
    assert reg["endpoint"] == "https://api.aitherium.com/api/myspace/origin"
    args = build_parser().parse_args(["publish", "--repo", "Aitherium/README"])
    assert args.api == "https://api.aitherium.com"


def test_signed_and_unsigned_envelopes_share_signing_prefix_and_readme_card_metadata(tmp_path: Path):
    from awspace.signing import derive_anon_handle, generate_keypair

    kp, pub = generate_keypair(tmp_path / "space.key")
    handle = derive_anon_handle(pub)
    src = tmp_path / "site"
    src.mkdir()
    (src / "README.md").write_text(
        f"---\ntitle: Constellation Node\ntagline: Sovereign card.\n"
        f"audience: developer\nhandle: {handle}\n"
        f'relay_channels: ["space-node", "#space-node", "commons"]\n'
        f"shadowbroker_topics: [AI, Cyber]\n---\n\n"
        f"# Constellation Node\n\nPlain summary paragraph for indexers.\n",
        encoding="utf-8",
    )

    unsigned_built = build_space(src, out_dir=tmp_path / "out-unsigned", sign=False)
    signed_built = build_space(src, out_dir=tmp_path / "out-signed", key_path=kp)

    u_env = json.loads((Path(unsigned_built["out_dir"]) / "space.json").read_text(encoding="utf-8"))
    s_env = json.loads((Path(signed_built["out_dir"]) / "space.json").read_text(encoding="utf-8"))

    assert u_env["signing_prefix"] == "aitherspace.v1."
    assert s_env["signing_prefix"] == "aitherspace.v1."

    u_doc = json.loads(base64.b64decode(u_env["payload"]).decode("utf-8"))
    s_doc = json.loads(base64.b64decode(s_env["payload"]).decode("utf-8"))
    u_rc = u_doc["config"]["blocks"][0]["config"]
    s_rc = s_doc["config"]["blocks"][0]["config"]

    assert u_rc["excerpt"] == "Plain summary paragraph for indexers."
    assert s_rc["excerpt"] == u_rc["excerpt"]
    assert u_rc["constellation"]["relay_channels"] == ["#space-node", "#commons"]
    assert s_rc["constellation"] == u_rc["constellation"]
    assert s_rc["constellation"]["shadowbroker_topics"] == ["ai", "cyber"]
