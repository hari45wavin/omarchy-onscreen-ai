"""Screen region, active window, clipboard, and system error capture utilities."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

CACHE_DIR = Path.home() / ".cache/onscreen-ai"
MAX_CACHED_IMAGES = 20


@dataclass
class CaptureResult:
    """Captured context ready to attach to an AI prompt."""

    source: str  # "region", "window", "clipboard", "journal"
    image_path: str | None = None
    text: str = ""
    window_summary: str = ""
    cancelled: bool = False
    error: str = ""


def _ensure_cache_dir() -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    pngs = sorted(CACHE_DIR.glob("capture-*.png"), key=lambda p: p.stat().st_mtime)
    for stale in pngs[:-MAX_CACHED_IMAGES]:
        try:
            stale.unlink()
        except OSError:
            pass
    return CACHE_DIR


def _new_capture_path() -> Path:
    _ensure_cache_dir()
    return CACHE_DIR / f"capture-{int(time.time() * 1000)}.png"


def get_active_window_info() -> dict[str, str]:
    """Read active Hyprland window metadata and working directory when available."""
    info: dict[str, str] = {}
    if not shutil.which("hyprctl"):
        return info
    try:
        proc = subprocess.run(
            ["hyprctl", "activewindow", "-j"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return info
        data = json.loads(proc.stdout)
        if not isinstance(data, dict) or not data.get("address"):
            return info
        info["class"] = str(data.get("class") or "")
        info["title"] = str(data.get("title") or "")
        at = data.get("at") or []
        size = data.get("size") or []
        if len(at) == 2 and len(size) == 2 and int(size[0]) > 0 and int(size[1]) > 0:
            info["geometry"] = f"{int(at[0])},{int(at[1])} {int(size[0])}x{int(size[1])}"
        pid = data.get("pid")
        if pid:
            cwd_link = Path(f"/proc/{int(pid)}/cwd")
            if cwd_link.exists():
                info["cwd"] = os.path.realpath(cwd_link)
    except Exception:
        pass
    return info


def format_window_summary(info: dict[str, str]) -> str:
    """Format window metadata into a compact human-readable label."""
    if not info:
        return ""
    app_cls = info.get("class", "").strip()
    title = info.get("title", "").strip()
    cwd = info.get("cwd", "").strip()
    parts = [p for p in (app_cls, title) if p]
    summary = " · ".join(parts)
    if len(summary) > 72:
        summary = summary[:69] + "..."
    if cwd:
        summary = f"{summary} ({cwd})" if summary else cwd
    return summary


def copy_to_clipboard(text: str) -> bool:
    """Copy text to the Wayland clipboard using wl-copy."""
    if not shutil.which("wl-copy"):
        return False
    try:
        proc = subprocess.run(
            ["wl-copy"],
            input=text,
            text=True,
            timeout=2,
            check=False,
        )
        return proc.returncode == 0
    except Exception:
        return False
