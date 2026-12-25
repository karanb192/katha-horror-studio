#!/usr/bin/env bash
# Build helper for katha-horror-studio.
#   ./build.sh test   run the automated test suite
#   ./build.sh demo   render sample + full video + package into demo_out/ and verify them
set -euo pipefail
cd "$(dirname "$0")"

PYTHON="${PYTHON:-python3}"
DEMO_DIR="${DEMO_DIR:-demo_out}"
# 1.0 renders the real 1080x1920 video. Set DEMO_SCALE=0.5 for a quick 540x960 pass.
DEMO_SCALE="${DEMO_SCALE:-1.0}"
DEMO_FPS="${DEMO_FPS:-30}"
DEMO_TOPIC="${DEMO_TOPIC:-dadi-aaina}"
DEMO_LANG="${DEMO_LANG:-hinglish}"

check_tools() {
  for tool in ffmpeg ffprobe; do
    command -v "$tool" >/dev/null 2>&1 || { echo "error: $tool is required" >&2; exit 1; }
  done
  # The import error itself is printed: it names the module or library that is missing.
  "$PYTHON" -c "import PIL, numpy, scipy, cairosvg" || {
    echo "error: $PYTHON could not import Pillow, numpy, scipy and cairosvg (see above)" >&2
    exit 1; }
}

run_tests() {
  check_tools
  "$PYTHON" -m unittest discover -s tests -v
}

run_demo() {
  check_tools
  local project="$DEMO_DIR/$DEMO_TOPIC-$DEMO_LANG"
  echo "== katha-horror-studio demo: $DEMO_TOPIC ($DEMO_LANG), scale $DEMO_SCALE, $DEMO_FPS fps =="
  mkdir -p "$DEMO_DIR"
  "$PYTHON" -m katha_studio topics
  echo
  "$PYTHON" -m katha_studio init-story --topic "$DEMO_TOPIC" --lang "$DEMO_LANG" \
    --out "$project" --force
  "$PYTHON" -m katha_studio analyze-audio "$project" --fallback
  "$PYTHON" -m katha_studio render-stills "$project" --scale "$DEMO_SCALE"
  "$PYTHON" -m katha_studio render-video "$project" --sample --scale "$DEMO_SCALE" \
    --fps "$DEMO_FPS"
  "$PYTHON" -m katha_studio render-video "$project" --scale "$DEMO_SCALE" --fps "$DEMO_FPS"
  "$PYTHON" -m katha_studio package "$project"
  echo
  echo "== verifying artifacts =="
  "$PYTHON" scripts/verify_demo.py "$project" --scale "$DEMO_SCALE" --fps "$DEMO_FPS"
}

case "${1:-}" in
  test) run_tests ;;
  demo) run_demo ;;
  all) run_tests; run_demo ;;
  *) echo "usage: ./build.sh {test|demo|all}" >&2; exit 2 ;;
esac
