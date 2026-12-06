#!/bin/sh
# Refresh the one enrolled second venue through the existing private Tennis session.
set -eu

monitor_root=${TENNIS_MONITOR_PROJECT:-"$HOME/tennis"}
capture_script=${TENNIS_DISPLAY_NEARBY_CAPTURE:-}

case "$capture_script" in
    /*) ;;
    *) printf '%s\n' 'tennis-display-nearby: configure an absolute private capture script' >&2; exit 2 ;;
esac

[ -f "$capture_script" ] || exit 2
target_date=$(TZ=Asia/Shanghai date -I -d tomorrow)
cd "$monitor_root"
exec /usr/bin/timeout --signal=TERM --kill-after=6s 190s \
    "$monitor_root/.venv/bin/python" "$capture_script" --date "$target_date"
