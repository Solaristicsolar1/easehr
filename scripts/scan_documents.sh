#!/usr/bin/env bash
# Local test scanner. No network, host documents, environment files or application keys.
set -euo pipefail
cd "$(dirname "$0")/.."
socket_dir="$PWD/.clamav"
mkdir -m 700 -p "$socket_dir"
if [[ -L "$socket_dir" || ! -O "$socket_dir" || "$(stat -c %a "$socket_dir")" != 700 ]]; then
    echo 'Use a private .clamav directory owned by the current user.' >&2
    exit 1
fi
exec docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges \
    --health-cmd 'clamdscan --config-file=/tmp/local.conf --ping=1' --health-start-period 60s \
    --user "$(id -u):$(id -g)" --read-only --tmpfs /tmp:rw,noexec,nosuid,size=256m \
    --mount "type=bind,source=$socket_dir,target=/scan" --entrypoint sh \
    clamav/clamav@sha256:46eb6eaa5c37f92e472b9347090a5bb09f6d2ed57a0fce36af0843ddea98eddd \
    -ec 'printf "%s\n" "Foreground yes" "LocalSocket /scan/clamd.sock" "LocalSocketMode 600" \
    "DatabaseDirectory /var/lib/clamav" "AlertEncrypted yes" "AlertExceedsMax yes" \
    "MaxThreads 3" "MaxQueue 8" "MaxFileSize 8M" "MaxScanSize 16M" "StreamMaxLength 2M" \
    "ScanPDF yes" > /tmp/local.conf
    exec clamd -c /tmp/local.conf'
