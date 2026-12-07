"""CLI entrypoint for awspace."""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import sys
from pathlib import Path
from typing import List, Optional

from awspace import __version__
from awspace.builder import TEMPLATES, build_space, init_space
from awspace.frontmatter import parse_readme
from awspace.publisher import publish_space
from awspace.signing import DEFAULT_KEY_PATH, derive_anon_handle, generate_keypair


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


def _cmd_templates(args: argparse.Namespace) -> int:
    if args.json:
        print(json.dumps(TEMPLATES, indent=2))
    else:
        for tid, info in TEMPLATES.items():
            print(f"  {tid:<14} {info['description']} ({info['repo']})")
    return 0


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
    p_pub.add_argument("--api", default="https://portal.aitherium.com", help="AitherSpaces API base URL")
    p_pub.add_argument("--key", help="Path to P-256 PEM key for signing space.json")
    p_pub.add_argument("--dry-run", action="store_true", help="Build locally and print planned remote steps")
    p_pub.add_argument("--json", action="store_true")
    p_pub.set_defaults(func=_cmd_publish)

    p_tpl = sub.add_parser("templates", help="List available AitherSpaces templates")
    p_tpl.add_argument("--json", action="store_true")
    p_tpl.set_defaults(func=_cmd_templates)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
