"""awspace — GitHub Pages Spaces & AitherSpaces org/profile cards, zero deps."""

from __future__ import annotations

__version__ = "0.1.0"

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

__all__ = [
    "__version__",
    "TEMPLATES",
    "init_space",
    "build_space",
    "resolve_space_config",
    "parse_readme",
    "extract_org_card",
    "render_markdown_safe",
]
