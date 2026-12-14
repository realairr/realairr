#!/bin/bash
# Xvfb jest potrzebny, bo Last.fm wykrywa headless Chromium i blokuje go
set -e
rm -f /tmp/.X105-lock
Xvfb :105 -screen 0 1440x900x24 -nolisten tcp >/tmp/xvfb.log 2>&1 &
for _ in $(seq 1 50); do [ -S /tmp/.X11-unix/X105 ] && break; sleep 0.2; done
export DISPLAY=:105
cd /app
exec python -u server.py
