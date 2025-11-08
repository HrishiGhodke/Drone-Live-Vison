#!/usr/bin/env bash
# Simple launcher for mjpg-streamer on Raspberry Pi
# Supports USB webcams via input_uvc plugin.
# For Raspberry Pi Camera Module (libcamera), see README for alternatives.

set -euo pipefail

# -------- Config (override via env or CLI args) --------
RESOLUTION=${RESOLUTION:-1280x720}
FPS=${FPS:-30}
QUALITY=${QUALITY:-80}
PORT=${PORT:-8000}
DEVICE=${DEVICE:-/dev/video0}
USERNAME=${USERNAME:-}
PASSWORD=${PASSWORD:-}
EXTRA_INPUT_ARGS=${EXTRA_INPUT_ARGS:-}
EXTRA_OUTPUT_ARGS=${EXTRA_OUTPUT_ARGS:-}

usage() {
  cat <<EOF
Usage: RESOLUTION=1280x720 FPS=30 QUALITY=80 PORT=8000 DEVICE=/dev/video0 \
       USERNAME= PASSWORD= ./run_mjpg_streamer.sh

- RESOLUTION: e.g., 640x480, 1280x720, 1920x1080
- FPS:        frames per second (e.g., 15, 30)
- QUALITY:    JPEG quality 1-100 (higher = better quality + more bandwidth)
- PORT:       HTTP port (default 8000)
- DEVICE:     Video device path (default /dev/video0 for USB camera)
- USERNAME/PASSWORD: Basic auth credentials (optional)

Stream URL:
  http://<pi-ip>:${PORT}/?action=stream

Pass --help to show this message.
EOF
}

if [[ "${1:-}" == "--help" ]]; then
  usage
  exit 0
fi

# -------- Locate mjpg-streamer --------
if command -v mjpg_streamer >/dev/null 2>&1; then
  MJPG_BIN="$(command -v mjpg_streamer)"
elif [[ -x "./mjpg_streamer" ]]; then
  MJPG_BIN="./mjpg_streamer"
else
  echo "[error] mjpg_streamer not found. Install it first (see README)." >&2
  exit 1
fi

# Note: When installed via `make install`, plugins are typically in /usr/local/lib/mjpg-streamer.
# mjpg_streamer will auto-resolve plugin paths; no need to hardcode PLUGIN_DIR here.

# -------- Validate device --------
if [[ ! -e "$DEVICE" ]]; then
  echo "[error] Video device $DEVICE not found. Use a USB webcam or see README for Pi Camera options." >&2
  exit 2
fi

# -------- Build command --------
INPUT_ARGS="-i \"input_uvc.so -d $DEVICE -r $RESOLUTION -f $FPS -q $QUALITY $EXTRA_INPUT_ARGS\""

# output_http options
AUTH_ARGS=""
if [[ -n "$USERNAME" || -n "$PASSWORD" ]]; then
  AUTH_ARGS="-c ${USERNAME}:${PASSWORD}"
fi
OUTPUT_ARGS="-o \"output_http.so -p $PORT $AUTH_ARGS -n $EXTRA_OUTPUT_ARGS\""

CMD="$MJPG_BIN $INPUT_ARGS $OUTPUT_ARGS"

echo "[info] Starting mjpg-streamer..."
echo "[info] Device:     $DEVICE"
echo "[info] Resolution: $RESOLUTION @ ${FPS}fps (quality $QUALITY)"
echo "[info] Port:       $PORT"
echo "[info] URL:        http://$(hostname -I | awk '{print $1}'):$PORT/?action=stream"
echo "[info] Tip (Windows hotspot): Laptop host is usually 192.168.137.1; Pi gets 192.168.137.x"

eval "$CMD"
