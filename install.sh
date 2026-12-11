#!/bin/bash
set -euo pipefail

MODE="${1:-plugin}"
REPO_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

case "$MODE" in
  plugin)
    DEST="$HOME/.config/omarchy/plugins/hariom_joshi.onscreen-ai"
    mkdir -p "$DEST/i18n"
    install -m 644 "$REPO_DIR/manifest.json" "$DEST/manifest.json"
    install -m 644 "$REPO_DIR/Overlay.qml" "$DEST/Overlay.qml"
    install -m 644 "$REPO_DIR/i18n/en.json" "$DEST/i18n/en.json"
    install -m 755 "$REPO_DIR/capture.sh" "$DEST/capture.sh"
    install -m 755 "$REPO_DIR/ask.sh" "$DEST/ask.sh"
    omarchy plugin validate "$DEST"
    omarchy plugin enable hariom_joshi.onscreen-ai || true
    omarchy restart shell || true
    echo "Installed Omarchy Shell plugin to $DEST"
    ;;
  gtk4-app)
    APP_DEST="$HOME/.local/share/onscreen-ai"
    BIN_DEST="$HOME/.local/bin/onscreen-ai"
    DESKTOP_DEST="$HOME/.local/share/applications/onscreen-ai.desktop"
    mkdir -p "$APP_DEST" "$HOME/.local/bin" "$HOME/.local/share/applications"
    install -m 644 "$REPO_DIR/gtk4-app/theme.py" "$APP_DEST/theme.py"
    install -m 644 "$REPO_DIR/gtk4-app/capture.py" "$APP_DEST/capture.py"
    install -m 644 "$REPO_DIR/gtk4-app/markdown_pango.py" "$APP_DEST/markdown_pango.py"
    install -m 644 "$REPO_DIR/gtk4-app/ai_backend.py" "$APP_DEST/ai_backend.py"
    install -m 644 "$REPO_DIR/gtk4-app/app.py" "$APP_DEST/app.py"
    cat >"$BIN_DEST" <<'EOF'
#!/bin/bash
set -euo pipefail
if [[ -f /usr/lib/libgtk4-layer-shell.so ]]; then
  export LD_PRELOAD="/usr/lib/libgtk4-layer-shell.so${LD_PRELOAD:+:$LD_PRELOAD}"
fi
export PATH="$HOME/.local/state/omarchy/agent-accounts/bin:$HOME/.local/bin:$PATH"
exec /usr/bin/python3 "$HOME/.local/share/onscreen-ai/app.py" "$@"
EOF
    chmod +x "$BIN_DEST"
    sed "s|^Exec=.*|Exec=$BIN_DEST --toggle|" "$REPO_DIR/gtk4-app/onscreen-ai.desktop" >"$DESKTOP_DEST"
    update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
    echo "Installed standalone GTK4 app to $APP_DEST and $BIN_DEST"
    ;;
  *)
    echo "Usage: $0 [plugin|gtk4-app]" >&2
    exit 1
    ;;
esac
