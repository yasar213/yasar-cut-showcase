#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
command -v ffmpeg >/dev/null || { echo 'Install FFmpeg first.'; exit 1; }
command -v ffprobe >/dev/null || { echo 'Install ffprobe first.'; exit 1; }
python3 updater.py --apply
[ -d .venv ] || python3 -m venv .venv
.venv/bin/python bootstrap.py
printf 'Open http://127.0.0.1:8765 in your browser\n'
exec .venv/bin/python app.py
