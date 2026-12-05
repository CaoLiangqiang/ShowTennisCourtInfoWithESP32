#!/bin/sh
set -eu

if [ "$#" -ne 1 ]; then
    echo "用法: $0 串口路径" >&2
    exit 2
fi

port=$1
root=$(CDPATH='' cd -- "$(dirname -- "$0")/../.." && pwd -P)
cd "$root"
access=${TENNIS_VPS_ACCESS_DIR:-.local/vps-access}
for required in endpoint.txt ssh_config known_hosts certificate.pem; do
    if [ ! -s "$access/$required" ]; then
        echo "找不到 $access/$required。请按 docs/tennis-vps-operations.md 导入私有连接资料。" >&2
        exit 1
    fi
done
IFS= read -r endpoint < "$access/endpoint.txt"

umask 077
temp=$(mktemp -d "${TMPDIR:-/tmp}/tennis-provision.XXXXXXXX")
cleanup() {
    if [ -f "$temp/device.token" ]; then
        unlink "$temp/device.token"
    fi
    rmdir "$temp"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

ssh -n -F "$access/ssh_config" -o "UserKnownHostsFile=$access/known_hosts" tennis-vps \
    'cat "$HOME/.local/state/tennis-direct/device.token"' > "$temp/device.token"

python3 examples/arduino/Tennis_RLCD_Direct/tools/provision.py "$port" \
    --endpoint "$endpoint" --token-file "$temp/device.token" --ca-file "$access/certificate.pem"
