#!/usr/bin/env bash
# Build the Tennis RLCD sketches with only project-local Arduino state.
set -euo pipefail

readonly REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
readonly FQBN='esp32:esp32:esp32s3:FlashSize=16M,PSRAM=opi,FlashMode=qio,PartitionScheme=app3M_fat9M_16MB,USBMode=hwcdc,CDCOnBoot=cdc'
readonly ESP32_CORE='esp32:esp32@3.3.12'
readonly LV_CONF_SHA256='e9f96d480ebb5ae27a2eb0f524fa5028a4e56e7f2e0be001a6173b0eb459fa4a'

usage() {
  cat <<'EOF'
Usage: tools/arduino/build-tennis.sh [--install-core] [all|offline|vps|direct|voice]

Builds the selected Tennis sketch (all by default). The voice target builds the
direct calendar with the BOOT speech query prototype. --install-core downloads
the pinned ESP32 Arduino core into .local/arduino; no global Arduino state is
changed.  Set ARDUINO_CLI to use a particular Arduino CLI executable.
EOF
}

install_core=false
target=all
while (($#)); do
  case "$1" in
    --install-core) install_core=true ;;
    all|offline|vps|direct|voice) target=$1 ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
  esac
  shift
done

if [[ -n "${ARDUINO_CLI:-}" ]]; then
  cli=$ARDUINO_CLI
elif command -v arduino-cli >/dev/null 2>&1; then
  cli=$(command -v arduino-cli)
elif [[ -x '/Applications/Arduino IDE.app/Contents/Resources/app/lib/backend/resources/arduino-cli' ]]; then
  cli='/Applications/Arduino IDE.app/Contents/Resources/app/lib/backend/resources/arduino-cli'
else
  echo 'Arduino CLI was not found. Install it or set ARDUINO_CLI.' >&2
  exit 1
fi

readonly ARDUINO_ROOT="${ARDUINO_STATE_DIR:-$REPO_ROOT/.local/arduino}"
readonly CONFIG_FILE="$ARDUINO_ROOT/arduino-cli.yaml"
readonly LIBRARIES="$REPO_ROOT/vendor/arduino/libraries"
readonly BUILD_ROOT="${ARDUINO_BUILD_DIR:-$REPO_ROOT/build/arduino}"

if [[ ! -d "$LIBRARIES/lvgl/src" || ! -f "$LIBRARIES/lv_conf.h" ]]; then
  echo "Missing vendored LVGL dependency at $LIBRARIES." >&2
  exit 1
fi

if ! grep -qx 'version=9.3.0' "$LIBRARIES/lvgl/library.properties"; then
  echo 'The vendored LVGL library is not the required version 9.3.0.' >&2
  exit 1
fi

if ! command -v shasum >/dev/null 2>&1 ||
   [[ "$(shasum -a 256 "$LIBRARIES/lv_conf.h" | awk '{print $1}')" != "$LV_CONF_SHA256" ]]; then
  echo 'The vendored lv_conf.h is missing or does not match the recorded configuration.' >&2
  exit 1
fi

mkdir -p "$ARDUINO_ROOT/data" "$ARDUINO_ROOT/downloads" "$ARDUINO_ROOT/user" "$BUILD_ROOT"
cat >"$CONFIG_FILE" <<EOF
board_manager:
  additional_urls:
    - https://espressif.github.io/arduino-esp32/package_esp32_index.json
directories:
  data: $ARDUINO_ROOT/data
  downloads: $ARDUINO_ROOT/downloads
  user: $ARDUINO_ROOT/user
EOF

if "$install_core"; then
  "$cli" core update-index --config-file "$CONFIG_FILE"
  "$cli" core install "$ESP32_CORE" --config-file "$CONFIG_FILE"
fi

build() {
  local name=$1
  local sketch=$2
  echo "==> Building $name"
  "$cli" compile --config-file "$CONFIG_FILE" --fqbn "$FQBN" \
    --libraries "$LIBRARIES" --build-path "$BUILD_ROOT/$name" --clean "$sketch"
}

build_voice() {
  local examples="$REPO_ROOT/examples/arduino"
  local calendar="$examples/Tennis_RLCD_Direct"
  local audio="$examples/RLCD_USB_Audio"
  local voice="$examples/Tennis_RLCD_Voice"
  local staged
  staged="$(mktemp -d "$BUILD_ROOT/.voice-source.XXXXXXXX")/Tennis_RLCD_Direct"
  mkdir -p "$staged/src"
  cp "$calendar/Tennis_RLCD_Direct.ino" "$calendar/display_bsp.cpp" "$calendar/display_bsp.h" "$staged/"
  cp -R "$calendar/src/." "$staged/src/"
  cp "$audio/codec_bsp.h" "$audio/codec_bsp.cpp" "$audio/i2c_bsp.h" "$audio/i2c_bsp.cpp" "$staged/"
  cp -R "$audio/src/ExternLib" "$staged/src/"
  cp "$voice/VoiceRecorder.h" "$voice/VoiceRecorder.cpp" "$staged/"
  build Tennis_RLCD_Voice "$staged"
}

case "$target" in
  all)
    build Tennis_RLCD_Offline "$REPO_ROOT/examples/arduino/Tennis_RLCD_Offline"
    build Tennis_RLCD_VPS "$REPO_ROOT/examples/arduino/Tennis_RLCD_VPS"
    build Tennis_RLCD_Direct "$REPO_ROOT/examples/arduino/Tennis_RLCD_Direct"
    ;;
  offline) build Tennis_RLCD_Offline "$REPO_ROOT/examples/arduino/Tennis_RLCD_Offline" ;;
  vps) build Tennis_RLCD_VPS "$REPO_ROOT/examples/arduino/Tennis_RLCD_VPS" ;;
  direct) build Tennis_RLCD_Direct "$REPO_ROOT/examples/arduino/Tennis_RLCD_Direct" ;;
  voice) build_voice ;;
esac
