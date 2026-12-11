#!/bin/bash
set -euo pipefail

MODE="${1:-screen}"
SUMMON="${2:-}"
PLUGIN_ID="hariom_joshi.onscreen-ai"
CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/onscreen-ai"
mkdir -p "$CACHE_DIR"

# Prune older captures cleanly
ls -1t "$CACHE_DIR"/capture-*.png 2>/dev/null | tail -n +16 | xargs -r rm -f

FREEZE_PID=""
cleanup() {
  if [[ -n "$FREEZE_PID" ]]; then
    kill "$FREEZE_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT

active_window_summary() {
  command -v hyprctl >/dev/null 2>&1 || return 0
  local info
  info=$(hyprctl activewindow -j 2>/dev/null || true)
  [[ -n "$info" ]] || return 0
  python3 - "$info" <<'PY'
import json, os, sys
from pathlib import Path
try:
    d = json.loads(sys.argv[1])
except Exception:
    sys.exit(0)
if not isinstance(d, dict) or not d.get("address"):
    sys.exit(0)
cls = str(d.get("class") or "").strip()
title = str(d.get("title") or "").strip()
parts = [p for p in (cls, title) if p]
summary = " · ".join(parts)
if len(summary) > 64:
    summary = summary[:61] + "..."
pid = d.get("pid")
if pid:
    cwd = Path(f"/proc/{int(pid)}/cwd")
    if cwd.exists():
        real = os.path.realpath(cwd)
        summary = f"{summary} ({real})" if summary else real
print(summary)
PY
}

ocr_image() {
  local img="$1"
  command -v tesseract >/dev/null 2>&1 || return 0
  tesseract "$img" stdout --oem 1 --psm 6 -l "${OMARCHY_OCR_LANGS:-eng}" --dpi 300 -c preserve_interword_spaces=1 2>/dev/null || true
}

emit_json() {
  python3 - "$@" <<'PY'
import json, sys
keys = ("ok", "cancelled", "error", "source", "image", "ocr", "window", "autoAsk")
out = {}
for arg in sys.argv[1:]:
    k, v = arg.split("=", 1)
    if k in ("ok", "cancelled", "autoAsk"):
        out[k] = v == "true"
    else:
        out[k] = v
print(json.dumps(out))
PY
}

if [[ "$MODE" == "clipboard" ]]; then
  if ! command -v wl-paste >/dev/null 2>&1; then
    emit_json "ok=false" "error=wl-paste not installed"
    exit 0
  fi
  types=$(wl-paste --list-types 2>/dev/null || true)
  for mime in image/png image/jpeg image/webp; do
    if grep -qx "$mime" <<<"$types"; then
      out="$CACHE_DIR/capture-$(date +%s%3N).png"
      if wl-paste --type "$mime" >"$out" 2>/dev/null && [[ -s "$out" ]]; then
        ocr=$(ocr_image "$out")
        emit_json "ok=true" "source=clipboard" "image=$out" "ocr=$ocr"
        exit 0
      fi
      rm -f "$out"
    fi
  done
  txt=$(wl-paste --no-newline 2>/dev/null || true)
  if [[ -z "${txt//[$' \t\r\n']}" ]]; then
    emit_json "ok=false" "error=Clipboard is empty"
    exit 0
  fi
  emit_json "ok=true" "source=clipboard" "image=" "ocr=$txt"
  exit 0
fi

# Screen capture via Omarchy's native smart region/window picker
if [[ "$SUMMON" == "--from-ui" ]]; then
  sleep 0.16
else
  omarchy-shell -q shell hide "$PLUGIN_ID"
fi

WIN_SUMMARY=$(active_window_summary)

if ! mapfile -t PICK < <(omarchy-capture-region smart --keep-freeze 2>/dev/null); then
  emit_json "ok=false" "cancelled=true"
  exit 0
fi

FREEZE_PID="${PICK[0]:-}"
SELECTION="${PICK[1]:-}"

if [[ -z "$SELECTION" ]]; then
  emit_json "ok=false" "cancelled=true"
  exit 0
fi

OUT_PNG="$CACHE_DIR/capture-$(date +%s%3N).png"
if [[ "$SELECTION" == monitor:* ]]; then
  MON="${SELECTION#monitor:}"
  grim -o "$MON" "$OUT_PNG"
else
  grim -g "$SELECTION" "$OUT_PNG"
fi

cleanup
FREEZE_PID=""

if [[ ! -s "$OUT_PNG" ]]; then
  rm -f "$OUT_PNG"
  emit_json "ok=false" "error=Failed to capture screen region"
  exit 0
fi

OCR_TEXT=$(ocr_image "$OUT_PNG")
PAYLOAD=$(emit_json "ok=true" "source=screen" "image=$OUT_PNG" "ocr=$OCR_TEXT" "window=$WIN_SUMMARY" "autoAsk=true")

if [[ "$SUMMON" == "--summon" ]]; then
  omarchy-shell shell summon "$PLUGIN_ID" "$PAYLOAD" >/dev/null
else
  printf '%s\n' "$PAYLOAD"
fi
