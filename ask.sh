#!/usr/bin/env python3
"""Minimal streaming JSON runner for Onscreen AI using Codex CLI."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SYSTEM_PROMPT = """You are Onscreen AI inside the user's Omarchy (Arch Linux + Hyprland) desktop.
Give fast, practical debugging answers with zero filler:
1. Briefly state what failed and why.
2. Give the exact fix or shell command in a fenced code block."""


def find_codex() -> str | None:
    candidate = Path.home() / ".local/state/omarchy/agent-accounts/bin/codex"
    if candidate.is_file() and os.access(candidate, os.X_OK):
        return str(candidate)
    return shutil.which("codex")


def emit(obj: dict) -> None:
    print(json.dumps(obj), flush=True)


def main() -> int:
    raw = sys.stdin.read().strip()
    if not raw:
        emit({"error": "Empty request."})
        return 1
    req = json.loads(raw)

    question = str(req.get("question") or "").strip()
    image = str(req.get("image") or "").strip()
    context = str(req.get("context") or "").strip()
    window = str(req.get("window") or "").strip()
    history = req.get("history") or []

    codex_bin = find_codex()
    if not codex_bin:
        emit({"error": "Codex CLI not found."})
        return 1

    parts = [SYSTEM_PROMPT]
    if window:
        parts.append(f"Active window: {window}")
    if context:
        clipped = context[:6000] + ("\n...[truncated]" if len(context) > 6000 else "")
        parts.append(f"Captured context:\n```\n{clipped}\n```")
    if history:
        turns = "\n".join(
            f"{'User' if t.get('role') == 'user' else 'Assistant'}: {t.get('text', '')}"
            for t in history[-6:]
        )
        parts.append(f"Recent conversation:\n{turns}")
    parts.append(f"Question:\n{question}")
    prompt = "\n\n".join(parts)

    has_image = bool(image and Path(image).is_file())
    effort = "low" if has_image else "none"

    with tempfile.NamedTemporaryFile(prefix="onscreen-ai-", suffix=".txt", delete=False) as tf:
        out_path = Path(tf.name)

    try:
        cmd = [
            codex_bin,
            "exec",
            "--skip-git-repo-check",
            "--ephemeral",
            "--ignore-user-config",
            "--ignore-rules",
            "--disable",
            "hooks",
            "-s",
            "read-only",
            "-m",
            "gpt-6-luna",
            "-c",
            f'model_reasoning_effort="{effort}"',
            "-c",
            'approval_policy="never"',
            "--json",
            "-o",
            str(out_path),
        ]
        if has_image:
            cmd.extend(["-i", image])
        cmd.append("-")

        emit({"status": "Analyzing screen…" if has_image else "Thinking…"})
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        assert proc.stdin is not None
        proc.stdin.write(prompt)
        proc.stdin.close()

        last_msg = ""
        errors: list[str] = []
        assert proc.stdout is not None
        for line in proc.stdout:
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            etype = ev.get("type")
            if etype == "turn.started":
                emit({"status": "Generating fix…"})
            elif etype == "item.completed":
                item = ev.get("item") or {}
                if item.get("type") == "agent_message" and item.get("text"):
                    last_msg = str(item["text"]).strip()
                elif item.get("type") == "error" and item.get("message"):
                    errors.append(str(item["message"]))

        stderr_text = proc.stderr.read().strip() if proc.stderr else ""
        rc = proc.wait()

        answer = ""
        if out_path.is_file():
            answer = out_path.read_text(encoding="utf-8", errors="replace").strip()
        answer = answer or last_msg

        if answer:
            emit({"done": True, "answer": answer})
            return 0
        detail = "; ".join(errors) or stderr_text or f"codex exited {rc}"
        emit({"error": detail})
        return 1
    finally:
        try:
            out_path.unlink(missing_ok=True)
        except OSError:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
