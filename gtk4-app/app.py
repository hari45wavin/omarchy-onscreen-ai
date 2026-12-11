"""GTK4 + Layer-Shell Onscreen AI overlay for diagnosing errors across the desktop."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk4LayerShell", "1.0")

from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk, Gtk4LayerShell, Pango

from ai_backend import AIRunner, available_backends, build_prompt
from capture import (
    CaptureResult,
    capture_clipboard,
    capture_recent_logs,
    capture_region,
    capture_window,
    copy_to_clipboard,
    format_window_summary,
    get_active_window_info,
)
from markdown_pango import split_markdown, to_pango_markup
from theme import build_css, load_theme_colors


class OnscreenAIApp(Adw.Application):
    """Single-instance Wayland overlay application."""

    def __init__(self) -> None:
        super().__init__(
            application_id="org.omarchy.OnscreenAI",
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        self.win: Gtk.ApplicationWindow | None = None
        self.css_provider: Gtk.CssProvider | None = None
        self.dock_mode: str = "center"  # "center" or "right"

        # Conversation & context state
        self.history: list[tuple[str, str]] = []
        self.attached_image: str | None = None
        self.attached_text: str = ""
        self.attached_source: str = ""
        self.last_window_info: dict[str, str] = {}

        # AI execution state
        self.backends = available_backends()
        self.selected_backend: str = self.backends[0].id if self.backends else "codex"
        self.runner = AIRunner()
        self.is_running: bool = False

        # UI widgets populated on build
        self.chat_box: Gtk.Box
        self.chat_scroll: Gtk.ScrolledWindow
        self.empty_box: Gtk.Box
        self.context_card: Gtk.Box
        self.context_badge: Gtk.Label
        self.context_preview: Gtk.Label
        self.context_thumb: Gtk.Image
        self.prompt_view: Gtk.TextView
        self.prompt_buffer: Gtk.TextBuffer
        self.send_btn: Gtk.Button
        self.stop_btn: Gtk.Button
        self.status_label: Gtk.Label
        self.status_spinner: Gtk.Spinner
        self.window_subtitle: Gtk.Label
        self.backend_dropdown: Gtk.DropDown
        self.dock_btn: Gtk.Button
        self.chips_box: Gtk.Box

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        style_mgr = Adw.StyleManager.get_default()
        style_mgr.set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        self.css_provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            self.css_provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )
        self._reload_theme_css()

    def _reload_theme_css(self) -> None:
        if self.css_provider is not None:
            css = build_css(load_theme_colors())
            self.css_provider.load_from_data(css.encode("utf-8"))

    def do_activate(self) -> None:
        self._ensure_window()
        self._present_overlay()

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        argv = list(command_line.get_arguments())[1:]
        parser = argparse.ArgumentParser(add_help=False)
        parser.add_argument("--toggle", action="store_true")
        parser.add_argument("--capture-error", action="store_true")
        parser.add_argument("--capture-window", action="store_true")
        parser.add_argument("--clipboard", action="store_true")
        parser.add_argument("--ask", default="")
        parser.add_argument("--no-auto", action="store_true")
        args, _ = parser.parse_known_args(argv)

        self._ensure_window()
        self._reload_theme_css()

        if args.capture_error:
            self._trigger_capture("region", auto_explain=not args.no_auto)
            return 0
        if args.capture_window:
            self._trigger_capture("window", auto_explain=not args.no_auto)
            return 0
        if args.clipboard:
            self._present_overlay()
            self._apply_capture_result(capture_clipboard(), auto_explain=bool(args.ask))
            if args.ask:
                self._send_prompt(args.ask)
            return 0
        if args.toggle and self.win is not None and self.win.get_visible():
            self.win.set_visible(False)
            return 0

        self._present_overlay()
        if args.ask:
            self._send_prompt(args.ask)
        return 0

    def _ensure_window(self) -> None:
        if self.win is not None:
            return

        win = Gtk.ApplicationWindow(application=self, title="Onscreen AI")
        win.add_css_class("onscreen-ai-window")
        win.set_decorated(False)
        win.set_resizable(False)
        win.set_hide_on_close(True)

        if Gtk4LayerShell.is_supported():
            Gtk4LayerShell.init_for_window(win)
            Gtk4LayerShell.set_namespace(win, "onscreen-ai")
            Gtk4LayerShell.set_layer(win, Gtk4LayerShell.Layer.OVERLAY)
            Gtk4LayerShell.set_keyboard_mode(win, Gtk4LayerShell.KeyboardMode.ON_DEMAND)

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_window_key_pressed)
        win.add_controller(key_ctrl)

        shell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        shell.add_css_class("ai-shell")
        win.set_child(shell)

        shell.append(self._build_header())
        shell.append(self._build_toolbar())
        shell.append(self._build_context_card())
        shell.append(self._build_chat_area())
        shell.append(self._build_composer())

        self.win = win
        self._apply_dock_layout()
        self._refresh_context_card()
        self._refresh_empty_state()

    def _apply_dock_layout(self) -> None:
        if self.win is None:
            return
        if Gtk4LayerShell.is_supported():
            for edge in (
                Gtk4LayerShell.Edge.TOP,
                Gtk4LayerShell.Edge.BOTTOM,
                Gtk4LayerShell.Edge.LEFT,
                Gtk4LayerShell.Edge.RIGHT,
            ):
                Gtk4LayerShell.set_anchor(self.win, edge, False)
                Gtk4LayerShell.set_margin(self.win, edge, 0)

            if self.dock_mode == "right":
                Gtk4LayerShell.set_anchor(self.win, Gtk4LayerShell.Edge.RIGHT, True)
                Gtk4LayerShell.set_anchor(self.win, Gtk4LayerShell.Edge.TOP, True)
                Gtk4LayerShell.set_anchor(self.win, Gtk4LayerShell.Edge.BOTTOM, True)
                Gtk4LayerShell.set_margin(self.win, Gtk4LayerShell.Edge.RIGHT, 16)
                Gtk4LayerShell.set_margin(self.win, Gtk4LayerShell.Edge.TOP, 48)
                Gtk4LayerShell.set_margin(self.win, Gtk4LayerShell.Edge.BOTTOM, 16)
                self.win.set_default_size(520, 760)
            else:
                self.win.set_default_size(680, 740)
        else:
            self.win.set_default_size(680, 740)

        if hasattr(self, "dock_btn"):
            self.dock_btn.set_label("◧" if self.dock_mode == "center" else "▣")
            self.dock_btn.set_tooltip_text(
                "Dock to right side" if self.dock_mode == "center" else "Center overlay"
            )

    def _build_header(self) -> Gtk.Box:
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        header.add_css_class("ai-header")

        title_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        title_col.set_hexpand(True)

        title = Gtk.Label(label="Onscreen AI", xalign=0)
        title.add_css_class("ai-title")
        title_col.append(title)

        self.window_subtitle = Gtk.Label(label="Ready · Ask about any error on your laptop", xalign=0)
        self.window_subtitle.add_css_class("ai-subtitle")
        self.window_subtitle.set_ellipsize(Pango.EllipsizeMode.END)
        title_col.append(self.window_subtitle)
        header.append(title_col)

        labels = [b.label for b in self.backends] or ["No AI CLI found"]
        model_list = Gtk.StringList.new(labels)
        self.backend_dropdown = Gtk.DropDown(model=model_list)
        self.backend_dropdown.set_valign(Gtk.Align.CENTER)
        self.backend_dropdown.connect("notify::selected", self._on_backend_changed)
        header.append(self.backend_dropdown)

        self.dock_btn = Gtk.Button(label="◧")
        self.dock_btn.add_css_class("icon-btn")
        self.dock_btn.set_valign(Gtk.Align.CENTER)
        self.dock_btn.connect("clicked", self._on_toggle_dock)
        header.append(self.dock_btn)

        close_btn = Gtk.Button(label="✕")
        close_btn.add_css_class("icon-btn")
        close_btn.set_tooltip_text("Dismiss (Esc)")
        close_btn.set_valign(Gtk.Align.CENTER)
        close_btn.connect("clicked", lambda *_: self._hide_overlay())
        header.append(close_btn)
        return header

    def _build_toolbar(self) -> Gtk.Box:
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bar.add_css_class("ai-toolbar")

        buttons = (
            ("📷 Region", "Select any error on screen (Super+Alt+E)", lambda *_: self._trigger_capture("region", auto_explain=False)),
            ("🪟 Window", "Capture active window", lambda *_: self._trigger_capture("window", auto_explain=False)),
            ("📋 Clipboard", "Grab error text or screenshot from clipboard", self._on_capture_clipboard),
            ("🩺 Sys Errors", "Grab recent journalctl error logs", self._on_capture_logs),
        )
        for label, tip, handler in buttons:
            btn = Gtk.Button(label=label)
            btn.add_css_class("pill-btn")
            btn.set_tooltip_text(tip)
            btn.connect("clicked", handler)
            bar.append(btn)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        bar.append(spacer)

        clear_btn = Gtk.Button(label="Clear")
        clear_btn.add_css_class("pill-btn")
        clear_btn.set_tooltip_text("Clear conversation & context (Ctrl+L)")
        clear_btn.connect("clicked", lambda *_: self._clear_all())
        bar.append(clear_btn)
        return bar

    def _build_context_card(self) -> Gtk.Box:
        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        card.add_css_class("context-card")

        self.context_thumb = Gtk.Image()
        self.context_thumb.set_pixel_size(56)
        card.append(self.context_thumb)

        text_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text_col.set_hexpand(True)
        self.context_badge = Gtk.Label(xalign=0)
        self.context_badge.add_css_class("context-badge")
        text_col.append(self.context_badge)

        self.context_preview = Gtk.Label(xalign=0)
        self.context_preview.add_css_class("context-preview")
        self.context_preview.set_ellipsize(Pango.EllipsizeMode.END)
        self.context_preview.set_lines(2)
        self.context_preview.set_wrap(True)
        text_col.append(self.context_preview)
        card.append(text_col)

        drop_btn = Gtk.Button(label="✕")
        drop_btn.add_css_class("icon-btn")
        drop_btn.set_tooltip_text("Remove attached context")
        drop_btn.set_valign(Gtk.Align.START)
        drop_btn.connect("clicked", lambda *_: self._clear_context())
        card.append(drop_btn)

        self.context_card = card
        return card

    def _build_chat_area(self) -> Gtk.ScrolledWindow:
        scroll = Gtk.ScrolledWindow()
        scroll.add_css_class("chat-scroll")
        scroll.set_vexpand(True)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        container.set_margin_top(12)
        container.set_margin_bottom(12)
        container.set_margin_start(14)
        container.set_margin_end(14)

        self.empty_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.empty_box.set_valign(Gtk.Align.CENTER)
        self.empty_box.set_vexpand(True)
        self.empty_box.set_margin_top(48)
        self.empty_box.set_margin_bottom(48)

        empty_title = Gtk.Label(label="Ask about any error on your screen")
        empty_title.add_css_class("empty-title")
        self.empty_box.append(empty_title)

        empty_desc = Gtk.Label(
            label=(
                "• Press Super+Alt+E anytime to drag a box around an error and auto-diagnose it\n"
                "• Click Region, Window, Clipboard, or Sys Errors above to attach context\n"
                "• Or just type any error, traceback, or Linux question below"
            ),
            justify=Gtk.Justification.LEFT,
        )
        empty_desc.add_css_class("empty-state")
        empty_desc.set_wrap(True)
        self.empty_box.append(empty_desc)

        container.append(self.empty_box)

        self.chat_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        container.append(self.chat_box)

        scroll.set_child(container)
        self.chat_scroll = scroll
        return scroll

    def _build_composer(self) -> Gtk.Box:
        composer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        composer.add_css_class("composer-box")

        status_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.status_spinner = Gtk.Spinner()
        self.status_spinner.set_visible(False)
        status_row.append(self.status_spinner)

        self.status_label = Gtk.Label(xalign=0)
        self.status_label.add_css_class("status-dot")
        self.status_label.set_hexpand(True)
        self.status_label.set_visible(False)
        status_row.append(self.status_label)
        composer.append(status_row)

        self.chips_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for label, prompt_text in (
            ("Explain & Fix", "Explain this error and give me the exact fix."),
            ("Root Cause", "What is the root cause of this error?"),
            ("Exact Command", "Give me only the exact shell command(s) to fix this and why."),
        ):
            chip = Gtk.Button(label=label)
            chip.add_css_class("chip-btn")
            chip.connect("clicked", lambda _b, p=prompt_text: self._send_prompt(p))
            self.chips_box.append(chip)
        composer.append(self.chips_box)

        input_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)

        frame = Gtk.ScrolledWindow()
        frame.add_css_class("prompt-frame")
        frame.set_hexpand(True)
        frame.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        frame.set_min_content_height(44)
        frame.set_max_content_height(120)

        self.prompt_view = Gtk.TextView()
        self.prompt_view.add_css_class("prompt-input")
        self.prompt_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.prompt_buffer = self.prompt_view.get_buffer()

        tv_key = Gtk.EventControllerKey()
        tv_key.connect("key-pressed", self._on_prompt_key_pressed)
        self.prompt_view.add_controller(tv_key)

        frame.set_child(self.prompt_view)
        input_row.append(frame)

        self.stop_btn = Gtk.Button(label="Stop")
        self.stop_btn.add_css_class("pill-btn")
        self.stop_btn.add_css_class("danger")
        self.stop_btn.set_valign(Gtk.Align.END)
        self.stop_btn.set_visible(False)
        self.stop_btn.connect("clicked", lambda *_: self._stop_ai())
        input_row.append(self.stop_btn)

        self.send_btn = Gtk.Button(label="Ask ↵")
        self.send_btn.add_css_class("pill-btn")
        self.send_btn.add_css_class("primary")
        self.send_btn.set_valign(Gtk.Align.END)
        self.send_btn.connect("clicked", lambda *_: self._submit_input())
        input_row.append(self.send_btn)

        composer.append(input_row)
        return composer

    def _present_overlay(self) -> None:
        if self.win is None:
            return
        if not self.win.get_visible():
            info = get_active_window_info()
            if info:
                self.last_window_info = info
                summary = format_window_summary(info)
                if summary:
                    self.window_subtitle.set_text(f"Context: {summary}")
        self.win.present()
        GLib.idle_add(self._focus_prompt)

    def _focus_prompt(self) -> bool:
        if hasattr(self, "prompt_view"):
            self.prompt_view.grab_focus()
        return False

    def _hide_overlay(self) -> None:
        if self.win is not None:
            self.win.set_visible(False)

    def _on_window_key_pressed(
        self, _ctrl: Gtk.EventControllerKey, keyval: int, _keycode: int, state: Gdk.ModifierType
    ) -> bool:
        if keyval == Gdk.KEY_Escape:
            if self.is_running:
                self._stop_ai()
            else:
                self._hide_overlay()
            return True
        if (state & Gdk.ModifierType.CONTROL_MASK) and keyval in (Gdk.KEY_l, Gdk.KEY_L):
            self._clear_all()
            return True
        return False

    def _on_prompt_key_pressed(
        self, _ctrl: Gtk.EventControllerKey, keyval: int, _keycode: int, state: Gdk.ModifierType
    ) -> bool:
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if state & (Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.CONTROL_MASK):
                return False
            self._submit_input()
            return True
        return False

    def _on_backend_changed(self, dropdown: Gtk.DropDown, _pspec: object) -> None:
        idx = dropdown.get_selected()
        if 0 <= idx < len(self.backends):
            self.selected_backend = self.backends[idx].id

    def _on_toggle_dock(self, _btn: Gtk.Button) -> None:
        self.dock_mode = "right" if self.dock_mode == "center" else "center"
        self._apply_dock_layout()

    def _trigger_capture(self, mode: str, auto_explain: bool) -> None:
        was_visible = self.win is not None and self.win.get_visible()
        win_info = self.last_window_info if was_visible else get_active_window_info()
        if win_info:
            self.last_window_info = win_info

        if was_visible and self.win is not None:
            self.win.set_visible(False)
            GLib.timeout_add(180, lambda: self._run_capture_worker(mode, win_info, auto_explain))
        else:
            self._run_capture_worker(mode, win_info, auto_explain)

    def _run_capture_worker(
        self, mode: str, win_info: dict[str, str], auto_explain: bool
    ) -> bool:
        self.hold()

        def worker() -> None:
            result = capture_window(win_info) if mode == "window" else capture_region(win_info)
            GLib.idle_add(self._finish_capture, result, auto_explain)

        threading.Thread(target=worker, daemon=True).start()
        return False

    def _finish_capture(self, result: CaptureResult, auto_explain: bool) -> bool:
        try:
            if result.cancelled:
                if not auto_explain:
                    self._present_overlay()
                return False

            self._present_overlay()
            self._apply_capture_result(result, auto_explain=auto_explain)
            return False
        finally:
            self.release()

    def _on_capture_clipboard(self, _btn: Gtk.Button) -> None:
        self._apply_capture_result(capture_clipboard(), auto_explain=False)

    def _on_capture_logs(self, _btn: Gtk.Button) -> None:
        self._apply_capture_result(capture_recent_logs(), auto_explain=False)

    def _apply_capture_result(self, result: CaptureResult, auto_explain: bool) -> None:
        if result.error:
            self._append_message("error", result.error)
            return

        self.attached_image = result.image_path
        self.attached_text = result.text
        self.attached_source = result.source
        if result.window_summary:
            self.window_subtitle.set_text(f"Context: {result.window_summary}")
        self._refresh_context_card()

        if auto_explain:
            self._send_prompt("Explain this error and give me the exact fix.")

    def _refresh_context_card(self) -> None:
        has_img = bool(self.attached_image and Path(self.attached_image).is_file())
        has_txt = bool(self.attached_text.strip())
        visible = has_img or has_txt
        self.context_card.set_visible(visible)
        self.chips_box.set_visible(visible)
        if not visible:
            return

        if has_img and self.attached_image:
            try:
                pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(self.attached_image, 96, 60, True)
                self.context_thumb.set_from_pixbuf(pixbuf)
                self.context_thumb.set_visible(True)
            except Exception:
                self.context_thumb.set_visible(False)
        else:
            self.context_thumb.set_visible(False)

        source_titles = {
            "region": "Screen Region Attached",
            "window": "Active Window Attached",
            "clipboard": "Clipboard Attached",
            "journal": "System Error Logs Attached",
        }
        badge = source_titles.get(self.attached_source, "Context Attached")
        if has_img and has_txt:
            line_count = len(self.attached_text.splitlines())
            badge += f" · Vision + {line_count} OCR line(s)"
        elif has_img:
            badge += " · Vision Screenshot"
        elif has_txt:
            line_count = len(self.attached_text.splitlines())
            badge += f" · {line_count} line(s)"
        self.context_badge.set_text(badge)

        preview = self.attached_text.strip() or "(Screenshot ready for AI vision inspection)"
        self.context_preview.set_text(preview[:280])

    def _refresh_empty_state(self) -> None:
        has_msgs = self.chat_box.get_first_child() is not None
        self.empty_box.set_visible(not has_msgs)

    def _clear_context(self) -> None:
        self.attached_image = None
        self.attached_text = ""
        self.attached_source = ""
        self._refresh_context_card()

    def _clear_all(self) -> None:
        if self.is_running:
            self._stop_ai()
        self.history.clear()
        self._clear_context()
        child = self.chat_box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.chat_box.remove(child)
            child = nxt
        self._refresh_empty_state()

    def _submit_input(self) -> None:
        start, end = self.prompt_buffer.get_bounds()
        text = self.prompt_buffer.get_text(start, end, False).strip()
        if not text:
            if self.attached_image or self.attached_text:
                text = "Explain this error and give me the exact fix."
            else:
                return
        self.prompt_buffer.set_text("")
        self._send_prompt(text)

    def _send_prompt(self, question: str) -> None:
        if self.is_running:
            return
        if not self.backends:
            self._append_message("error", "No supported AI CLI (codex or agy) was found.")
            return

        self._append_message("user", question)
        window_summary = format_window_summary(self.last_window_info)
        prompt = build_prompt(
            question=question,
            history=self.history,
            context_text=self.attached_text,
            window_summary=window_summary,
            has_image=bool(self.attached_image),
        )
        image_path = self.attached_image
        backend_id = self.selected_backend

        self._set_busy(True, "Starting AI...")

        def worker() -> None:
            try:
                answer = self.runner.run(
                    backend_id=backend_id,
                    prompt=prompt,
                    image_path=image_path,
                    on_status=lambda msg: GLib.idle_add(self._set_status_text, msg),
                )
                GLib.idle_add(self._on_ai_success, question, answer)
            except Exception as exc:
                GLib.idle_add(self._on_ai_error, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _stop_ai(self) -> None:
        self.runner.cancel()
        self._set_busy(False, "")

    def _set_busy(self, busy: bool, status: str) -> None:
        self.is_running = busy
        self.send_btn.set_sensitive(not busy)
        self.stop_btn.set_visible(busy)
        self.status_spinner.set_visible(busy)
        if busy:
            self.status_spinner.start()
        else:
            self.status_spinner.stop()
        self._set_status_text(status)

    def _set_status_text(self, text: str) -> bool:
        self.status_label.set_text(text)
        self.status_label.set_visible(bool(text))
        return False

    def _on_ai_success(self, question: str, answer: str) -> bool:
        self._set_busy(False, "")
        self.history.append(("user", question))
        self.history.append(("assistant", answer))
        self._append_message("ai", answer)

        if self.win is not None and not self.win.get_visible():
            self._notify("Onscreen AI", "Answer ready — press Super+Alt+A to view")
        return False

    def _on_ai_error(self, message: str) -> bool:
        self._set_busy(False, "")
        if message != "Cancelled.":
            self._append_message("error", message)
        return False

    def _notify(self, title: str, body: str) -> None:
        notifier = shutil.which("omarchy-notification-send") or shutil.which("notify-send")
        if notifier:
            try:
                subprocess.Popen(
                    [notifier, title, body],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except Exception:
                pass

    def _append_message(self, role: str, content: str) -> None:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        if role == "user":
            card.add_css_class("msg-user")
        elif role == "error":
            card.add_css_class("msg-error")
        else:
            card.add_css_class("msg-ai")

        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        role_text = {"user": "You", "ai": "Onscreen AI", "error": "Error"}.get(role, role)
        role_lbl = Gtk.Label(label=role_text, xalign=0)
        role_lbl.add_css_class("msg-role")
        if role == "ai":
            role_lbl.add_css_class("ai")
        elif role == "error":
            role_lbl.add_css_class("err")
        role_lbl.set_hexpand(True)
        top_row.append(role_lbl)

        if role == "ai":
            copy_all = Gtk.Button(label="Copy")
            copy_all.add_css_class("chip-btn")
            copy_all.connect("clicked", lambda b, txt=content: self._copy_with_feedback(b, txt))
            top_row.append(copy_all)
        card.append(top_row)

        if role == "ai":
            for seg in split_markdown(content):
                if seg.kind == "code":
                    card.append(self._build_code_card(seg.lang, seg.content))
                else:
                    lbl = Gtk.Label(xalign=0)
                    lbl.add_css_class("msg-body")
                    lbl.set_wrap(True)
                    lbl.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
                    lbl.set_selectable(True)
                    try:
                        lbl.set_markup(to_pango_markup(seg.content))
                    except Exception:
                        lbl.set_text(seg.content)
                    card.append(lbl)
        else:
            lbl = Gtk.Label(label=content, xalign=0)
            lbl.add_css_class("msg-body")
            lbl.set_wrap(True)
            lbl.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
            lbl.set_selectable(True)
            card.append(lbl)

        self.chat_box.append(card)
        self._refresh_empty_state()
        GLib.idle_add(self._scroll_to_bottom)

    def _build_code_card(self, lang: str, code: str) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.add_css_class("code-card")

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lang_lbl = Gtk.Label(label=lang or "code", xalign=0)
        lang_lbl.add_css_class("code-header")
        lang_lbl.set_hexpand(True)
        top.append(lang_lbl)

        copy_btn = Gtk.Button(label="Copy")
        copy_btn.add_css_class("chip-btn")
        copy_btn.connect("clicked", lambda b, c=code: self._copy_with_feedback(b, c))
        top.append(copy_btn)
        box.append(top)

        code_lbl = Gtk.Label(label=code, xalign=0)
        code_lbl.add_css_class("code-body")
        code_lbl.set_wrap(True)
        code_lbl.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        code_lbl.set_selectable(True)
        box.append(code_lbl)
        return box

    def _copy_with_feedback(self, btn: Gtk.Button, text: str) -> None:
        if copy_to_clipboard(text):
            btn.set_label("Copied ✓")
            GLib.timeout_add(1400, lambda: (btn.set_label("Copy"), False)[1])

    def _scroll_to_bottom(self) -> bool:
        adj = self.chat_scroll.get_vadjustment()
        adj.set_value(adj.get_upper())
        return False


def main() -> int:
    """Entrypoint for Onscreen AI."""
    app = OnscreenAIApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
