#!/bin/sh
# Capture one current Green Tennis observation through the existing monitor.
set -eu

display_root=${TENNIS_DISPLAY_ROOT:-"$HOME/tennis-display"}
monitor_project=${TENNIS_MONITOR_PROJECT:-"$HOME/tennis"}
state_dir=${TENNIS_DISPLAY_STATE_DIR:-"$HOME/.local/state/tennis-direct"}
python=${TENNIS_DISPLAY_PYTHON:-/usr/bin/python3}

die() {
    printf '%s\n' "tennis-display-green-collect: $*" >&2
    exit 2
}

case "$display_root" in /*) ;; *) die "TENNIS_DISPLAY_ROOT must be an absolute path" ;; esac
case "$monitor_project" in /*) ;; *) die "TENNIS_MONITOR_PROJECT must be an absolute path" ;; esac
case "$state_dir" in /*) ;; *) die "TENNIS_DISPLAY_STATE_DIR must be an absolute path" ;; esac
[ -x "$python" ] || die "Python interpreter is not executable: $python"
[ -d "$monitor_project" ] || die "TENNIS_MONITOR_PROJECT does not exist"
[ -f "$monitor_project/.venv/bin/python" ] || die "monitor virtualenv is missing"
[ -f "$display_root/examples/arduino/Tennis_RLCD_Direct/tools/collect_green.py" ] ||
    die "collect_green.py is missing below TENNIS_DISPLAY_ROOT"

exec "$python" "$display_root/examples/arduino/Tennis_RLCD_Direct/tools/collect_green.py" \
    --project "$monitor_project" \
    --snapshot "$state_dir/snapshot.json" \
    --timeout 155
