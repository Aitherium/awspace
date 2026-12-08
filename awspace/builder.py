"""Scaffold and build GitHub Pages Spaces + AitherSpaces space.json payloads."""

from __future__ import annotations

import base64
import html
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from awspace.frontmatter import (
    extract_org_card,
    parse_frontmatter,
    render_markdown_safe,
    sanitize_accent_color,
)

TEMPLATES: Dict[str, Dict[str, str]] = {
    "readme": {
        "description": "Zero-config README.md Space + Organization/Profile Card (HF parity).",
        "repo": "Aitherium/space-template-readme",
    },
    "local-chat": {
        "description": "Branded static chat talking directly to a local OpenAI-compatible model.",
        "repo": "Aitherium/space-template-local-chat",
    },
    "desktop": {
        "description": "Minimal AitherOS desktop shell served from GitHub Pages.",
        "repo": "Aitherium/space-template-desktop",
    },
    "elysium": {
        "description": "Full Elysium hub Space built from pinned release assets.",
        "repo": "Aitherium/space-template-elysium",
    },
    "design-studio": {
        "description": "Interactive browser design studio Space.",
        "repo": "Aitherium/space-template-design-studio",
    },
}

_FAVICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <rect width="64" height="64" rx="14" fill="#07080B"/>
  <rect x="4" y="4" width="56" height="56" rx="11" fill="none" stroke="{accent}" stroke-width="2.5"/>
  <path d="M32 14L49 48H41.5L37.8 40H26.2L22.5 48H15L32 14ZM32 25.5L28.5 34H35.5L32 25.5Z" fill="{accent}"/>
</svg>
"""

_SPACE_CSS = """:root {
  --bg: #07080b;
  --surface: #0c0e13;
  --surface-2: #11151d;
  --border: rgba(255, 255, 255, 0.09);
  --text: #e8ecf2;
  --muted: #8c96a8;
  --accent: #5ad1ff;
}

* { box-sizing: border-box; }

html, body {
  margin: 0;
  padding: 0;
  background: var(--bg);
  color: var(--text);
  font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  line-height: 1.65;
  -webkit-font-smoothing: antialiased;
}

body {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}

header.bar {
  position: sticky;
  top: 0;
  z-index: 10;
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 14px 24px;
  background: rgba(7, 8, 11, 0.92);
  backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--border);
}

header.bar .mark {
  width: 10px;
  height: 10px;
  border-radius: 999px;
  background: var(--accent);
  box-shadow: 0 0 12px var(--accent);
  flex-shrink: 0;
}

header.bar .id {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

header.bar strong {
  font-size: 15px;
  letter-spacing: -0.01em;
}

header.bar .tagline {
  font-size: 12.5px;
  color: var(--muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

header.bar .pill {
  margin-left: auto;
  font-family: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 11px;
  color: var(--accent);
  border: 1px solid var(--border);
  background: var(--surface);
  padding: 4px 10px;
  border-radius: 999px;
  text-decoration: none;
}

main.card {
  width: 100%;
  max-width: 880px;
  margin: 32px auto 64px;
  padding: 32px 36px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
}

main.card h1, main.card h2, main.card h3 {
  letter-spacing: -0.02em;
  line-height: 1.25;
  margin-top: 1.5em;
  margin-bottom: 0.6em;
}

main.card h1:first-child { margin-top: 0; font-size: 2rem; }
main.card h2 { font-size: 1.35rem; padding-bottom: 0.35em; border-bottom: 1px solid var(--border); }
main.card h3 { font-size: 1.1rem; }

main.card a { color: var(--accent); text-decoration: none; }
main.card a:hover { text-decoration: underline; }

main.card code {
  font-family: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 0.88em;
  background: var(--surface-2);
  border: 1px solid var(--border);
  padding: 2px 6px;
  border-radius: 5px;
}

main.card pre {
  background: var(--surface-2);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 14px 16px;
  overflow-x: auto;
}

main.card pre code {
  background: transparent;
  border: 0;
  padding: 0;
}

main.card blockquote {
  margin: 16px 0;
  padding: 8px 16px;
  border-left: 3px solid var(--accent);
  background: var(--surface-2);
  color: var(--muted);
  border-radius: 0 6px 6px 0;
}

main.card img {
  max-width: 100%;
  height: auto;
  vertical-align: middle;
}

main.card .table-wrap {
  overflow-x: auto;
  margin: 18px 0;
}

main.card table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.92rem;
}

main.card th, main.card td {
  text-align: left;
  padding: 8px 12px;
  border-bottom: 1px solid var(--border);
}

main.card th {
  color: var(--muted);
  font-weight: 600;
  background: var(--surface-2);
}

main.card hr {
  border: 0;
  border-top: 1px solid var(--border);
  margin: 24px 0;
}

footer.meta {
  margin-top: auto;
  padding: 16px 24px;
  border-top: 1px solid var(--border);
  text-align: center;
  font-size: 12px;
  color: var(--muted);
}

footer.meta a { color: var(--accent); text-decoration: none; }

@media (max-width: 640px) {
  main.card { margin: 16px 12px 40px; padding: 20px 18px; }
  header.bar { padding: 12px 16px; }
}
"""

_SPACE_JS = """(async function () {
  try {
    const res = await fetch('./aither.config.json', { cache: 'no-cache' });
    if (!res.ok) return;
    const cfg = await res.json();
    window.AITHER_SPACE = cfg;
    if (typeof cfg.accentColor === 'string' && /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.test(cfg.accentColor)) {
      document.documentElement.style.setProperty('--accent', cfg.accentColor);
    }
    if (cfg.name) {
      const el = document.querySelector('[data-space="name"]');
      if (el) el.textContent = cfg.name;
      document.title = cfg.name;
    }
    if (cfg.tagline) {
      const el = document.querySelector('[data-space="tagline"]');
      if (el) el.textContent = cfg.tagline;
    }
  } catch (_) {
    // Static fallback already rendered into HTML.
  }
})();
"""


def _workflow_yaml(template: str) -> str:
    repo = TEMPLATES[template]["repo"]
    if template == "readme":
        return f"""name: Deploy AitherSpace (GitHub Pages)

on:
  push:
    branches: ['main']
  workflow_dispatch:

permissions:
  contents: read
  pages: write
  id-token: write

concurrency:
  group: pages
  cancel-in-progress: false

jobs:
  build-and-deploy:
    environment:
      name: github-pages
      url: ${{{{ steps.deployment.outputs.page_url }}}}
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Assemble Space site
        run: |
          if [ -f dist/site/index.html ]; then
            echo "Using prebuilt dist/site"
          else
            mkdir -p dist/site
            curl -fsSL "https://github.com/{repo}/releases/latest/download/site.tar.gz" \\
              | tar -xz -C dist/site
            cp aither.config.json dist/site/aither.config.json
            [ -f README.md ] && cp README.md dist/site/README.md || true
            [ -f space.json ] && cp space.json dist/site/space.json || true
            touch dist/site/.nojekyll
          fi
      - uses: actions/configure-pages@v5
      - uses: actions/upload-pages-artifact@v3
        with:
          path: dist/site
      - id: deployment
        uses: actions/deploy-pages@v4
"""

    return f"""name: Deploy AitherSpace ({template})

on:
  push:
    branches: ['main']
  workflow_dispatch:

permissions:
  contents: read
  pages: write
  id-token: write

concurrency:
  group: pages
  cancel-in-progress: false

jobs:
  build-and-deploy:
    environment:
      name: github-pages
      url: ${{{{ steps.deployment.outputs.page_url }}}}
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Download template release
        run: |
          mkdir -p dist/site
          curl -fsSL "https://github.com/{repo}/releases/latest/download/site.tar.gz" \\
            | tar -xz -C dist/site
          cp aither.config.json dist/site/aither.config.json
          [ -f space.json ] && cp space.json dist/site/space.json || true
          [ -f README.md ] && cp README.md dist/site/README.md || true
          touch dist/site/.nojekyll
      - uses: actions/configure-pages@v5
      - uses: actions/upload-pages-artifact@v3
        with:
          path: dist/site
      - id: deployment
        uses: actions/deploy-pages@v4
"""


def resolve_space_config(root: Path) -> Dict[str, Any]:
    """Merge ``README.md`` frontmatter + ``aither.config.json`` into one canonical config."""
    readme_path = root / "README.md"
    cfg_path = root / "aither.config.json"

    meta: Dict[str, Any] = {}
    body = ""
    if readme_path.exists():
        meta, body = parse_frontmatter(readme_path.read_text(encoding="utf-8"))

    file_cfg: Dict[str, Any] = {}
    if cfg_path.exists():
        try:
            loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                file_cfg = loaded
        except json.JSONDecodeError:
            file_cfg = {}

    card = extract_org_card(meta, body)
    template = str(file_cfg.get("template") or card["template"] or "readme").strip().lower()
    if template not in TEMPLATES:
        template = "readme"

    merged: Dict[str, Any] = {
        "handle": str(file_cfg.get("handle") or card["handle"] or root.name).strip(),
        "template": template,
        "templateVersion": str(file_cfg.get("templateVersion") or "latest"),
        "name": str(file_cfg.get("name") or card["title"] or root.name).strip(),
        "tagline": str(file_cfg.get("tagline") or card["tagline"] or "").strip(),
        "accentColor": sanitize_accent_color(file_cfg.get("accentColor") or card["accentColor"]),
        "basePath": str(file_cfg.get("basePath") or "./"),
    }
    for passthrough in ("agentName", "endpoint", "model", "systemPrompt"):
        if passthrough in file_cfg:
            merged[passthrough] = file_cfg[passthrough]
        elif passthrough in meta:
            merged[passthrough] = meta[passthrough]

    return {
        "config": merged,
        "frontmatter": meta,
        "body": body,
        "card": card,
    }


def init_space(
    target_dir: Path,
    *,
    template: str = "readme",
    name: Optional[str] = None,
    tagline: Optional[str] = None,
    accent_color: str = "#5ad1ff",
    handle: Optional[str] = None,
    force: bool = False,
) -> Dict[str, Any]:
    """Scaffold a GitHub Pages + AitherSpaces repository in ``target_dir``.

    If ``README.md`` already exists and ``force`` is False, it is preserved
    verbatim and used to populate ``aither.config.json`` automatically.
    """
    if template not in TEMPLATES:
        raise ValueError(f"Unknown template {template!r}; expected one of {', '.join(TEMPLATES)}")

    target_dir.mkdir(parents=True, exist_ok=True)
    accent = sanitize_accent_color(accent_color)
    space_name = (name or target_dir.resolve().name).strip()
    space_handle = (handle or target_dir.resolve().name.lower().replace(" ", "-")).strip()
    space_tagline = (tagline or "Published with awspace — GitHub Pages + AitherSpaces.").strip()

    readme_path = target_dir / "README.md"
    created: list[str] = []

    if not readme_path.exists() or force:
        readme_text = (
            "---\n"
            f"title: {space_name}\n"
            f"tagline: {space_tagline}\n"
            f"template: {template}\n"
            f"accentColor: \"{accent}\"\n"
            f"handle: {space_handle}\n"
            "---\n\n"
            f"# {space_name}\n\n"
            f"{space_tagline}\n\n"
            "Edit this `README.md` and push to `main` — GitHub Pages rebuilds your Space "
            "and AitherSpaces updates your Org / Profile Card automatically.\n"
        )
        readme_path.write_text(readme_text, encoding="utf-8")
        created.append("README.md")

    resolved = resolve_space_config(target_dir)
    cfg = dict(resolved["config"])
    cfg["template"] = template
    if name:
        cfg["name"] = space_name
    if tagline:
        cfg["tagline"] = space_tagline
    if handle:
        cfg["handle"] = space_handle
    cfg["accentColor"] = accent
    if template == "local-chat":
        cfg.setdefault("agentName", "Aither")
        cfg.setdefault("endpoint", "http://127.0.0.1:8080/v1")
        cfg.setdefault("model", "")
        cfg.setdefault("systemPrompt", "You are a helpful assistant.")

    cfg_path = target_dir / "aither.config.json"
    if not cfg_path.exists() or force:
        cfg_path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
        created.append("aither.config.json")

    wf_dir = target_dir / ".github" / "workflows"
    wf_dir.mkdir(parents=True, exist_ok=True)
    wf_path = wf_dir / "pages.yml"
    if not wf_path.exists() or force:
        wf_path.write_text(_workflow_yaml(template), encoding="utf-8")
        created.append(".github/workflows/pages.yml")

    return {
        "dir": str(target_dir.resolve()),
        "template": template,
        "config": cfg,
        "created": created,
    }


def build_page_config(
    config: Dict[str, Any],
    card: Dict[str, Any],
    readme_body: str,
) -> Dict[str, Any]:
    """Build the AitherSpaces ``page_config`` object validated by ``MySpaceManager.validate_config``.

    Emits the ``readme_card`` block plus optional Tier 2 (constellation/relay)
    and Tier 3 (Platform Workspace ``managed_agents`` and ``experiences``) blocks.
    """
    workspace_id = str(card.get("workspace_id") or "").strip()
    audience = str(card.get("audience") or "developer").strip().lower()
    constellation: Dict[str, Any] = {}
    if audience in ("casual", "family", "business", "developer", "edu", "gov"):
        constellation["audience"] = audience
    if workspace_id:
        constellation["workspace_id"] = workspace_id
    for key in ("academy_id", "classroom_id", "enclave_id", "town_parcel", "openaw_project"):
        val = str(card.get(key) or "").strip()
        if val:
            constellation[key] = val
    if card.get("aionyn_feed"):
        constellation["aionyn_feed"] = True
    raw_topics = card.get("shadowbroker_topics") or []
    topics = [str(t).strip().lower() for t in raw_topics if str(t).strip()][:8]
    if topics:
        constellation["shadowbroker_topics"] = topics
    raw_channels = card.get("relay_channels") or []
    norm_channels: list[str] = []
    for ch in raw_channels:
        cleaned = str(ch).strip().lstrip("#")
        if cleaned:
            norm_ch = f"#{cleaned}"
            if norm_ch not in norm_channels:
                norm_channels.append(norm_ch)
        if len(norm_channels) >= 8:
            break
    if norm_channels:
        constellation["relay_channels"] = norm_channels

    excerpt = str(card.get("summary") or config.get("tagline") or "").strip()[:360]

    blocks: list[Dict[str, Any]] = [
        {
            "id": "readme-card-1",
            "type": "readme_card",
            "order": 0,
            "config": {
                "title": config["name"],
                "tagline": config["tagline"],
                "excerpt": excerpt,
                "accent_color": config["accentColor"],
                "markdown": readme_body[:24000],
                "badges": card.get("badges") or [],
                **({"constellation": constellation} if constellation else {}),
            },
        }
    ]
    order = 1

    relay_channels = norm_channels
    if relay_channels:
        blocks.append({
            "id": "relay-presence-1",
            "type": "relay_presence",
            "order": order,
            "config": {
                "channels": [{"name": ch, "description": f"Live room for {config['name']}"} for ch in relay_channels[:6]],
            },
        })
        order += 1

    for idx, agent in enumerate((card.get("managed_agents") or [])[:4], 1):
        slug = str(agent.get("slug") or "").strip()
        if not slug:
            continue
        blocks.append({
            "id": f"managed-agent-{idx}",
            "type": "profile_agent",
            "order": order,
            "config": {
                "agent_slug": slug,
                "agent_name": str(agent.get("name") or slug),
                "greeting": str(agent.get("greeting") or f"Hi, I'm {slug} — a managed agent for {config['name']}."),
                "access": str(agent.get("access") or "public"),
                "handoff_relay": str(agent.get("handoff_relay") or (relay_channels[0] if relay_channels else "")),
                **({"workspace_id": workspace_id} if workspace_id else {}),
            },
        })
        order += 1

    experiences = card.get("experiences") or []
    if any(str(e.get("kind") or "") == "app_showcase" for e in experiences):
        blocks.append({
            "id": "app-showcase-1",
            "type": "app_showcase",
            "order": order,
            "config": {
                **({"workspace_id": workspace_id} if workspace_id else {}),
                "slugs": [str(e["slug"]) for e in experiences if str(e.get("kind") or "") == "app_showcase"][:8],
            },
        })
        order += 1

    for idx, exp in enumerate(experiences[:4], 1):
        if str(exp.get("kind") or "") == "world_space":
            blocks.append({
                "id": f"world-space-{idx}",
                "type": "world_space",
                "order": order,
                "config": {
                    "slug": str(exp["slug"]),
                    **({"workspace_id": workspace_id} if workspace_id else {}),
                },
            })
            order += 1

    return {
        "version": 1,
        "theme": {
            "background_type": "solid",
            "background_color": "#07080B",
            "text_color": "#E8ECF2",
            "accent_color": config["accentColor"],
        },
        "profile_song": {"url": "", "title": "", "artist": "", "autoplay": False},
        "mood": {"emoji": card.get("emoji") or "", "text": config["tagline"][:120]},
        "blocks": blocks,
    }


def build_space_envelope(
    config: Dict[str, Any],
    card: Dict[str, Any],
    readme_body: str,
    *,
    key_path: Optional[Path] = None,
    issued_at: Optional[int] = None,
) -> Dict[str, Any]:
    """Build the AitherSpaces ``space.json`` document compatible with ``space_doc.verify_space_doc``.

    When ``key_path`` is provided (and exists), signs the exact ``aitherspace.v1.``
    base64 payload with ECDSA P-256 (65-byte uncompressed pubkey + 64-byte raw r||s).
    """
    page_config = build_page_config(config, card, readme_body)
    if key_path is not None and Path(key_path).exists():
        from awspace.signing import SIGN_PREFIX, sign_space_doc

        envelope = sign_space_doc(
            handle=config["handle"],
            config=page_config,
            key_path=Path(key_path),
            issued_at=issued_at,
        )
        prefix = SIGN_PREFIX.decode("ascii") if isinstance(SIGN_PREFIX, bytes) else str(SIGN_PREFIX)
        envelope.setdefault("signing_prefix", prefix)
        return envelope

    inner_doc = {
        "v": 1,
        "handle": config["handle"],
        "pubkey": "",
        "issued_at": int(issued_at if issued_at is not None else datetime.now(timezone.utc).timestamp()),
        "config": page_config,
    }
    raw_bytes = json.dumps(inner_doc, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    payload_b64 = base64.b64encode(raw_bytes).decode("ascii")
    return {
        "v": 1,
        "signing_prefix": "aitherspace.v1.",
        "payload": payload_b64,
        "config": page_config,
    }


def build_space(
    source_dir: Path,
    out_dir: Optional[Path] = None,
    *,
    key_path: Optional[Path] = None,
    sign: bool = True,
) -> Dict[str, Any]:
    """Compile a Space directory into a static GitHub Pages bundle + ``space.json``."""
    resolved = resolve_space_config(source_dir)
    cfg = resolved["config"]
    card = resolved["card"]
    body = resolved["body"]

    target = out_dir or (source_dir / "dist" / "site")
    target.mkdir(parents=True, exist_ok=True)

    rendered_html = render_markdown_safe(body) if body.strip() else f"<h1>{html.escape(cfg['name'])}</h1><p>{html.escape(cfg['tagline'])}</p>"
    title_esc = html.escape(cfg["name"])
    tagline_esc = html.escape(cfg["tagline"])
    accent = cfg["accentColor"]
    handle_esc = html.escape(cfg["handle"])

    index_html = f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
    <meta
      http-equiv="Content-Security-Policy"
      content="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' https: data:; object-src 'none'; base-uri 'none'; form-action 'none'; connect-src 'self'"
    />
    <meta name="referrer" content="no-referrer" />
    <meta name="description" content="{tagline_esc}" />
    <meta name="color-scheme" content="dark" />
    <meta property="og:title" content="{title_esc}" />
    <meta property="og:description" content="{tagline_esc}" />
    <title>{title_esc}</title>
    <link rel="icon" href="./favicon.svg" type="image/svg+xml" />
    <link rel="stylesheet" href="./space.css" />
    <script src="./space.js" defer></script>
  </head>
  <body>
    <header class="bar">
      <span class="mark" aria-hidden="true"></span>
      <div class="id">
        <strong data-space="name">{title_esc}</strong>
        <span class="tagline" data-space="tagline">{tagline_esc}</span>
      </div>
      <a class="pill" href="./space.json">space.json</a>
    </header>
    <main class="card">
      {rendered_html}
    </main>
    <footer class="meta">
      <span>{handle_esc} · Powered by <a href="https://aitherium.com/spaces/" target="_blank" rel="noopener noreferrer">AitherSpaces</a> &amp; <code>awspace</code></span>
    </footer>
  </body>
</html>
"""

    css = _SPACE_CSS.replace("#5ad1ff", accent)
    effective_key: Optional[Path] = None
    if sign:
        from awspace.signing import DEFAULT_KEY_PATH

        candidate = Path(key_path) if key_path is not None else DEFAULT_KEY_PATH
        if candidate.exists():
            effective_key = candidate

    envelope = build_space_envelope(cfg, card, body, key_path=effective_key)

    (target / "index.html").write_text(index_html, encoding="utf-8")
    (target / "space.css").write_text(css, encoding="utf-8")
    (target / "space.js").write_text(_SPACE_JS, encoding="utf-8")
    (target / "favicon.svg").write_text(_FAVICON_SVG.format(accent=accent), encoding="utf-8")
    (target / "aither.config.json").write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    (target / "space.json").write_text(json.dumps(envelope, indent=2) + "\n", encoding="utf-8")
    (target / ".nojekyll").write_text("", encoding="utf-8")

    return {
        "out_dir": str(target.resolve()),
        "files": sorted(p.name for p in target.iterdir() if p.is_file()),
        "config": cfg,
        "card": card,
        "signed": "sig" in envelope,
        "pubkey": envelope.get("pubkey", ""),
    }
