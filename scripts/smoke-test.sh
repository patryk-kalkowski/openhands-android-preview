#!/usr/bin/env bash
# Creates a separate test environment. Does NOT stop existing Android/OpenHands.
set -euo pipefail
cd "$(dirname "$0")/.."
export COMPOSE_PROJECT_NAME="android-preview-smoke-$(date +%s)"
export PREVIEW_NETWORK="${COMPOSE_PROJECT_NAME}-net"
export PREVIEW_BIND=127.0.0.1 ADB_BIND=127.0.0.1
export PREVIEW_PORT="${SMOKE_PREVIEW_PORT:-16080}" ADB_PORT="${SMOKE_ADB_PORT:-15038}"
export COMPOSE_IGNORE_ORPHANS=true
mkdir -p verification
D=(docker compose -f compose.yaml --project-name "$COMPOSE_PROJECT_NAME")
DOCKER_PATH=$(command -v docker)
if [[ ${PREVIEW_SNAP:-auto} == 1 || ( ${PREVIEW_SNAP:-auto} == auto && ( "$DOCKER_PATH" == /snap/* || $(readlink -f "$DOCKER_PATH") == */snap ) ) ]]; then
  D+=(-f compose.snap.yaml)
fi
# Report cleanup instead of deleting the test volume automatically.
trap 'echo "Test environment retained: $COMPOSE_PROJECT_NAME"; echo "Cleanup ONLY this test environment: PREVIEW_NETWORK=$PREVIEW_NETWORK docker compose -f compose.yaml -p $COMPOSE_PROJECT_NAME down -v"' EXIT
wait_ready() {
  local cid status
  cid=$("${D[@]}" ps -q android-preview)
  for ((i=0;i<120;i++)); do
    status=$(docker inspect -f '{{.State.Health.Status}}' "$cid" 2>/dev/null || true)
    if [[ "$status" == healthy ]]; then echo "Android ready"; return 0; fi
    sleep 5
  done
  "${D[@]}" logs --tail=100 android-preview
  return 1
}
adb() { "${D[@]}" exec -T android-preview /opt/android/platform-tools/adb -s emulator-5554 "$@"; }
"${D[@]}" up -d --build
wait_ready
python3 scripts/check-endpoints.py "$ADB_PORT" "$PREVIEW_PORT"
"${D[@]}" exec -T android-preview getent passwd root
adb shell 'echo android-preview-persistence > /data/local/tmp/android-preview-smoke.txt; sync'
adb exec-out screencap -p > "verification/${COMPOSE_PROJECT_NAME}-initial.png"
for cycle in 1 2; do
  echo "Restart cycle $cycle"
  "${D[@]}" restart android-preview
  wait_ready
  python3 scripts/check-endpoints.py "$ADB_PORT" "$PREVIEW_PORT"
  "${D[@]}" exec -T android-preview getent passwd root
  adb shell cat /data/local/tmp/android-preview-smoke.txt | tr -d '\r' | grep -Fx android-preview-persistence
  adb exec-out screencap -p > "verification/${COMPOSE_PROJECT_NAME}-restart-${cycle}.png"
  curl -fsS --max-time 10 "http://127.0.0.1:${PREVIEW_PORT}/vnc.html" >/dev/null
done
python3 - "$COMPOSE_PROJECT_NAME" <<'PY'
import sys
from pathlib import Path
files=list(Path('verification').glob(sys.argv[1]+'-*.png'))
assert len(files)==3
for p in files:
    assert p.stat().st_size>100 and p.read_bytes()[:8]==b'\x89PNG\r\n\x1a\n', str(p)
print('Three valid PNG files captured; visually inspect their contents separately.')
PY
echo 'PASS: boot, ADB, VNC health, WebSocket upgrade, root entry and data marker after two restarts.'
echo 'Manual browser test still required: visible phone, mouse/keyboard, Canvas integration.'
echo "Preview on Docker host: http://127.0.0.1:${PREVIEW_PORT}/vnc.html?autoconnect=true&resize=scale"
