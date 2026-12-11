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


def run_ocr(image_path: str) -> str:
    """Extract text from a PNG screenshot using Tesseract OCR."""
    if not image_path or not Path(image_path).is_file():
        return ""
    if not shutil.which("tesseract"):
        return ""
    try:
        proc = subprocess.run(
            [
                "tesseract",
                image_path,
                "stdout",
                "--oem",
                "1",
                "--psm",
                "6",
                "-l",
                os.environ.get("OMARCHY_OCR_LANGS", "eng"),
                "--dpi",
                "300",
                "-c",
                "preserve_interword_spaces=1",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    except Exception:
        pass
    return ""


def capture_region(win_info: dict[str, str] | None = None) -> CaptureResult:
    """Freeze screen briefly, let the user select a region with slurp, capture and OCR it."""
    if not shutil.which("slurp") or not shutil.which("grim"):
        return CaptureResult(source="region", error="Missing slurp or grim for screen capture.")

    win_info = win_info if win_info is not None else get_active_window_info()
    freezer = None
    try:
        if shutil.which("hyprpicker"):
            freezer = subprocess.Popen(
                ["hyprpicker", "-r", "-z"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            time.sleep(0.12)

        sel = subprocess.run(
            ["slurp"],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        geometry = sel.stdout.strip()
        if sel.returncode != 0 or not geometry:
            return CaptureResult(source="region", cancelled=True)

        out_path = _new_capture_path()
        grim_proc = subprocess.run(
            ["grim", "-g", geometry, str(out_path)],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if grim_proc.returncode != 0 or not out_path.is_file():
            return CaptureResult(
                source="region",
                error=grim_proc.stderr.strip() or "Failed to capture region with grim.",
            )
    finally:
        if freezer is not None:
            try:
                freezer.terminate()
                freezer.wait(timeout=1)
            except Exception:
                try:
                    freezer.kill()
                except Exception:
                    pass

    ocr = run_ocr(str(out_path))
    return CaptureResult(
        source="region",
        image_path=str(out_path),
        text=ocr,
        window_summary=format_window_summary(win_info),
    )


def capture_window(win_info: dict[str, str] | None = None) -> CaptureResult:
    """Capture the active Hyprland window geometry and run OCR."""
    if not shutil.which("grim"):
        return CaptureResult(source="window", error="Missing grim for window capture.")

    win_info = win_info if win_info is not None else get_active_window_info()
    geometry = win_info.get("geometry", "")
    if not geometry:
        return CaptureResult(source="window", error="No active window geometry found.")

    out_path = _new_capture_path()
    grim_proc = subprocess.run(
        ["grim", "-g", geometry, str(out_path)],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    if grim_proc.returncode != 0 or not out_path.is_file():
        return CaptureResult(
            source="window",
            error=grim_proc.stderr.strip() or "Failed to capture active window.",
        )

    ocr = run_ocr(str(out_path))
    return CaptureResult(
        source="window",
        image_path=str(out_path),
        text=ocr,
        window_summary=format_window_summary(win_info),
    )


def capture_clipboard() -> CaptureResult:
    """Read copied text or image from the Wayland clipboard."""
    if not shutil.which("wl-paste"):
        return CaptureResult(source="clipboard", error="Missing wl-paste.")

    types_proc = subprocess.run(
        ["wl-paste", "--list-types"],
        capture_output=True,
        text=True,
        timeout=2,
        check=False,
    )
    types = [line.strip() for line in types_proc.stdout.splitlines() if line.strip()]

    for mime in ("image/png", "image/jpeg", "image/webp"):
        if mime in types:
            out_path = _new_capture_path()
            img_proc = subprocess.run(
                ["wl-paste", "--type", mime],
                capture_output=True,
                timeout=5,
                check=False,
            )
            if img_proc.returncode == 0 and img_proc.stdout:
                out_path.write_bytes(img_proc.stdout)
                ocr = run_ocr(str(out_path))
                return CaptureResult(source="clipboard", image_path=str(out_path), text=ocr)

    txt_proc = subprocess.run(
        ["wl-paste", "--no-newline"],
        capture_output=True,
        text=True,
        timeout=2,
        check=False,
    )
    text = txt_proc.stdout.strip()
    if not text:
        return CaptureResult(source="clipboard", error="Clipboard is empty.")
    return CaptureResult(source="clipboard", text=text)


def capture_recent_logs() -> CaptureResult:
    """Grab recent high-priority user/system journal error lines."""
    if not shutil.which("journalctl"):
        return CaptureResult(source="journal", error="journalctl not found.")
    proc = subprocess.run(
        ["journalctl", "--user", "-p", "err..emerg", "-n", "35", "--no-pager", "-o", "short-iso"],
        capture_output=True,
        text=True,
        timeout=4,
        check=False,
    )
    lines = proc.stdout.strip()
    if not lines or lines == "-- No entries --":
        proc = subprocess.run(
            ["journalctl", "-p", "err..emerg", "-n", "35", "--no-pager", "-o", "short-iso"],
            capture_output=True,
            text=True,
            timeout=4,
            check=False,
        )
        lines = proc.stdout.strip()
    if not lines or lines == "-- No entries --":
        return CaptureResult(source="journal", error="No recent error entries in journalctl.")
    return CaptureResult(source="journal", text=lines)
