#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
: "${OH_CONTAINER:?Select a running OpenHands container, or use bash start_android_preview_only.sh}"
PROJECTS_PATH=${PROJECTS_PATH:-/projects}
TOOLS_BIND=${TOOLS_BIND:-127.0.0.1}
TOOLS_PORT=${TOOLS_PORT:-6081}
PREVIEW_PORT=${PREVIEW_PORT:-6080}
: "${CANVAS_ORIGINS:?Set exact Canvas origin(s), or use bash start_android_preview_only.sh}"
TOOLS_NAME=${TOOLS_NAME:-android-preview-build-tools}
BUILD_TOOLS_ALLOW_UNAUTHENTICATED=${BUILD_TOOLS_ALLOW_UNAUTHENTICATED:-0}
DEVICE_ARGS=()
if [[ ${PREVIEW_DEVICE_CONTROLS:-0} == 1 && "$BUILD_TOOLS_ALLOW_UNAUTHENTICATED" == 0 ]]; then
    : "${DEVICE_NETWORK:?Device controls require the preview network}"
    DEVICE_ARGS=(--network "$DEVICE_NETWORK" -e PREVIEW_DEVICE_CONTROLS=1 --tmpfs /tmp:rw,noexec,nosuid,size=16m)
fi
[[ "$BUILD_TOOLS_ALLOW_UNAUTHENTICATED" == 0 || "$BUILD_TOOLS_ALLOW_UNAUTHENTICATED" == 1 ]] || { echo 'Expected authentication mode 0 or 1'; exit 1; }
python3 - "$TOOLS_BIND" "$TOOLS_PORT" "$BUILD_TOOLS_ALLOW_UNAUTHENTICATED" <<'PY'
import ipaddress,sys
host,port,mode=sys.argv[1:]
assert 1 <= int(port) <= 65535, 'Invalid port'
addr=ipaddress.IPv4Address(host)
if not any(addr in ipaddress.ip_network(net) for net in ('127.0.0.0/8','10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')):
    sys.exit('Build Tools requires loopback or an explicit private IPv4 bind; never use 0.0.0.0')
PY
if docker info >/dev/null 2>&1; then D=(docker); else sudo -v; D=(sudo docker); fi
OH_HOME=$("${D[@]}" exec "$OH_CONTAINER" sh -c 'printf %s "$HOME"')
[[ "$OH_HOME" == /* ]] || { echo 'Cannot detect OpenHands home directory'; exit 1; }
OH_DATA=${OH_DATA:-$OH_HOME/.openhands}
APP_PATH=${APP_PATH:-$OH_DATA/local-apps/android-live-preview}
umask 077
# Keep the token out of Git in both fresh and existing project trees.
touch .gitignore
grep -qxF .build-tools/ .gitignore || printf "\n.build-tools/\n" >> .gitignore
mkdir -p .build-tools
TOKEN_ARGS=()
chmod 700 .build-tools
if [[ "$BUILD_TOOLS_ALLOW_UNAUTHENTICATED" == 0 ]]; then
    if [[ ! -s .build-tools/token ]]; then
        python3 -c 'import secrets; print(secrets.token_urlsafe(36))' > .build-tools/token
    fi
    chmod 444 .build-tools/token
    TOKEN_ARGS=(--mount "type=bind,source=$PWD/.build-tools/token,target=/run/build-tools-token,readonly")
else
    echo 'WARNING: anyone who can reach the Build Tools port can read APKs and logs.'
fi
UID_GID=$("${D[@]}" exec "$OH_CONTAINER" sh -c 'printf "%s:%s" "$(id -u)" "$(id -g)"')
# Resolve only the two known mounts; do not mount other OpenHands data or Docker socket.
MOUNTS=$("${D[@]}" inspect "$OH_CONTAINER" --format '{{json .Mounts}}')
mapfile -t MOUNT_ARGS < <(MOUNTS="$MOUNTS" PROJECTS_PATH="$PROJECTS_PATH" OH_DATA="$OH_DATA" python3 - <<'PY'
import json,os,sys
m=json.loads(os.environ['MOUNTS'])
for dest,target,sub in [(os.environ['PROJECTS_PATH'],'/projects',''),(os.environ['OH_DATA'],'/monitor','build-monitor')]:
    found=next((x for x in m if x['Destination']==dest),None)
    if not found: sys.exit('Required mount not found: '+dest)
    if found['Type']=='volume':
        print('type=volume,source='+found['Name']+',target='+target+',readonly'+(',volume-subpath='+sub if sub else ''))
    elif found['Type']=='bind':
        print('type=bind,source='+found['Source']+('/'+sub if sub else '')+',target='+target+',readonly')
    else: sys.exit('Unsupported mount type')
PY
)
[[ ${#MOUNT_ARGS[@]} -eq 2 ]] || { echo 'Could not resolve mounts'; exit 1; }
"${D[@]}" exec "$OH_CONTAINER" mkdir -p "$OH_DATA/build-monitor/records" "$OH_DATA/build-monitor/logs"
"${D[@]}" build -t android-preview-build-tools:0.4.0-rc.9 build-tools
if "${D[@]}" inspect --type container "$TOOLS_NAME" >/dev/null 2>&1; then
    owner=$("${D[@]}" inspect "$TOOLS_NAME" --format '{{index .Config.Labels "org.android-preview.component"}}')
    [[ $owner == build-tools ]] || { echo 'Container name already in use'; exit 1; }
    previous_agent=$("${D[@]}" inspect "$TOOLS_NAME" --format '{{index .Config.Labels "org.android-preview.agent"}}')
    [[ -z "$previous_agent" || "$previous_agent" == "<no value>" || "$previous_agent" == "$OH_CONTAINER" ]] || { echo 'Build Tools belongs to another selected backend; use a different TOOLS_NAME and TOOLS_PORT or explicitly remove the old bridge'; exit 1; }
    "${D[@]}" rm -f "$TOOLS_NAME" >/dev/null
fi
"${D[@]}" run -d --name "$TOOLS_NAME" --label org.android-preview.component=build-tools --label "org.android-preview.agent=$OH_CONTAINER" \
    --restart unless-stopped --user "$UID_GID" --cap-drop ALL --read-only \
    -p "$TOOLS_BIND:$TOOLS_PORT:8080" -e "CANVAS_ORIGINS=$CANVAS_ORIGINS" \
    --mount "${MOUNT_ARGS[0]}" --mount "${MOUNT_ARGS[1]}" \
    -e "BUILD_TOOLS_ALLOW_UNAUTHENTICATED=$BUILD_TOOLS_ALLOW_UNAUTHENTICATED" \
    "${TOKEN_ARGS[@]}" "${DEVICE_ARGS[@]}" \
    android-preview-build-tools:0.4.0-rc.9
# Check readiness without putting the token on the command line or in output.
python3 - "$TOOLS_BIND" "$TOOLS_PORT" "$BUILD_TOOLS_ALLOW_UNAUTHENTICATED" "$CANVAS_ORIGINS" <<'PY'
import urllib.request,json,sys,time
from pathlib import Path
host='127.0.0.1' if sys.argv[1]=='0.0.0.0' else sys.argv[1]
url=f'http://{host}:{sys.argv[2]}/api/dashboard'
token='' if sys.argv[3]=='1' else Path('.build-tools/token').read_text().strip()
for _ in range(20):
    try:
        req=urllib.request.Request(url,headers={'Authorization':'Bearer '+token} if token else {})
        with urllib.request.urlopen(req,timeout=5) as res: data=json.load(res)
        for origin in filter(None,sys.argv[4].split(',')):
            h={'Origin':origin}; h.update({'Authorization':'Bearer '+token} if token else {})
            with urllib.request.urlopen(urllib.request.Request(url,headers=h),timeout=5) as r:
                assert r.headers.get('Access-Control-Allow-Origin')==origin
        print('Build Tools ready; projects:',len(data['projects']))
        break
    except Exception: time.sleep(1)
else: sys.exit('Build Tools did not respond; inspect its Docker logs')
PY
# Update app source only. Installed Canvas copy updates via Customize > Apps > Update.
"${D[@]}" exec "$OH_CONTAINER" mkdir -p "$APP_PATH"
"${D[@]}" exec "$OH_CONTAINER" sh -c 'if [ -f "$1/extension.js" ]; then mkdir -p "$2/preview-app-backups"; cp -a "$1" "$2/preview-app-backups/android-preview-$(date +%Y%m%d-%H%M%S)"; fi' sh "$APP_PATH" "$OH_DATA"
STAGING=$(mktemp -d)
trap 'rm -rf "$STAGING"' EXIT
cp -a app/. "$STAGING/"
python3 - "$STAGING/extension.js" "$TOOLS_PORT" "$BUILD_TOOLS_ALLOW_UNAUTHENTICATED" "$PREVIEW_PORT" <<'PY'
import sys
from pathlib import Path
p=Path(sys.argv[1]); s=p.read_text(); port=int(sys.argv[2]); anonymous='true' if sys.argv[3]=='1' else 'false'
old='const localBuildTools = {port:6081, anonymous:false};'
assert s.count(old)==1, 'Local configuration marker missing'
preview_port=int(sys.argv[4]); assert 1 <= preview_port <= 65535
assert s.count('const localPreviewPort = 6080;')==1
s=s.replace(old,f'const localBuildTools = {{port:{port}, anonymous:{anonymous}}};')
p.write_text(s.replace('const localPreviewPort = 6080;',f'const localPreviewPort = {preview_port};'))
PY
chmod a+rx "$STAGING"
chmod a+r "$STAGING"/*
tar -C "$STAGING" -cf - . | "${D[@]}" cp - "$OH_CONTAINER:$APP_PATH/"
"${D[@]}" exec -u 0 "$OH_CONTAINER" chown -R "$UID_GID" "$APP_PATH"
echo "App source: $APP_PATH"
echo "Preview port: $PREVIEW_PORT"
echo "Build Tools URL: http://$TOOLS_BIND:$TOOLS_PORT/"
if [[ "$BUILD_TOOLS_ALLOW_UNAUTHENTICATED" == 0 ]]; then
    echo 'Token (private; paste only into Build Tools settings):'
    cat .build-tools/token
else
    echo 'Token-free mode active. Use only a trusted private network.'
fi
echo 'In Canvas: Customize > Apps > Update, then open Android Live Preview.'
echo 'Recommended OpenHands settings (not required for the live preview itself):'
echo '  Native Tool Calling: Enabled - use direct tool calls with a compatible model, e.g. terminal or configured MCP tools.'
echo '  Disable Vision: False - allow screenshot analysis when the model and integration support image input.'
echo 'These settings do not automatically send the live preview to the agent.'
