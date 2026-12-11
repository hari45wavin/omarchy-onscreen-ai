#!/bin/bash
set -euo pipefail

MODE="${1:-clipboard}"
CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/onscreen-ai"
mkdir -p "$CACHE_DIR"

# Prune older captures cleanly
ls -1t "$CACHE_DIR"/capture-*.png 2>/dev/null | tail -n +16 | xargs -r rm -f

ocr_image() {
  local img="$1"
  command -v tesseract >/dev/null 2>&1 || return 0
  tesseract "$img" stdout --oem 1 --psm 6 -l "${OMARCHY_OCR_LANGS:-eng}" --dpi 300 -c preserve_interword_spaces=1 2>/dev/null || true
}

emit_json() {
  python3 - "$@" <<'PY'
import json, sys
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

emit_json "ok=false" "error=Unsupported mode: $MODE"
