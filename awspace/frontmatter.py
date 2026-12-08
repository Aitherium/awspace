"""Zero-dependency YAML frontmatter parser, Org Card extractor, and XSS-safe Markdown renderer.

Any ``README.md`` (with or without YAML frontmatter) becomes both a static
GitHub Pages Space and an AitherSpaces Organization / Profile Card.
"""

from __future__ import annotations

import html
import re
from typing import Any, Dict, List, Tuple

_FRONTMATTER_RE = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
_HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_SAFE_URL_RE = re.compile(r"^(?:https?://|/|\./|\.\./|#)", re.IGNORECASE)
_BADGE_IMG_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")


def _parse_scalar(raw: str) -> Any:
    val = raw.strip()
    if not val:
        return ""
    if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
        return val[1:-1]
    low = val.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low in ("null", "~"):
        return None
    if re.fullmatch(r"-?\d+", val):
        return int(val)
    if re.fullmatch(r"-?\d+\.\d+", val):
        return float(val)
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(item) for item in inner.split(",")]
    return val


def parse_frontmatter(text: str) -> Tuple[Dict[str, Any], str]:
    """Split optional ``---`` YAML frontmatter from a Markdown document.

    Supports flat key/value pairs, inline lists ``[a, b]``, simple ``- item``
    block lists, and 1-level lists of mappings (e.g. ``managed_agents`` /
    ``experiences``) without requiring PyYAML.
    """
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return {}, text

    raw_yaml = match.group(1)
    body = text[match.end() :]
    meta: Dict[str, Any] = {}
    current_list_key: str | None = None

    for line in raw_yaml.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if stripped.startswith("- ") and current_list_key is not None:
            item_raw = stripped[2:].strip()
            if ":" in item_raw and not item_raw.startswith(("http://", "https://", '"', "'")):
                k, _, v = item_raw.partition(":")
                meta.setdefault(current_list_key, []).append({k.strip(): _parse_scalar(v)})
            else:
                meta.setdefault(current_list_key, []).append(_parse_scalar(item_raw))
            continue
        if indent >= 2 and current_list_key is not None and ":" in stripped:
            items = meta.get(current_list_key)
            if isinstance(items, list) and items and isinstance(items[-1], dict):
                k, _, v = stripped.partition(":")
                if k.strip():
                    items[-1][k.strip()] = _parse_scalar(v)
                continue
        if ":" in line:
            key, _, rest = line.partition(":")
            key = key.strip()
            if not key:
                continue
            val = rest.strip()
            if not val:
                meta[key] = []
                current_list_key = key
            else:
                meta[key] = _parse_scalar(val)
                current_list_key = None

    return meta, body


def parse_readme(text: str) -> Dict[str, Any]:
    """Parse a README.md into frontmatter, markdown body, and org-card fields."""
    meta, body = parse_frontmatter(text)
    card = extract_org_card(meta, body)
    return {
        "frontmatter": meta,
        "body": body,
        "card": card,
    }


def sanitize_accent_color(value: Any, default: str = "#5ad1ff") -> str:
    """Return a valid hex color or the default."""
    s = str(value or "").strip()
    return s if _HEX_COLOR_RE.match(s) else default


def _safe_href(url: str) -> str:
    cleaned = url.strip()
    if _SAFE_URL_RE.match(cleaned):
        return html.escape(cleaned, quote=True)
    return "#"


def _strip_inline_markdown(line: str) -> str:
    text = _BADGE_IMG_RE.sub("", line)
    text = _LINK_RE.sub(r"\1", text)
    text = re.sub(r"[`*_~]+", "", text)
    return " ".join(text.split()).strip()


def extract_org_card(meta: Dict[str, Any], body: str) -> Dict[str, Any]:
    """Extract Hugging Face–style Organization / Profile Card metadata from README.md."""
    title = str(meta.get("title") or meta.get("name") or "").strip()
    tagline = str(meta.get("tagline") or meta.get("short_description") or meta.get("description") or "").strip()
    badges: List[Dict[str, str]] = []
    paragraphs: List[str] = []

    in_code = False
    for raw_line in body.splitlines():
        line = raw_line.strip()
        if line.startswith("```"):
            in_code = not in_code
            continue
        if in_code or not line:
            continue

        h_match = _HEADING_RE.match(line)
        if h_match:
            if not title and len(h_match.group(1)) == 1:
                title = _strip_inline_markdown(h_match.group(2))
            continue

        for alt, src in _BADGE_IMG_RE.findall(line):
            if _SAFE_URL_RE.match(src):
                badges.append({"alt": alt.strip(), "src": src.strip()})

        plain = _strip_inline_markdown(line)
        if plain and not line.startswith(("|", "---", ">", "- ", "* ")):
            paragraphs.append(plain)

    if not tagline and paragraphs:
        tagline = paragraphs[0][:220]

    summary = " ".join(paragraphs[:2])[:400] if paragraphs else tagline
    template = str(meta.get("template") or meta.get("sdk") or "readme").strip().lower()
    if template == "static":
        template = "readme"

    return {
        "title": title or "Aither Space",
        "tagline": tagline,
        "summary": summary,
        "accentColor": sanitize_accent_color(meta.get("accentColor") or meta.get("colorFrom")),
        "handle": str(meta.get("handle") or "").strip(),
        "template": template,
        "emoji": str(meta.get("emoji") or "").strip(),
        "badges": badges[:12],
        "tags": list(meta.get("tags") or []) if isinstance(meta.get("tags"), list) else [],
        "audience": str(meta.get("audience") or "developer").strip().lower()
        if str(meta.get("audience") or "").strip().lower() in ("casual", "family", "business", "developer", "edu", "gov")
        else "developer",
        "workspace_id": str(meta.get("workspace_id") or "").strip(),
        "academy_id": str(meta.get("academy_id") or "").strip(),
        "classroom_id": str(meta.get("classroom_id") or "").strip(),
        "enclave_id": str(meta.get("enclave_id") or "").strip(),
        "town_parcel": str(meta.get("town_parcel") or "").strip(),
        "openaw_project": str(meta.get("openaw_project") or "").strip(),
        "aionyn_feed": bool(meta.get("aionyn_feed", False)),
        "relay_channels": [
            str(c).strip() for c in (meta.get("relay_channels") or []) if isinstance(c, str) and c.strip()
        ] if isinstance(meta.get("relay_channels"), list) else [],
        "shadowbroker_topics": [
            str(t).strip() for t in (meta.get("shadowbroker_topics") or []) if isinstance(t, str) and t.strip()
        ] if isinstance(meta.get("shadowbroker_topics"), list) else [],
        "managed_agents": [
            dict(a) for a in (meta.get("managed_agents") or []) if isinstance(a, dict) and a.get("slug")
        ] if isinstance(meta.get("managed_agents"), list) else [],
        "experiences": [
            dict(e) for e in (meta.get("experiences") or []) if isinstance(e, dict) and e.get("slug")
        ] if isinstance(meta.get("experiences"), list) else [],
    }


def _render_inline(text: str) -> str:
    """Render inline Markdown safely — raw HTML is escaped first."""
    # Extract inline code spans before escaping so backtick contents stay verbatim.
    code_tokens: List[str] = []

    def _stash_code(match: re.Match[str]) -> str:
        idx = len(code_tokens)
        code_tokens.append(f"<code>{html.escape(match.group(1))}</code>")
        return f"\x00CODE{idx}\x00"

    work = re.sub(r"`([^`]+)`", _stash_code, text)
    work = html.escape(work, quote=False)

    # Images (badges / diagrams) — only safe URLs.
    def _render_img(match: re.Match[str]) -> str:
        alt = html.escape(match.group(1), quote=True)
        src = _safe_href(match.group(2))
        if src == "#":
            return alt
        return f'<img src="{src}" alt="{alt}" loading="lazy" />'

    work = _BADGE_IMG_RE.sub(_render_img, work)

    # Links — only safe URLs.
    def _render_link(match: re.Match[str]) -> str:
        label = match.group(1)
        href = _safe_href(match.group(2))
        target = ' target="_blank" rel="noopener noreferrer"' if href.startswith(("http://", "https://")) else ""
        return f'<a href="{href}"{target}>{label}</a>'

    work = _LINK_RE.sub(_render_link, work)
    work = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", work)
    work = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", work)

    for idx, token in enumerate(code_tokens):
        work = work.replace(f"\x00CODE{idx}\x00", token)
    return work


def render_markdown_safe(markdown_text: str) -> str:
    """Render a Markdown document to safe HTML (no raw HTML passthrough)."""
    lines = markdown_text.splitlines()
    out: List[str] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # Fenced code block
        if stripped.startswith("```"):
            lang = re.sub(r"[^a-zA-Z0-9_-]", "", stripped[3:].strip())
            code_lines: List[str] = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            if i < n:
                i += 1
            cls = f' class="lang-{lang}"' if lang else ""
            out.append(f"<pre><code{cls}>{html.escape(chr(10).join(code_lines))}</code></pre>")
            continue

        # Heading
        h_match = _HEADING_RE.match(stripped)
        if h_match:
            level = len(h_match.group(1))
            out.append(f"<h{level}>{_render_inline(h_match.group(2).strip())}</h{level}>")
            i += 1
            continue

        # Horizontal rule
        if re.fullmatch(r"(?:---+|\*\*\*+|___+)", stripped):
            out.append("<hr />")
            i += 1
            continue

        # Blockquote
        if stripped.startswith(">"):
            quote_lines: List[str] = []
            while i < n and lines[i].strip().startswith(">"):
                quote_lines.append(lines[i].strip().lstrip(">").strip())
                i += 1
            out.append(f"<blockquote><p>{_render_inline(' '.join(quote_lines))}</p></blockquote>")
            continue

        # Markdown table (header | separator | rows)
        if "|" in stripped and i + 1 < n and re.fullmatch(r"[\s|:-]+", lines[i + 1].strip()) and "-" in lines[i + 1]:
            headers = [c.strip() for c in stripped.strip("|").split("|")]
            i += 2
            rows: List[List[str]] = []
            while i < n and "|" in lines[i].strip() and lines[i].strip():
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            thead = "".join(f"<th>{_render_inline(h)}</th>" for h in headers)
            tbody = "".join(
                "<tr>" + "".join(f"<td>{_render_inline(c)}</td>" for c in row) + "</tr>"
                for row in rows
            )
            out.append(f'<div class="table-wrap"><table><thead><tr>{thead}</tr></thead><tbody>{tbody}</tbody></table></div>')
            continue

        # Unordered list
        if re.match(r"^[-*+]\s+", stripped):
            items: List[str] = []
            while i < n and re.match(r"^[-*+]\s+", lines[i].strip()):
                items.append(re.sub(r"^[-*+]\s+", "", lines[i].strip()))
                i += 1
            lis = "".join(f"<li>{_render_inline(item)}</li>" for item in items)
            out.append(f"<ul>{lis}</ul>")
            continue

        # Ordered list
        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < n and re.match(r"^\d+\.\s+", lines[i].strip()):
                items.append(re.sub(r"^\d+\.\s+", "", lines[i].strip()))
                i += 1
            lis = "".join(f"<li>{_render_inline(item)}</li>" for item in items)
            out.append(f"<ol>{lis}</ol>")
            continue

        # Paragraph
        para_lines: List[str] = []
        while i < n:
            cur = lines[i].strip()
            if (
                not cur
                or cur.startswith("```")
                or cur.startswith(">")
                or _HEADING_RE.match(cur)
                or re.match(r"^[-*+]\s+", cur)
                or re.match(r"^\d+\.\s+", cur)
                or re.fullmatch(r"(?:---+|\*\*\*+|___+)", cur)
            ):
                break
            para_lines.append(cur)
            i += 1
        out.append(f"<p>{_render_inline(' '.join(para_lines))}</p>")

    return "\n".join(out)
