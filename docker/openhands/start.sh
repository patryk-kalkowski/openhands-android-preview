#!/usr/bin/env bash
set -euo pipefail
python3 - <<'PY'
import os
import shutil
from pathlib import Path
data = Path.home() / '.openhands'
for name in ('records', 'logs'):
    (data / 'build-monitor' / name).mkdir(parents=True, exist_ok=True)
app = data / 'local-apps/android-live-preview'
app.mkdir(parents=True, exist_ok=True)
for source in Path('/opt/android-preview/app').iterdir():
    if source.is_file():
        shutil.copyfile(source, app / source.name)
script = app / 'extension.js'
text = script.read_text()
preview = int(os.environ.get('PREVIEW_PORT', '6080'))
tools = int(os.environ.get('TOOLS_PORT', '6081'))
if not all(1 <= port <= 65535 for port in (preview, tools)):
    raise SystemExit('Invalid preview/Build Tools port')
text = text.replace('const localPreviewPort = 6080;', f'const localPreviewPort = {preview};')
text = text.replace('const localBuildTools = {port:6081, anonymous:false};', f'const localBuildTools = {{port:{tools}, anonymous:false}};')
script.write_text(text)
PY
exec /opt/agent-canvas/entrypoint.sh "$@"
