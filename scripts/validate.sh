#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
node --check app/extension.js
node --test tests/url.test.mjs
for script in docker/entrypoint.sh docker/openhands/*.sh scripts/*.sh start_android_preview_only.sh start_android_preview_and_openhands.sh build-tools/install.sh; do bash -n "$script"; done
python3 -m unittest discover -s tests -p 'test_*.py' -v
python3 - <<'PY'
import json, ast
from pathlib import Path
from xml.etree import ElementTree
app=Path('app')
m=json.loads((app/'canvas-extension.json').read_text())
assert m['schema_version']==1
version=m['version']
assert json.loads((app/'package.json').read_text())['version']==version
assert f'v{version}' in (app/'extension.js').read_text()
assert f"VERSION = '{version}'" in Path('scripts/start.py').read_text()
assert f'android-preview-build-tools:{version}' in Path('build-tools/install.sh').read_text()
assert f'android-preview:{version}' in Path('compose.yaml').read_text()
assert m['contributes']['pages'][0]['id']=='preview'
for key in ('entrypoint','icon'):
    assert (app/m[key]).is_file()
ElementTree.parse(app/'icon.svg')
ElementTree.parse('docker/openbox.xml')
for folder in ('docker','scripts','tests','build-tools'):
    for p in Path(folder).glob('*.py'): ast.parse(p.read_text())
ast.parse(Path('build-tools/monitor').read_text())
print('Manifest, SVG, XML and Python syntax OK')
PY
if command -v docker >/dev/null && docker compose version >/dev/null 2>&1; then
  docker compose config --quiet
  docker compose -f compose.yaml -f compose.snap.yaml config --quiet
  docker compose -f compose.local.yaml config --quiet
  echo 'Compose configuration OK'
else
  echo 'SKIPPED: Docker Compose unavailable'
fi
