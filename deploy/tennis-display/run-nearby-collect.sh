#!/bin/sh
# Refresh a nearby venue over the same two-Sunday horizon as the calendar.
set -eu

monitor_root=${TENNIS_MONITOR_PROJECT:-"$HOME/tennis"}
case "${1:-second}" in
    second) capture_script=${TENNIS_DISPLAY_NEARBY_CAPTURE:-} ;;
    third) capture_script=${TENNIS_DISPLAY_NEARBY_THIRD_CAPTURE:-} ;;
    *) printf '%s\n' 'tennis-display-nearby: expected second or third' >&2; exit 2 ;;
esac

case "$capture_script" in
    /*) ;;
    *) printf '%s\n' 'tennis-display-nearby: configure an absolute private capture script' >&2; exit 2 ;;
esac

[ -f "$capture_script" ] || exit 2
today=$(TZ=Asia/Shanghai date -I)
weekday=$(TZ=Asia/Shanghai date -d "$today" +%u)
last_offset=$((14 - weekday))
set --
offset=0
while [ "$offset" -le "$last_offset" ]; do
    day=$(TZ=Asia/Shanghai date -I -d "$today + $offset days")
    set -- "$@" --date "$day"
    offset=$((offset + 1))
done
cd "$monitor_root"
exec /usr/bin/timeout --signal=TERM --kill-after=6s 595s \
    "$monitor_root/.venv/bin/python" "$capture_script" --budget 550 "$@"
