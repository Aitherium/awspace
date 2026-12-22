"""awspace — GitHub Pages Spaces & AitherSpaces org/profile cards, zero deps."""

from __future__ import annotations

__version__ = "1.0.0"

from awspace.builder import (
    TEMPLATES,
    build_space,
    init_space,
    resolve_space_config,
)
from awspace.frontmatter import (
    extract_org_card,
    parse_readme,
    render_markdown_safe,
)
from awspace.publisher import bundle_html_app, deploy_app_space, publish_space
from awspace.signing import (
    derive_anon_handle,
    generate_keypair,
    sign_rotate_intent,
    sign_space_doc,
    verify_bytes,
    verify_space_doc,
)

__all__ = [
    "__version__",
    "TEMPLATES",
    "init_space",
    "build_space",
    "resolve_space_config",
    "parse_readme",
    "extract_org_card",
    "render_markdown_safe",
    "bundle_html_app",
    "deploy_app_space",
    "publish_space",
    "derive_anon_handle",
    "generate_keypair",
    "sign_space_doc",
    "verify_bytes",
    "verify_space_doc",
    "sign_rotate_intent",
]
