"""Lightweight Markdown-to-Pango segmenter for GTK4 labels and copyable code cards."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

_FENCE_RE = re.compile(r"```([a-zA-Z0-9_+-]*)\n(.*?)```", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
_ITALIC_RE = re.compile(r"(?<!\*)\*(?!\*)([^*\n]+?)(?<!\*)\*(?!\*)")
_HEADING_RE = re.compile(r"^(#{1,4})\s+(.*)$")


@dataclass
class Segment:
    """A parsed block of either prose text or fenced code."""

    kind: str  # "text" or "code"
    content: str
    lang: str = ""


def split_markdown(md: str) -> list[Segment]:
    """Split markdown text into alternating text and fenced code segments."""
    segments: list[Segment] = []
    pos = 0
    for match in _FENCE_RE.finditer(md):
        if match.start() > pos:
            before = md[pos : match.start()].strip()
            if before:
                segments.append(Segment(kind="text", content=before))
        lang = (match.group(1) or "code").strip()
        code = match.group(2).rstrip("\n")
        segments.append(Segment(kind="code", content=code, lang=lang))
        pos = match.end()

    tail = md[pos:].strip()
    if tail:
        segments.append(Segment(kind="text", content=tail))

    if not segments and md.strip():
        segments.append(Segment(kind="text", content=md.strip()))
    return segments


def _format_inline_pango(line: str) -> str:
    """Convert inline markdown in a single escaped line into safe Pango markup."""
    placeholders: list[str] = []

    def stash_code(match: re.Match[str]) -> str:
        idx = len(placeholders)
        escaped = html.escape(match.group(1), quote=False)
        placeholders.append(f"<tt><b>{escaped}</b></tt>")
        return f"\x00CODE{idx}\x00"

    working = _INLINE_CODE_RE.sub(stash_code, line)
    working = html.escape(working, quote=False)
    working = _BOLD_RE.sub(r"<b>\1</b>", working)
    working = _ITALIC_RE.sub(r"<i>\1</i>", working)

    for idx, snippet in enumerate(placeholders):
        working = working.replace(f"\x00CODE{idx}\x00", snippet)
    return working


def to_pango_markup(text: str) -> str:
    """Convert a prose markdown block into valid Pango markup."""
    out_lines: list[str] = []
    for raw_line in text.splitlines():
        heading = _HEADING_RE.match(raw_line)
        if heading:
            body = _format_inline_pango(heading.group(2).strip())
            out_lines.append(f"<b>{body}</b>")
            continue
        stripped = raw_line.lstrip()
        if stripped.startswith("- ") or stripped.startswith("* "):
            indent = raw_line[: len(raw_line) - len(stripped)]
            body = _format_inline_pango(stripped[2:])
            out_lines.append(f"{html.escape(indent, quote=False)}• {body}")
            continue
        out_lines.append(_format_inline_pango(raw_line))
    return "\n".join(out_lines)
