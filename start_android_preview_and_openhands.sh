#!/usr/bin/env bash
# Fresh, separate local OpenHands + emulator stack. Existing backend: start_android_preview_only.sh.
set -euo pipefail
cd "$(dirname "$0")"
docker info >/dev/null
[[ -c /dev/kvm ]] || { echo 'Missing /dev/kvm. Enable KVM first; see README.' >&2; exit 1; }
mode=$(stat -c '%a' /dev/kvm)
[[ $((8#$mode & 0060)) -eq 48 ]] || { echo 'KVM device group needs read/write access; see README.' >&2; exit 1; }
docker compose -f compose.local.yaml config --quiet
docker compose -f compose.local.yaml up -d --build --wait --wait-timeout 600
canvas_binding=$(docker compose -f compose.local.yaml port openhands 8000)
preview_binding=$(docker compose -f compose.local.yaml port android-preview 6080)
tools_binding=$(docker compose -f compose.local.yaml port build-tools 8080)
echo
echo 'Ready: separate local OpenHands + Android Preview installation.'
echo "1. Open OpenHands: http://127.0.0.1:${canvas_binding##*:}/canvas/"
echo '   Use this address, even if another OpenHands instance is already open.'
echo '2. Go to Customize > Apps > Add app. Enter App source:'
echo '   /home/openhands/.openhands/local-apps/android-live-preview'
echo '   This is a path inside the OpenHands container, not a host folder.'
echo '3. Install and enable Android Live Preview; accept Enable trusted app.'
echo '4. Open Android Preview in the sidebar. In preview settings enter:'
echo "   noVNC URL: http://127.0.0.1:${preview_binding##*:}/"
echo '5. In Build Tools > Configure enter:'
echo "   Build Tools URL: http://127.0.0.1:${tools_binding##*:}/"
echo '   Access token: paste the token below, then click Connect.'
echo '6. Create/open your Android project under /projects/PROJECT_NAME in OpenHands.'
echo 'To read the token again: docker compose -f compose.local.yaml exec -T build-tools cat /run/tokens/build-tools-token'
echo 'Build Tools token (private):'
docker compose -f compose.local.yaml exec -T build-tools cat /run/tokens/build-tools-token
echo 'Recommended OpenHands settings (not required for the live preview itself):'
echo '  Native Tool Calling: Enabled - use direct tool calls with a compatible model, e.g. terminal or configured MCP tools.'
echo '  Disable Vision: False - allow screenshot analysis when the model and integration support image input.'
echo 'These settings do not automatically send the live preview to the agent.'
