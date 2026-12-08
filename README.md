# awspace

**GitHub Pages Spaces + AitherSpaces Organization & Profile Cards — one brick, zero dependencies.**

Drop a `README.md` (with optional YAML frontmatter) into any GitHub repo — including `<org>/README` — and `awspace` turns it into:
1. A static **GitHub Pages Space** (`index.html`, `space.css`, `space.js`, `favicon.svg`, `aither.config.json`, `.nojekyll`), and
2. A machine-readable **`space.json`** envelope (`aitherspace.v1.`) that **AitherSpaces** fetches directly from `https://<owner>.github.io/<repo>/space.json` to power your live Space and Organization / Profile Card.

Installs on its own, runs offline, needs no account, and uses Python's standard library only.

## Quick start

```bash
# 1. Scaffold a Space (preserves an existing README.md if present)
awspace init my-space --template readme --name "Aitherium" --tagline "An operating system for agents."

# 2. Build the static site + space.json offline
awspace build my-space

# 3. Preview locally with CORS headers
awspace preview my-space --port 8765

# 4. Enable GitHub Pages (workflow mode) and register with AitherSpaces
awspace publish my-space --repo Aitherium/README --register
```

## Frontmatter convention

Any `README.md` works as-is; optional YAML frontmatter customizes the Space and Org Card:

```markdown
---
title: The Aither World
tagline: An operating system for agents.
template: readme
accentColor: "#5ad1ff"
handle: aitherium
tags: [agents, local-first, open-source]
---

# The Aither World

Every brick installs on its own, runs offline, and needs no account.
```

## Templates

Run `awspace templates` to list all supported templates:
- `readme` — Zero-config `README.md` Space + Org/Profile Card (default)
- `local-chat` — Branded static chat talking directly to a local OpenAI-compatible model
- `desktop` — Minimal AitherOS desktop shell on GitHub Pages
- `elysium` — Full Elysium hub Space built from pinned release assets
- `design-studio` — Interactive browser design studio Space

## Commands

| Command | What it does |
|---|---|
| `awspace init [dir]` | Scaffolds `README.md`, `aither.config.json`, and `.github/workflows/pages.yml` |
| `awspace keygen` | Generates a local P-256 signing keypair (`~/.aither/space.key`, mode `0600`) |
| `awspace build [dir]` | Compiles static GitHub Pages bundle + P-256 signed `space.json` offline |
| `awspace verify <path\|dir\|url>` | Verifies a signed `space.json` v1 envelope offline or live (with OpenSSL CLI fallback) |
| `awspace rotate --handle H --recovery-key K` | Signs (and optionally `--submit`s) a Genesis `/api/anon-space/rotate` key-rotation envelope |
| `awspace doctor [dir]` | Audits `README.md`, `aither.config.json`, P-256 key permissions, built `space.json`, and CLI tools |
| `awspace card [path]` | Extracts structured Org / Profile Card metadata from `README.md` |
| `awspace preview [dir]` | Serves the built Space locally with `Access-Control-Allow-Origin: *` |
| `awspace publish [dir] --repo owner/repo` | Enables GitHub Pages (`build_type=workflow`) and optionally registers with AitherSpaces (`--register`) |
| `awspace templates` | Lists available templates |

## Frozen v1.0.0 Schemas

- `awspace/schemas/space-envelope.v1.schema.json` — P-256 signed `space.json` envelope (`aitherspace.v1.`)
- `awspace/schemas/aither-config.v1.schema.json` — static site `aither.config.json`

## One-line install

```bash
# Linux / macOS / WSL2
curl -fsSL https://a30.sh/awspace | sh

# Windows PowerShell
irm https://a30.run/awspace | iex
```
