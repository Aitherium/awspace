"""CLI entrypoint for awspace."""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import os
import shutil
import stat
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from awspace import __version__
from awspace.builder import TEMPLATES, build_space, init_space, resolve_space_config
from awspace.frontmatter import parse_readme
from awspace.publisher import deploy_app_space, publish_space
from awspace.signing import (
    DEFAULT_KEY_PATH,
    derive_anon_handle,
    generate_keypair,
    load_pubkey_b64,
    sign_rotate_intent,
    verify_space_doc,
)


class _CORSHandler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()


def _cmd_init(args: argparse.Namespace) -> int:
    result = init_space(
        Path(args.dir),
        template=args.template,
        name=args.name,
        tagline=args.tagline,
        accent_color=args.accent,
        handle=args.handle,
        force=args.force,
    )
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Initialized Space ({result['template']}) in {result['dir']}")
        if result["created"]:
            print("Created: " + ", ".join(result["created"]))
        else:
            print("All files already existed (use --force to overwrite).")
        print("Next: awspace build && awspace preview")
    return 0


def _cmd_build(args: argparse.Namespace) -> int:
    out_dir = Path(args.out) if args.out else None
    key_path = Path(args.key) if args.key else None
    result = build_space(Path(args.dir), out_dir=out_dir, key_path=key_path, sign=not args.no_sign)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        sig_label = "signed (P-256)" if result.get("signed") else "unsigned (run `awspace keygen` to sign)"
        print(f"Built Space -> {result['out_dir']} ({len(result['files'])} files, {sig_label})")
        print("Files: " + ", ".join(result["files"]))
    return 0


def _cmd_keygen(args: argparse.Namespace) -> int:
    key_path = Path(args.key) if args.key else DEFAULT_KEY_PATH
    path, pubkey = generate_keypair(key_path, force=args.force)
    handle = derive_anon_handle(pubkey)
    payload = {"key_path": str(path), "pubkey": pubkey, "anon_handle": handle}
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"Key:         {path}")
        print(f"Anon handle: {handle}")
        print(f"Pubkey:      {pubkey[:24]}...")
    return 0


def _cmd_card(args: argparse.Namespace) -> int:
    target = Path(args.path)
    readme = target / "README.md" if target.is_dir() else target
    if not readme.exists():
        print(f"README not found: {readme}", file=sys.stderr)
        return 1
    parsed = parse_readme(readme.read_text(encoding="utf-8"))
    card = parsed["card"]
    if args.json:
        print(json.dumps(card, indent=2))
    else:
        print(f"{card['title']}")
        if card["tagline"]:
            print(f"  {card['tagline']}")
        print(f"  template: {card['template']} | accent: {card['accentColor']} | badges: {len(card['badges'])}")
    return 0


def _cmd_preview(args: argparse.Namespace) -> int:
    built = build_space(Path(args.dir))
    site_dir = built["out_dir"]
    handler = functools.partial(_CORSHandler, directory=site_dir)
    with http.server.ThreadingHTTPServer((args.host, args.port), handler) as httpd:
        print(f"Serving Space at http://{args.host}:{args.port}/ (from {site_dir})")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


def _cmd_publish(args: argparse.Namespace) -> int:
    key_path = Path(args.key) if args.key else None
    result = publish_space(
        Path(args.dir),
        repo=args.repo,
        create=args.create,
        register=args.register,
        api_base=args.api,
        key_path=key_path,
        dry_run=args.dry_run,
    )
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        mode = " (dry-run)" if result["dry_run"] else ""
        print(f"Space{mode}: {result['site_url']}")
        print(f"Origin: {result['space_json_url']}")
        for step in result["steps"]:
            print(f"  - {step['step']}: {step['status']}")
    return 0


def _cmd_deploy(args: argparse.Namespace) -> int:
    tags = [t.strip() for t in (args.tags or "").split(",") if t.strip()]
    result = deploy_app_space(
        Path(args.dir) if args.dir else None,
        handle=args.handle,
        slug=args.slug,
        name=args.name,
        summary=args.summary or "",
        runtime=args.runtime,
        deployed_url=args.url or "",
        source_url=args.source_url or "",
        tags=tags,
        api_base=args.api,
        token=args.token,
        dry_run=args.dry_run,
    )
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        if result.get("ok"):
            mode = " (dry-run)" if result.get("dry_run") else ""
            print(f"Deployed App Space{mode}: {result.get('app_url')}")
            if result.get("sha256"):
                print(f"SHA-256: {result['sha256']}")
        else:
            print(f"Deploy failed (HTTP {result.get('status')}): {result.get('error')}", file=sys.stderr)
            return 1
    return 0 if result.get("ok") else 1


def _cmd_templates(args: argparse.Namespace) -> int:
    if args.json:
        print(json.dumps(TEMPLATES, indent=2))
    else:
        for tid, info in TEMPLATES.items():
            print(f"  {tid:<14} {info['description']} ({info['repo']})")
    return 0


def _load_space_json_target(target: str) -> Dict[str, Any]:
    if target.startswith(("http://", "https://")):
        url = target
        if not url.endswith("space.json"):
            url = url.rstrip("/") + "/space.json"
        req = urllib.request.Request(
            url,
            headers={"Accept": "application/json", "User-Agent": f"awspace/{__version__}"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    path = Path(target)
    if path.is_dir():
        for candidate in (path / "space.json", path / "dist" / "site" / "space.json"):
            if candidate.is_file():
                path = candidate
                break
    if not path.is_file():
        raise FileNotFoundError(f"space.json not found at {target}")
    return json.loads(path.read_text(encoding="utf-8"))


def _cmd_verify(args: argparse.Namespace) -> int:
    try:
        envelope = _load_space_json_target(args.target)
        result = verify_space_doc(envelope, expected_handle=args.handle)
    except Exception as exc:  # noqa: BLE001
        result = {
            "valid": False,
            "error": str(exc),
            "handle": "",
            "pubkey": "",
            "anon_handle": "",
            "issued_at": 0,
            "config": {},
        }
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        if result["valid"]:
            print(f"VALID space.json — handle={result['handle']} anon={result['anon_handle']} issued_at={result['issued_at']}")
        else:
            print(f"INVALID space.json — {result['error']}", file=sys.stderr)
    return 0 if result["valid"] else 1


def _cmd_rotate(args: argparse.Namespace) -> int:
    recovery_key = Path(args.recovery_key)
    if not recovery_key.is_file():
        err = {"ok": False, "error": f"recovery key not found: {recovery_key}"}
        if args.json:
            print(json.dumps(err, indent=2))
        else:
            print(err["error"], file=sys.stderr)
        return 1

    new_key = Path(args.new_key) if args.new_key else DEFAULT_KEY_PATH
    try:
        if new_key.is_file() and not args.force:
            new_pub = load_pubkey_b64(new_key)
        else:
            new_key, new_pub = generate_keypair(new_key, force=args.force)
        envelope = sign_rotate_intent(
            handle=args.handle,
            recovery_key_path=recovery_key,
            new_pubkey_b64=new_pub,
        )
    except Exception as exc:  # noqa: BLE001
        err = {"ok": False, "error": str(exc)}
        if args.json:
            print(json.dumps(err, indent=2))
        else:
            print(f"Rotation failed: {exc}", file=sys.stderr)
        return 1

    out: Dict[str, Any] = {
        "ok": True,
        "handle": args.handle,
        "new_key_path": str(new_key),
        "new_pubkey": new_pub,
        "submitted": False,
        "envelope": envelope,
    }
    if args.submit:
        url = f"{args.api.rstrip('/')}/api/anon-space/rotate"
        req = urllib.request.Request(
            url,
            data=json.dumps(envelope).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json", "User-Agent": f"awspace/{__version__}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                out["submitted"] = True
                out["response"] = json.loads(raw) if raw.strip() else {"status": resp.status}
        except urllib.error.HTTPError as exc:
            out["ok"] = False
            out["status"] = exc.code
            out["error"] = exc.read().decode("utf-8", errors="replace")
        except Exception as exc:  # noqa: BLE001
            out["ok"] = False
            out["error"] = str(exc)

    if args.json:
        print(json.dumps(out, indent=2))
    else:
        if out["ok"]:
            state = "submitted" if out["submitted"] else "signed (pass --submit to POST)"
            print(f"Rotation envelope {state} for {args.handle} -> new key {new_key}")
        else:
            print(f"Rotation error: {out.get('error')}", file=sys.stderr)
    return 0 if out["ok"] else 1


def _cmd_doctor(args: argparse.Namespace) -> int:
    root = Path(args.dir)
    key_path = Path(args.key) if args.key else DEFAULT_KEY_PATH
    checks: List[Dict[str, Any]] = []

    def _add(name: str, status: str, detail: str) -> None:
        checks.append({"check": name, "status": status, "detail": detail})

    readme = root / "README.md"
    if readme.is_file():
        try:
            parsed = parse_readme(readme.read_text(encoding="utf-8"))
            title = parsed["card"].get("title") or "(untitled)"
            _add("readme", "ok", f"README.md parsed (title={title!r})")
        except Exception as exc:  # noqa: BLE001
            _add("readme", "error", f"README.md parse failed: {exc}")
    else:
        _add("readme", "error", f"README.md missing in {root}")

    cfg_path = root / "aither.config.json"
    if cfg_path.is_file():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(cfg, dict) and cfg.get("template") in TEMPLATES:
                _add("config", "ok", f"aither.config.json valid (template={cfg.get('template')})")
            else:
                _add("config", "warn", "aither.config.json has unrecognized template")
        except Exception as exc:  # noqa: BLE001
            _add("config", "error", f"aither.config.json invalid JSON: {exc}")
    else:
        try:
            resolved = resolve_space_config(root)
            _add("config", "warn", f"aither.config.json absent (defaults from README: handle={resolved['config'].get('handle')})")
        except Exception as exc:  # noqa: BLE001
            _add("config", "warn", f"aither.config.json absent ({exc})")

    if key_path.is_file():
        try:
            pub = load_pubkey_b64(key_path)
            anon = derive_anon_handle(pub)
            mode = stat.S_IMODE(os.stat(key_path).st_mode)
            if os.name != "nt" and (mode & 0o077):
                _add("signing_key", "warn", f"key readable ({anon}) at {key_path} but permissions {oct(mode)} are wider than 0o600")
            else:
                _add("signing_key", "ok", f"P-256 key ready ({anon}) at {key_path}")
        except Exception as exc:  # noqa: BLE001
            _add("signing_key", "error", f"key unreadable at {key_path}: {exc}")
    else:
        _add("signing_key", "warn", f"no signing key at {key_path} (run `awspace keygen`)")

    built_space_json = root / "dist" / "site" / "space.json"
    if built_space_json.is_file():
        try:
            env = json.loads(built_space_json.read_text(encoding="utf-8"))
            if env.get("sig"):
                vres = verify_space_doc(env)
                if vres["valid"]:
                    _add("built_space_json", "ok", f"dist/site/space.json signature verified ({vres['handle']})")
                else:
                    _add("built_space_json", "error", f"dist/site/space.json invalid: {vres['error']}")
            else:
                _add("built_space_json", "warn", "dist/site/space.json exists but is unsigned")
        except Exception as exc:  # noqa: BLE001
            _add("built_space_json", "error", f"dist/site/space.json unreadable: {exc}")
    else:
        _add("built_space_json", "warn", "dist/site/space.json not built yet (run `awspace build`)")

    for tool_name in ("git", "gh", "openssl"):
        found = shutil.which(tool_name)
        _add(f"tool:{tool_name}", "ok" if found else "warn", found or f"{tool_name} not found on PATH")

    errors = [c for c in checks if c["status"] == "error"]
    warns = [c for c in checks if c["status"] == "warn"]
    ok = len(errors) == 0
    payload = {
        "ok": ok,
        "version": __version__,
        "dir": str(root),
        "errors": len(errors),
        "warnings": len(warns),
        "checks": checks,
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        for c in checks:
            tag = c["status"].upper().ljust(5)
            print(f"[{tag}] {c['check']}: {c['detail']}")
        print(f"Summary: {'OK' if ok else 'FAILED'} ({len(checks) - len(errors) - len(warns)} ok, {len(warns)} warn, {len(errors)} error)")
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="awspace",
        description="Turn any README.md or Space template into a GitHub Pages site and AitherSpaces card.",
    )
    parser.add_argument("--version", action="version", version=f"awspace {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Scaffold a Space repo (README.md, aither.config.json, Pages workflow)")
    p_init.add_argument("dir", nargs="?", default=".", help="Target directory (default: .)")
    p_init.add_argument("--template", "-t", choices=sorted(TEMPLATES), default="readme")
    p_init.add_argument("--name", help="Space display name")
    p_init.add_argument("--tagline", help="Short description")
    p_init.add_argument("--accent", default="#5ad1ff", help="Hex accent color (#rrggbb)")
    p_init.add_argument("--handle", help="AitherSpaces handle")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing files")
    p_init.add_argument("--json", action="store_true")
    p_init.set_defaults(func=_cmd_init)

    p_build = sub.add_parser("build", help="Compile README.md + aither.config.json into a static Pages site")
    p_build.add_argument("dir", nargs="?", default=".", help="Source directory (default: .)")
    p_build.add_argument("--out", "-o", help="Output directory (default: <dir>/dist/site)")
    p_build.add_argument("--key", help="Path to P-256 PEM key (default: ~/.aither/space.key)")
    p_build.add_argument("--no-sign", action="store_true", help="Emit unsigned space.json even if a key exists")
    p_build.add_argument("--json", action="store_true")
    p_build.set_defaults(func=_cmd_build)

    p_kg = sub.add_parser("keygen", help="Generate a P-256 signing keypair for signed space.json envelopes")
    p_kg.add_argument("--key", help="Path to write PEM private key (default: ~/.aither/space.key)")
    p_kg.add_argument("--force", action="store_true", help="Overwrite an existing keypair")
    p_kg.add_argument("--json", action="store_true")
    p_kg.set_defaults(func=_cmd_keygen)

    p_card = sub.add_parser("card", help="Extract Organization / Profile Card metadata from README.md")
    p_card.add_argument("path", nargs="?", default=".", help="Directory or README.md path")
    p_card.add_argument("--json", action="store_true")
    p_card.set_defaults(func=_cmd_card)

    p_prev = sub.add_parser("preview", help="Build and serve the Space locally with CORS headers")
    p_prev.add_argument("dir", nargs="?", default=".")
    p_prev.add_argument("--host", default="127.0.0.1")
    p_prev.add_argument("--port", type=int, default=8765)
    p_prev.set_defaults(func=_cmd_preview)

    p_pub = sub.add_parser("publish", help="Enable GitHub Pages (workflow) and optionally register with AitherSpaces")
    p_pub.add_argument("dir", nargs="?", default=".")
    p_pub.add_argument("--repo", required=True, help="GitHub repo (owner/repo, e.g. Aitherium/README)")
    p_pub.add_argument("--create", action="store_true", help="Initialize git, create the GitHub repo, and push main")
    p_pub.add_argument("--register", action="store_true", help="Register space.json origin with AitherSpaces")
    p_pub.add_argument("--api", default="https://api.aitherium.com", help="AitherSpaces API base URL")
    p_pub.add_argument("--key", help="Path to P-256 PEM key for signing space.json")
    p_pub.add_argument("--dry-run", action="store_true", help="Build locally and print planned remote steps")
    p_pub.add_argument("--json", action="store_true")
    p_pub.set_defaults(func=_cmd_publish)

    p_dep = sub.add_parser("deploy", help="Package and deploy a live runnable App Space to AitherSpaces")
    p_dep.add_argument("dir", nargs="?", default=".", help="App directory containing index.html (for html-sandbox)")
    p_dep.add_argument("--handle", required=True, help="Target AitherSpaces handle (e.g. david)")
    p_dep.add_argument("--slug", required=True, help="App slug (e.g. zeal-playground)")
    p_dep.add_argument("--name", help="Display title for the App Space")
    p_dep.add_argument("--summary", default="", help="One-line description")
    p_dep.add_argument(
        "--runtime",
        choices=["html-sandbox", "a30-run", "darkmatter-3d", "external-embed", "fleet-agent"],
        default="html-sandbox",
    )
    p_dep.add_argument("--url", default="", help="Live https:// URL (for a30-run, darkmatter-3d, external-embed)")
    p_dep.add_argument("--source-url", default="", help="Optional https:// source repository URL")
    p_dep.add_argument("--tags", default="", help="Comma-separated tags")
    p_dep.add_argument("--api", default="https://spaces.aitherium.com", help="AitherSpaces API base URL")
    p_dep.add_argument("--token", help="Bearer token (defaults to AITHER_TOKEN or ~/.aither/auth.json)")
    p_dep.add_argument("--dry-run", action="store_true", help="Bundle and validate locally without uploading")
    p_dep.add_argument("--json", action="store_true")
    p_dep.set_defaults(func=_cmd_deploy)

    p_tpl = sub.add_parser("templates", help="List available AitherSpaces templates")
    p_tpl.add_argument("--json", action="store_true")
    p_tpl.set_defaults(func=_cmd_templates)

    p_ver = sub.add_parser("verify", help="Verify a signed space.json file, build dir, or live URL offline/online")
    p_ver.add_argument("target", help="Path to space.json, Space directory, or https:// URL")
    p_ver.add_argument("--handle", help="Expected Space handle (fail if mismatched)")
    p_ver.add_argument("--json", action="store_true")
    p_ver.set_defaults(func=_cmd_verify)

    p_rot = sub.add_parser("rotate", help="Generate and sign a Genesis /api/anon-space/rotate key-rotation envelope")
    p_rot.add_argument("--handle", required=True, help="Space handle to rotate")
    p_rot.add_argument("--recovery-key", required=True, help="Path to P-256 recovery PEM key")
    p_rot.add_argument("--new-key", help="Path for the new primary P-256 PEM key (default: ~/.aither/space.key)")
    p_rot.add_argument("--force", action="store_true", help="Overwrite --new-key if it already exists")
    p_rot.add_argument("--api", default="https://api.aitherium.com", help="AitherSpaces API base URL")
    p_rot.add_argument("--submit", action="store_true", help="POST the signed rotation envelope to Genesis")
    p_rot.add_argument("--json", action="store_true")
    p_rot.set_defaults(func=_cmd_rotate)

    p_doc = sub.add_parser("doctor", help="Audit Space repo config, P-256 signing key, built space.json, and CLI tools")
    p_doc.add_argument("dir", nargs="?", default=".", help="Space directory (default: .)")
    p_doc.add_argument("--key", help="Path to P-256 PEM key (default: ~/.aither/space.key)")
    p_doc.add_argument("--json", action="store_true")
    p_doc.set_defaults(func=_cmd_doctor)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
