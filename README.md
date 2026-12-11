# Omarchy Onscreen AI

An onscreen AI error assistant for Linux / Wayland (Hyprland & Omarchy) that lets you capture any error on your screen, active window, or clipboard and diagnose it immediately.

This repository contains **both** implementations:

1. **Omarchy Shell Plugin** *(root directory — recommended on Omarchy)*
   - Runs natively inside `omarchy-shell` (Quickshell) as an `overlay` plugin.
   - Instant toggle (~30ms), automatic theme & font sync, Spotlight-style UI, and Omarchy's native `omarchy-capture-region smart` screen/window picker.
   - Can be installed directly via `omarchy plugin add`.

2. **Standalone GTK4 Desktop Application** (`gtk4-app/`)
   - Single-instance `GTK4` + `Libadwaita` + `Gtk4LayerShell` Wayland overlay app.
   - Includes a centered/right-dock toggle, multi-turn chat bubbles, Markdown-to-Pango rendering, copyable code cards, `journalctl` recent error capture, and backend switcher (`Codex Vision` and `Antigravity / Gemini 4`).

---

## Shortcuts (Hyprland)

See [`hypr/bindings.example.lua`](hypr/bindings.example.lua):

- **`SUPER + ALT + A`** — Toggle Onscreen AI open/closed anywhere on screen
- **`SUPER + ALT + E`** — Capture a screen/window error and auto-diagnose it

Inside the Omarchy Shell plugin overlay:
- `Enter` — Ask AI
- `Ctrl + S` — Capture screen region / window
- `Ctrl + Shift + V` — Paste clipboard text or screenshot
- `Ctrl + L` — Clear context and answer
- `Esc` — Stop active query or dismiss overlay

---

## Installation

### Option 1: Omarchy Shell Plugin (Recommended)

Install directly with Omarchy:

```bash
omarchy plugin add https://github.com/hari45wavin/omarchy-onscreen-ai.git --enable
```

Or from a local clone:

```bash
./install.sh plugin
```

### Option 2: Standalone GTK4 App

```bash
./install.sh gtk4-app
```

Requirements:
- `grim`, `slurp`, `wl-paste`, `wl-copy`, `tesseract`, `tesseract-data-eng`, `hyprctl`
- Authenticated `codex` CLI (and optionally `agy` for Gemini in `gtk4-app/`)
- For `gtk4-app/`: `python-gobject`, `gtk4`, `libadwaita`, `gtk4-layer-shell`

---

## Repository Layout

```text
├── manifest.json               # Omarchy shell overlay plugin manifest
├── Overlay.qml                 # Native Quickshell Spotlight-style overlay UI
├── capture.sh                  # Smart region/window OCR + clipboard capture
├── ask.sh                      # Streaming Codex CLI runner with vision support
├── i18n/en.json                # Plugin translations
├── gtk4-app/                   # Standalone GTK4 + Layer-Shell application
│   ├── app.py                  # Single-instance Wayland overlay + chat UI
│   ├── ai_backend.py           # Codex Vision & Antigravity Gemini runners
│   ├── capture.py              # Region, window, clipboard, and journalctl capture
│   ├── markdown_pango.py       # Safe Markdown-to-Pango segmenter
│   ├── theme.py                # Omarchy colors.toml -> GTK4 CSS generator
│   ├── bin/onscreen-ai         # Launcher with libgtk4-layer-shell preload
│   └── onscreen-ai.desktop     # XDG desktop entry
├── hypr/bindings.example.lua   # Hyprland keybinding snippets
└── install.sh                  # Installer for either version
```
