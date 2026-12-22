"""One-command GitHub Pages + AitherSpaces publisher (stdlib-only)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from awspace import __version__
from awspace.builder import build_space, resolve_space_config

_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def pages_url_for(repo: str) -> Tuple[str, str]:
    """Return ``(site_url, space_json_url)`` for a GitHub ``owner/repo``."""
    if not _REPO_RE.match(repo):
        raise ValueError(f"Invalid GitHub repo {repo!r}; expected 'owner/repo'")
    owner, name = repo.split("/", 1)
    owner_low = owner.lower()
    if name.lower() == f"{owner_low}.github.io":
        site = f"https://{owner_low}.github.io/"
    else:
        site = f"https://{owner_low}.github.io/{name}/"
    return site, f"{site}space.json"


def _github_api_request(
    method: str,
    path: str,
    token: str,
    payload: Optional[Dict[str, Any]] = None,
) -> Tuple[int, Dict[str, Any]]:
    url = f"https://api.github.com{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": f"awspace/{__version__}",
            "X-GitHub-Api-Version": "2022-11-28",
            **({"Content-Type": "application/json"} if data is not None else {}),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            body = json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError:
            body = {"raw": raw}
        return exc.code, body


def _enable_pages_via_gh(repo: str) -> Tuple[bool, str]:
    gh = shutil.which("gh")
    if not gh:
        return False, "gh CLI not found"
    proc = subprocess.run(
        [gh, "api", "-X", "POST", f"repos/{repo}/pages", "-f", "build_type=workflow"],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
    )
    if proc.returncode == 0:
        return True, "enabled"
    stderr = (proc.stderr or proc.stdout or "").strip()
    if "409" in stderr or "already enabled" in stderr.lower():
        return True, "already enabled"
    return False, stderr


def _ensure_github_repo(source_dir: Path, repo: str) -> Tuple[bool, str]:
    gh = shutil.which("gh")
    if not gh:
        return False, "gh CLI not found (install GitHub CLI to auto-create repos)"
    check = subprocess.run(
        [gh, "repo", "view", repo],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
    )
    if check.returncode == 0:
        return True, "exists"
    git = shutil.which("git")
    if not git:
        return False, "git not found"
    if not (source_dir / ".git").exists():
        subprocess.run([git, "init", "-q", "-b", "main"], cwd=source_dir, check=True, stdin=subprocess.DEVNULL)
    subprocess.run([git, "add", "-A"], cwd=source_dir, check=True, stdin=subprocess.DEVNULL)
    status = subprocess.run(
        [git, "status", "--porcelain"],
        cwd=source_dir,
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
    )
    if status.stdout.strip():
        subprocess.run(
            [git, "commit", "-q", "-m", "Initialize AitherSpace"],
            cwd=source_dir,
            check=True,
            stdin=subprocess.DEVNULL,
        )
    proc = subprocess.run(
        [gh, "repo", "create", repo, "--public", "--source", str(source_dir), "--remote", "origin", "--push"],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
    )
    if proc.returncode == 0:
        return True, "created"
    return False, (proc.stderr or proc.stdout or "repo create failed").strip()


def _register_with_aitherspaces(
    api_base: str,
    handle: str,
    space_json_url: str,
    pubkey: str = "",
    token: Optional[str] = None,
) -> Tuple[bool, Dict[str, Any]]:
    url = f"{api_base.rstrip('/')}/api/myspace/origin"
    payload = {
        "handle": handle,
        "source": "pages",
        "origin_url": space_json_url,
        "pubkey": pubkey,
    }
    headers = {
        "Content-Type": "application/json",
        "User-Agent": f"awspace/{__version__}",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers=headers,
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return True, json.loads(raw) if raw.strip() else {"status": resp.status}
    except urllib.error.HTTPError as exc:
        return False, {"status": exc.code, "detail": exc.read().decode("utf-8", errors="replace")}
    except Exception as exc:  # noqa: BLE001
        return False, {"error": str(exc)}


def publish_space(
    source_dir: Path,
    *,
    repo: str,
    create: bool = False,
    register: bool = False,
    api_base: str = "https://api.aitherium.com",
    key_path: Optional[Path] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Build the Space, optionally create/push the repo, enable GitHub Pages, and register with AitherSpaces."""
    site_url, space_json_url = pages_url_for(repo)
    resolved = resolve_space_config(source_dir)
    handle = resolved["config"]["handle"]

    built = build_space(source_dir, key_path=key_path)
    pubkey = built.get("pubkey") or ""
    steps: list[Dict[str, Any]] = [
        {"step": "build", "status": "ok", "out_dir": built["out_dir"], "files": built["files"], "signed": built.get("signed", False)},
    ]

    if dry_run:
        if create:
            steps.append({"step": "github_repo", "status": "dry_run", "repo": repo})
        steps.append({"step": "github_pages", "status": "dry_run", "repo": repo, "build_type": "workflow"})
        if register:
            steps.append({
                "step": "aitherspaces_register",
                "status": "dry_run",
                "handle": handle,
                "origin_url": space_json_url,
                "pubkey": pubkey,
                "endpoint": f"{api_base.rstrip('/')}/api/myspace/origin",
            })
        return {
            "repo": repo,
            "handle": handle,
            "site_url": site_url,
            "space_json_url": space_json_url,
            "signed": built.get("signed", False),
            "dry_run": True,
            "steps": steps,
        }

    if create:
        ok, msg = _ensure_github_repo(source_dir, repo)
        steps.append({"step": "github_repo", "status": "ok" if ok else "error", "detail": msg})

    gh_token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
    if gh_token:
        code, body = _github_api_request(
            "POST",
            f"/repos/{repo}/pages",
            gh_token,
            {"build_type": "workflow"},
        )
        ok = code in (200, 201, 204, 409)
        steps.append({"step": "github_pages", "status": "ok" if ok else "error", "http": code, "detail": body})
    else:
        ok, msg = _enable_pages_via_gh(repo)
        steps.append({"step": "github_pages", "status": "ok" if ok else "error", "detail": msg})

    if register:
        aither_token = os.environ.get("AITHER_TOKEN") or None
        ok, detail = _register_with_aitherspaces(api_base, handle, space_json_url, pubkey=pubkey, token=aither_token)
        steps.append({
            "step": "aitherspaces_register",
            "status": "ok" if ok else "error",
            "handle": handle,
            "origin_url": space_json_url,
            "detail": detail,
        })

    return {
        "repo": repo,
        "handle": handle,
        "site_url": site_url,
        "space_json_url": space_json_url,
        "signed": built.get("signed", False),
        "dry_run": False,
        "steps": steps,
    }


_APP_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,47}$")
_APP_RUNTIMES = frozenset({"html-sandbox", "a30-run", "darkmatter-3d", "external-embed", "fleet-agent"})
_MAX_HTML_BUNDLE_BYTES = 512 * 1024
_CSS_LINK_RE = re.compile(
    r"""<link\b[^>]*rel=["']stylesheet["'][^>]*href=["']([^"']+)["'][^>]*/?>""",
    re.IGNORECASE,
)
_JS_SRC_RE = re.compile(
    r"""<script\b[^>]*src=["']([^"']+)["'][^>]*>\s*</script>""",
    re.IGNORECASE,
)


def _resolve_local_asset(root: Path, href: str) -> Optional[Path]:
    raw = (href or "").strip()
    if not raw or raw.startswith(("http://", "https://", "//", "data:", "mailto:", "#")):
        return None
    clean = raw.split("?", 1)[0].split("#", 1)[0]
    if ".." in Path(clean).parts:
        raise ValueError(f"Asset path traversal refused: {href!r}")
    candidate = (root / clean).resolve()
    root_resolved = root.resolve()
    try:
        candidate.relative_to(root_resolved)
    except ValueError as exc:
        raise ValueError(f"Asset escapes app root: {href!r}") from exc
    return candidate if candidate.is_file() else None


def bundle_html_app(source_dir: Path) -> Tuple[str, str]:
    """Read index.html and inline local CSS/JS assets (<=512 KB, no traversal).

    Returns ``(html_bundle, sha256_hex)``.
    """
    root = Path(source_dir).resolve()
    if root.is_file() and root.suffix.lower() in (".html", ".htm"):
        entry = root
        root = root.parent
    else:
        entry = None
        for cand in (root / "index.html", root / "dist" / "index.html", root / "dist" / "site" / "index.html"):
            if cand.is_file():
                entry = cand
                root = cand.parent
                break
        if entry is None:
            raise FileNotFoundError(f"No index.html found under {source_dir}")

    html = entry.read_text(encoding="utf-8")

    def _inline_css(m: re.Match[str]) -> str:
        asset = _resolve_local_asset(root, m.group(1))
        if asset is None:
            return m.group(0)
        css = asset.read_text(encoding="utf-8")
        return f"<style>\n{css}\n</style>"

    def _inline_js(m: re.Match[str]) -> str:
        asset = _resolve_local_asset(root, m.group(1))
        if asset is None:
            return m.group(0)
        js = asset.read_text(encoding="utf-8")
        return f"<script>\n{js}\n</script>"

    bundled = _CSS_LINK_RE.sub(_inline_css, html)
    bundled = _JS_SRC_RE.sub(_inline_js, bundled)
    encoded = bundled.encode("utf-8")
    if len(encoded) > _MAX_HTML_BUNDLE_BYTES:
        raise ValueError(
            f"Bundled HTML app is {len(encoded)} bytes, exceeding the {_MAX_HTML_BUNDLE_BYTES}-byte cap"
        )
    return bundled, hashlib.sha256(encoded).hexdigest()


def _load_default_aither_token() -> Optional[str]:
    env_tok = (os.environ.get("AITHER_TOKEN") or "").strip()
    if env_tok:
        return env_tok
    auth_path = Path.home() / ".aither" / "auth.json"
    if auth_path.is_file():
        try:
            data = json.loads(auth_path.read_text(encoding="utf-8"))
            for k in ("access_token", "token", "bearer_token"):
                val = str(data.get(k) or "").strip()
                if val:
                    return val
        except Exception:
            return None
    return None


def deploy_app_space(
    source_dir: Optional[Path] = None,
    *,
    handle: str,
    slug: str,
    name: Optional[str] = None,
    summary: str = "",
    runtime: str = "html-sandbox",
    deployed_url: str = "",
    source_url: str = "",
    tags: Optional[List[str]] = None,
    api_base: str = "https://spaces.aitherium.com",
    token: Optional[str] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Package and deploy a live runnable App Space to AitherSpaces."""
    clean_handle = (handle or "").strip().lower()
    if not clean_handle:
        raise ValueError("handle is required")
    clean_slug = (slug or "").strip().lower()
    if not _APP_SLUG_RE.match(clean_slug):
        raise ValueError(f"Invalid app slug {slug!r}; expected lowercase [a-z0-9-] (2-48 chars)")
    rt = (runtime or "html-sandbox").strip().lower()
    if rt not in _APP_RUNTIMES:
        raise ValueError(f"Unsupported runtime {runtime!r}; choose from {sorted(_APP_RUNTIMES)}")

    html_bundle = ""
    digest = ""
    if rt == "html-sandbox":
        if source_dir is None:
            raise ValueError("source_dir is required for html-sandbox runtime")
        html_bundle, digest = bundle_html_app(Path(source_dir))
    elif rt in ("a30-run", "darkmatter-3d", "external-embed"):
        url = (deployed_url or "").strip()
        if not (url.startswith("https://") or url.startswith("http://127.0.0.1") or url.startswith("http://localhost")):
            raise ValueError(f"{rt} runtime requires a valid https:// (or localhost) --url")
        deployed_url = url

    payload: Dict[str, Any] = {
        "slug": clean_slug,
        "name": (name or clean_slug.replace("-", " ").title()).strip(),
        "summary": (summary or "").strip(),
        "runtime": rt,
        "deployed_url": (deployed_url or "").strip(),
        "html": html_bundle,
        "source_url": (source_url or "").strip(),
        "tags": [str(t).strip() for t in (tags or []) if str(t).strip()][:12],
        "sha256": digest,
    }
    base = api_base.rstrip("/")
    endpoint = f"{base}/api/myspace/{clean_handle}/apps"
    app_url = f"{base}/spaces/{clean_handle}/{clean_slug}"

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "endpoint": endpoint,
            "app_url": app_url,
            "sha256": digest,
            "bytes": len(html_bundle.encode("utf-8")),
            "payload": payload,
        }

    auth_token = token or _load_default_aither_token()
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": f"awspace/{__version__}",
    }
    if auth_token:
        headers["Authorization"] = f"Bearer {auth_token}"

    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers=headers,
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return {
                "ok": True,
                "dry_run": False,
                "status": resp.status,
                "endpoint": endpoint,
                "app_url": body.get("app_url") or app_url,
                "sha256": digest,
                "response": body,
            }
    except urllib.error.HTTPError as exc:
        err_text = exc.read().decode("utf-8", errors="replace")[:400]
        return {
            "ok": False,
            "dry_run": False,
            "status": exc.code,
            "endpoint": endpoint,
            "error": err_text,
        }
