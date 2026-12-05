#!/bin/sh
# Start the loopback display service. TLS terminates at Nginx.
set -eu

display_root=${TENNIS_DISPLAY_ROOT:-"$HOME/tennis-display"}
state_dir=${TENNIS_DISPLAY_STATE_DIR:-"$HOME/.local/state/tennis-direct"}
python=${TENNIS_DISPLAY_PYTHON:-/usr/bin/python3}

die() {
    printf '%s\n' "tennis-display-direct: $*" >&2
    exit 2
}

case "$display_root" in /*) ;; *) die "TENNIS_DISPLAY_ROOT must be an absolute path" ;; esac
case "$state_dir" in /*) ;; *) die "TENNIS_DISPLAY_STATE_DIR must be an absolute path" ;; esac
[ -x "$python" ] || die "Python interpreter is not executable: $python"
[ -f "$display_root/examples/arduino/Tennis_RLCD_Direct/tools/serve_snapshot.py" ] ||
    die "serve_snapshot.py is missing below TENNIS_DISPLAY_ROOT"

case "${TENNIS_DISPLAY_WECHAT_RECOVERY:-0}" in
    0) set -- ;;
    1) set -- --wechat-recovery ;;
    *) die "TENNIS_DISPLAY_WECHAT_RECOVERY must be 0 or 1" ;;
esac

case "${TENNIS_DISPLAY_CALENDAR:-0}" in
    0) ;;
    1)
        [ "${TENNIS_DISPLAY_WECHAT_RECOVERY:-0}" = 1 ] || die "Calendar requires WeChat recovery"
        set -- "$@" --calendar "$state_dir/calendar.json"
        ;;
    *) die "TENNIS_DISPLAY_CALENDAR must be 0 or 1" ;;
esac

voice_python=${TENNIS_DISPLAY_VOICE_PYTHON:-}
voice_model=${TENNIS_DISPLAY_VOICE_MODEL:-}
if [ -n "$voice_python$voice_model" ]; then
    [ -n "$voice_python" ] && [ -n "$voice_model" ] || die "Voice requires both an interpreter and a model directory"
    set -- "$@" --voice-python "$voice_python" --voice-model "$voice_model"
fi

exec "$python" "$display_root/examples/arduino/Tennis_RLCD_Direct/tools/serve_snapshot.py" \
    --snapshot "$state_dir/snapshot.json" \
    --token-file "$state_dir/device.token" \
    --host 127.0.0.1 \
    --port 8766 \
    --allow-http-localhost "$@"
