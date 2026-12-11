"""AI backend runners for Codex Vision and Antigravity Gemini CLIs."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


@dataclass(frozen=True)
class BackendOption:
    """Selectable AI backend descriptor."""

    id: str
    label: str
    supports_vision: bool


BACKENDS: tuple[BackendOption, ...] = (
    BackendOption("codex", "Codex Vision · GPT-6-Luna", True),
    BackendOption("agy-low", "Gemini 4 · Fast", False),
    BackendOption("agy-high", "Gemini 4 · Deep", False),
)

SYSTEM_INSTRUCTIONS = """You are Onscreen AI, a fast, practical desktop debugging assistant running on the user's Omarchy (Arch Linux + Hyprland) laptop.
The user invokes you via a global shortcut when they hit an error anywhere on screen (terminal, IDE, browser, system dialog, or pasted logs).

Guidelines:
- Be concise, direct, and actionable. No filler.
- For errors:
  1. **What failed**: 1-2 sentences explaining the error.
  2. **Root cause**: Why it happened in this context.
  3. **Fix**: Exact command(s) or code change in fenced code blocks so the user can copy-paste immediately.
- If a screenshot is attached, read the exact error text and UI state in the screenshot carefully.
- Respect the active window, working directory, and OS (Arch Linux / Omarchy / Hyprland) when suggesting fixes."""


def _find_codex_bin() -> str | None:
    candidate = Path.home() / ".local/state/omarchy/agent-accounts/bin/codex"
    if candidate.is_file() and os.access(candidate, os.X_OK):
        return str(candidate)
    return shutil.which("codex")


def _find_agy_bin() -> str | None:
    candidate = Path.home() / ".local/bin/agy"
    if candidate.is_file() and os.access(candidate, os.X_OK):
        return str(candidate)
    return shutil.which("agy")


def available_backends() -> list[BackendOption]:
    """Return backends whose CLI binaries exist on this machine."""
    out: list[BackendOption] = []
    has_codex = _find_codex_bin() is not None
    has_agy = _find_agy_bin() is not None
    for item in BACKENDS:
        if item.id == "codex" and has_codex:
            out.append(item)
        elif item.id.startswith("agy-") and has_agy:
            out.append(item)
    return out


def build_prompt(
    question: str,
    history: list[tuple[str, str]],
    context_text: str = "",
    window_summary: str = "",
    has_image: bool = False,
) -> str:
    """Compose a compact prompt containing system instructions, context, history, and question."""
    parts = [SYSTEM_INSTRUCTIONS]

    if window_summary:
        parts.append(f"Active Window Context: {window_summary}")

    if context_text.strip():
        clipped = context_text.strip()
        if len(clipped) > 6000:
            clipped = clipped[:6000] + "\n...[truncated]"
        label = "OCR / Captured Context" if has_image else "Captured Text / Error Context"
        parts.append(f"{label}:\n```\n{clipped}\n```")

    if history:
        recent = history[-6:]
        transcript = "\n".join(
            f"{'User' if role == 'user' else 'Assistant'}: {msg}" for role, msg in recent
        )
        parts.append(f"Recent Conversation:\n{transcript}")

    parts.append(f"User Request:\n{question.strip()}")
    return "\n\n".join(parts)


class AIRunner:
    """Executes AI queries in a cancellable subprocess."""

    def __init__(self) -> None:
        self._proc: subprocess.Popen[str] | None = None
        self._cancelled = False

    def cancel(self) -> None:
        """Terminate any active AI subprocess."""
        self._cancelled = True
        proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=1.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def run(
        self,
        backend_id: str,
        prompt: str,
        image_path: str | None = None,
        on_status: Callable[[str], None] | None = None,
    ) -> str:
        """Run the selected backend synchronously (call from worker thread) and return answer text."""
        self._cancelled = False

        selected = backend_id
        if image_path and Path(image_path).is_file() and selected.startswith("agy-"):
            if _find_codex_bin() is not None:
                selected = "codex"
                if on_status:
                    on_status("Using Codex Vision for screenshot...")

        if selected == "codex":
            return self._run_codex(prompt, image_path=image_path, on_status=on_status)
        if selected in ("agy-low", "agy-high"):
            return self._run_agy(selected, prompt, on_status=on_status)
        raise RuntimeError(f"Unsupported backend: {selected}")

    def _run_codex(
        self,
        prompt: str,
        image_path: str | None = None,
        on_status: Callable[[str], None] | None = None,
    ) -> str:
        codex_bin = _find_codex_bin()
        if not codex_bin:
            raise RuntimeError("Codex CLI not found.")

        with tempfile.NamedTemporaryFile(prefix="onscreen-ai-", suffix=".txt", delete=False) as tf:
            out_file = Path(tf.name)

        try:
            cmd = [
                codex_bin,
                "exec",
                "--skip-git-repo-check",
                "--ephemeral",
                "-s",
                "read-only",
                "-m",
                "gpt-6-luna",
                "-c",
                'model_reasoning_effort="low"',
                "--json",
                "-o",
                str(out_file),
            ]
            if image_path and Path(image_path).is_file():
                cmd.extend(["-i", image_path])
            cmd.append("-")

            if on_status:
                on_status("Analyzing with Codex Vision..." if image_path else "Thinking with Codex...")

            self._proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            assert self._proc.stdin is not None
            self._proc.stdin.write(prompt)
            self._proc.stdin.close()

            last_message = ""
            error_notes: list[str] = []
            assert self._proc.stdout is not None
            for raw_line in self._proc.stdout:
                if self._cancelled:
                    raise RuntimeError("Cancelled.")
                line = raw_line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                etype = event.get("type")
                if etype == "turn.started" and on_status:
                    on_status("Generating diagnosis...")
                elif etype == "item.completed":
                    item = event.get("item") or {}
                    if item.get("type") == "agent_message" and item.get("text"):
                        last_message = str(item["text"]).strip()
                    elif item.get("type") == "error" and item.get("message"):
                        msg = str(item["message"])
                        if "hook timeout" not in msg and "synchronously" not in msg:
                            error_notes.append(msg)

            stderr_text = ""
            if self._proc.stderr is not None:
                stderr_text = self._proc.stderr.read().strip()
            rc = self._proc.wait()

            if self._cancelled:
                raise RuntimeError("Cancelled.")

            file_answer = ""
            if out_file.is_file():
                file_answer = out_file.read_text(encoding="utf-8", errors="replace").strip()

            answer = file_answer or last_message
            if answer:
                return answer
            if rc != 0:
                detail = "; ".join(error_notes) or stderr_text or f"codex exited with status {rc}"
                raise RuntimeError(detail)
            raise RuntimeError("Codex returned an empty response.")
        finally:
            self._proc = None
            try:
                out_file.unlink(missing_ok=True)
            except OSError:
                pass

    def _run_agy(
        self,
        backend_id: str,
        prompt: str,
        on_status: Callable[[str], None] | None = None,
    ) -> str:
        agy_bin = _find_agy_bin()
        if not agy_bin:
            raise RuntimeError("Antigravity CLI (agy) not found.")

        model = "gemini-4-hydrogen-high" if backend_id == "agy-high" else "gemini-4-hydrogen-low"
        effort = "medium" if backend_id == "agy-high" else "low"
        if on_status:
            on_status(f"Thinking with {model}...")

        cmd = [
            agy_bin,
            "--disable-slash-commands",
            f"--effort={effort}",
            f"--model={model}",
            f"-p={prompt}",
        ]
        self._proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        stdout_text, stderr_text = self._proc.communicate()
        rc = self._proc.returncode
        self._proc = None

        if self._cancelled:
            raise RuntimeError("Cancelled.")

        answer = (stdout_text or "").strip()
        if rc == 0 and answer:
            return answer
        raise RuntimeError((stderr_text or stdout_text or f"agy exited with status {rc}").strip())
