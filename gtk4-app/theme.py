"""Theme loader and dynamic GTK4 CSS generator matching Omarchy's active theme."""

from __future__ import annotations

import tomllib
from pathlib import Path

COLORS_PATH = Path.home() / ".local/state/omarchy/current/theme/colors.toml"

DEFAULT_COLORS = {
    "mode": "dark",
    "accent": "#7aa2f7",
    "selection": "#292e42",
    "muted": "#414868",
    "background": "#1a1b26",
    "dark_background": "#13141c",
    "darker_background": "#0e0e14",
    "lighter_background": "#24283b",
    "foreground": "#a9b1d6",
    "dark_foreground": "#565f89",
    "light_foreground": "#b4bee6",
    "bright_foreground": "#c0caf5",
    "red": "#f7768e",
    "yellow": "#e0af68",
    "orange": "#eb927b",
    "green": "#9ece6a",
    "cyan": "#449dab",
    "blue": "#7aa2f7",
    "magenta": "#ad8ee6",
}


def load_theme_colors() -> dict[str, str]:
    """Load Omarchy's active theme colors.toml with safe fallbacks."""
    colors = dict(DEFAULT_COLORS)
    try:
        if COLORS_PATH.is_file():
            with COLORS_PATH.open("rb") as fh:
                parsed = tomllib.load(fh)
            for key, value in parsed.items():
                if isinstance(value, str) and value.strip():
                    colors[key] = value.strip()
    except Exception:
        pass
    return colors


def build_css(colors: dict[str, str] | None = None) -> str:
    """Build GTK4 CSS string styled to match Omarchy's current theme."""
    c = colors or load_theme_colors()
    bg = c["background"]
    dark_bg = c["dark_background"]
    darker_bg = c["darker_background"]
    light_bg = c["lighter_background"]
    fg = c["foreground"]
    bright_fg = c["bright_foreground"]
    dim_fg = c["dark_foreground"]
    accent = c["accent"]
    muted = c["muted"]
    red = c["red"]
    green = c["green"]
    yellow = c["yellow"]

    return f"""
    window.onscreen-ai-window {{
        background-color: transparent;
    }}

    .ai-shell {{
        background-color: alpha({bg}, 0.96);
        color: {fg};
        border: 1px solid alpha({accent}, 0.45);
        border-radius: 14px;
    }}

    .ai-header {{
        background-color: alpha({dark_bg}, 0.92);
        border-bottom: 1px solid alpha({muted}, 0.45);
        border-top-left-radius: 13px;
        border-top-right-radius: 13px;
        padding: 10px 14px;
    }}

    .ai-title {{
        color: {bright_fg};
        font-weight: 700;
        font-size: 14px;
    }}

    .ai-subtitle {{
        color: {dim_fg};
        font-size: 11px;
    }}

    .ai-toolbar {{
        background-color: alpha({dark_bg}, 0.55);
        border-bottom: 1px solid alpha({muted}, 0.30);
        padding: 8px 14px;
    }}

    .pill-btn {{
        background-color: alpha({light_bg}, 0.85);
        color: {bright_fg};
        border: 1px solid alpha({muted}, 0.55);
        border-radius: 8px;
        padding: 5px 10px;
        font-size: 12px;
        font-weight: 600;
        min-height: 28px;
    }}

    .pill-btn:hover {{
        background-color: alpha({accent}, 0.22);
        border-color: alpha({accent}, 0.75);
    }}

    .pill-btn.primary {{
        background-color: {accent};
        color: {darker_bg};
        border-color: {accent};
    }}

    .pill-btn.primary:hover {{
        background-color: alpha({accent}, 0.88);
    }}

    .pill-btn.danger {{
        color: {red};
        border-color: alpha({red}, 0.45);
    }}

    .icon-btn {{
        background-color: transparent;
        color: {fg};
        border: 1px solid transparent;
        border-radius: 7px;
        padding: 4px 8px;
        min-height: 26px;
    }}

    .icon-btn:hover {{
        background-color: alpha({light_bg}, 0.9);
        border-color: alpha({muted}, 0.5);
    }}

    .context-card {{
        background-color: alpha({dark_bg}, 0.90);
        border: 1px solid alpha({accent}, 0.35);
        border-radius: 10px;
        margin: 8px 14px 0 14px;
        padding: 8px 10px;
    }}

    .context-badge {{
        color: {accent};
        font-weight: 700;
        font-size: 11px;
    }}

    .context-preview {{
        color: {dim_fg};
        font-family: monospace;
        font-size: 11px;
    }}

    .chat-scroll {{
        background-color: transparent;
    }}

    .msg-user {{
        background-color: alpha({accent}, 0.16);
        border: 1px solid alpha({accent}, 0.35);
        border-radius: 12px;
        padding: 10px 12px;
    }}

    .msg-ai {{
        background-color: alpha({light_bg}, 0.65);
        border: 1px solid alpha({muted}, 0.40);
        border-radius: 12px;
        padding: 10px 12px;
    }}

    .msg-error {{
        background-color: alpha({red}, 0.14);
        border: 1px solid alpha({red}, 0.45);
        border-radius: 12px;
        padding: 10px 12px;
    }}

    .msg-role {{
        font-size: 11px;
        font-weight: 700;
        color: {dim_fg};
    }}

    .msg-role.ai {{
        color: {accent};
    }}

    .msg-role.err {{
        color: {red};
    }}

    .msg-body {{
        color: {bright_fg};
        font-size: 13px;
    }}

    .code-card {{
        background-color: {darker_bg};
        border: 1px solid alpha({muted}, 0.55);
        border-radius: 8px;
        padding: 8px 10px;
    }}

    .code-header {{
        color: {dim_fg};
        font-size: 11px;
        font-family: monospace;
    }}

    .code-body {{
        color: {green};
        font-family: monospace;
        font-size: 12px;
    }}

    .composer-box {{
        background-color: alpha({dark_bg}, 0.92);
        border-top: 1px solid alpha({muted}, 0.45);
        border-bottom-left-radius: 13px;
        border-bottom-right-radius: 13px;
        padding: 10px 14px 12px 14px;
    }}

    .prompt-frame {{
        background-color: {darker_bg};
        border: 1px solid alpha({muted}, 0.65);
        border-radius: 10px;
        padding: 6px 10px;
    }}

    .prompt-frame:focus-within {{
        border-color: {accent};
    }}

    textview.prompt-input {{
        background-color: transparent;
        color: {bright_fg};
        font-size: 13px;
    }}

    textview.prompt-input text {{
        background-color: transparent;
        color: {bright_fg};
    }}

    .chip-btn {{
        background-color: alpha({light_bg}, 0.70);
        color: {fg};
        border: 1px solid alpha({muted}, 0.45);
        border-radius: 999px;
        padding: 2px 10px;
        font-size: 11px;
        min-height: 22px;
    }}

    .chip-btn:hover {{
        background-color: alpha({accent}, 0.20);
        border-color: {accent};
        color: {bright_fg};
    }}

    .status-dot {{
        color: {yellow};
        font-size: 12px;
        font-weight: 600;
    }}

    .empty-state {{
        color: {dim_fg};
    }}

    .empty-title {{
        color: {bright_fg};
        font-size: 16px;
        font-weight: 700;
    }}
    """
