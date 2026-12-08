"""One-command GitHub Pages + AitherSpaces publisher (stdlib-only)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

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
