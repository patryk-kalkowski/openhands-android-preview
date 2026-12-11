#!/usr/bin/env python3
"""Start the preview and discover a supported local OpenHands Docker installation."""
import argparse
import copy
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
VERSION = '0.4.0-rc.9'
ADB = 'tcp:android-preview:5037'


def docker_command():
    if sp.run(['docker', 'info'], stdout=sp.DEVNULL, stderr=sp.DEVNULL).returncode == 0:
        return ['docker']
    sp.run(['sudo', '-v'], check=True)
    return ['sudo', 'docker']


def run(cmd, **kwargs):
    return sp.run(cmd, check=True, **kwargs)


def out(cmd, **kwargs):
    return sp.check_output(cmd, text=True, **kwargs).strip()


def inspect(d, name):
    return json.loads(out(d + ['inspect', name]))[0]


def containers(d, running=True):
    ids = out(d + ['ps', '-q' if running else '-aq']).splitlines()
    return json.loads(out(d + ['inspect', *ids])) if ids else []


def env_of(info):
    return dict(x.split('=', 1) for x in info['Config'].get('Env', []) if '=' in x)


def private_ipv4(host):
    try:
        ip = ipaddress.IPv4Address(host)
        return any(ip in ipaddress.ip_network(n) for n in ('127.0.0.0/8', '10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16'))
    except ValueError:
        return False


def published(info, port):
    return (info.get('NetworkSettings', {}).get('Ports') or {}).get(f'{port}/tcp') or []


def agent_candidates(infos):
    """Find likely Canvas backends, not Android/ADB/Maestro sidecars.

    Image repository, Compose service and mounts are signals, not a proof of
    compatibility. Explicit selection also supports custom images/names.
    """
    import re
    result = []
    for i in infos:
        if not i.get('State', {}).get('Running', True):
            continue
        cfg = i.get('Config') or {}
        labels = cfg.get('Labels') or {}
        repo = cfg.get('Image', '').split('@', 1)[0].rsplit('/', 1)[-1].split(':', 1)[0].lower()
        image = cfg.get('Image', '').lower()
        name = i.get('Name', '').lstrip('/').lower()
        service = labels.get('com.docker.compose.service', '').lower()
        mounts = {m['Destination'] for m in i.get('Mounts', [])}
        role = ' '.join((repo, service))
        helper = r'(?:^|[-_ /])(?:adb|android|maestro|runtime|sandbox|build-tools|proxy)(?:$|[-_ /])'
        if labels.get('org.android-preview.component') or re.search(helper, role):
            continue
        image_signal = ('openhands' in image or 'all-hands-ai' in image) and ('canvas' in repo or 'openhands' in repo)
        named_signal = not re.search(helper, name) and 'openhands' in (name + ' ' + service) and (bool(published(i, int(os.getenv('OH_CANVAS_PORT', '8000')))) or os.getenv('PROJECTS_PATH', '/projects') in mounts)
        if image_signal or named_signal:
            result.append(i)
    return sorted(result, key=lambda i: i['Name'].lstrip('/').casefold())


def describe_agent(info):
    ports = published(info, int(os.getenv('OH_CANVAS_PORT', '8000')))
    bindings = ', '.join(f"{p['HostIp']}:{p['HostPort']}" for p in ports) or 'no published Canvas port detected'
    return f"{info['Name'].lstrip('/')}  ({bindings})  [{info['Config'].get('Image', '?')}]"


def local_agent(d, infos, requested=None, *, interactive=None, read=input):
    if requested:
        info = inspect(d, requested)
        if not info['State']['Running']:
            raise RuntimeError(f'{requested} is not running')
        print('Selected OpenHands:', describe_agent(info), flush=True)
        return info
    candidates = agent_candidates(infos)
    if not candidates:
        print('No OpenHands backend detected. Starting standalone emulator.', flush=True)
        return None
    if len(candidates) == 1:
        print('Detected OpenHands:', describe_agent(candidates[0]), flush=True)
        return candidates[0]
    print('Detected OpenHands backends:', flush=True)
    for n, info in enumerate(candidates, 1):
        print(f'  [{n}] {describe_agent(info)}', flush=True)
    print('  [0] Standalone emulator (do not change OpenHands)', flush=True)
    if interactive is None:
        interactive = sys.stdin.isatty()
    if not interactive:
        raise RuntimeError('Several backends detected. Use --container NAME / OH_CONTAINER=NAME or --preview-only for unattended startup.')
    while True:
        try:
            choice = read(f'Select OpenHands instance [0-{len(candidates)}]: ').strip()
        except (EOFError, KeyboardInterrupt):
            raise RuntimeError('Selection cancelled; no environment changes made.') from None
        if choice.isdecimal() and len(choice) <= len(str(len(candidates))) + 2:
            index = int(choice)
            if index == 0:
                return None
            if 1 <= index <= len(candidates):
                return candidates[index-1]
        print('Enter a number from the list.', flush=True)


def find_preview(infos, project=None):
    matches = []
    for i in infos:
        labels = i['Config'].get('Labels') or {}
        if labels.get('com.docker.compose.service') != 'android-preview':
            continue
        if project:
            if labels.get('com.docker.compose.project') == project:
                matches.append(i)
        elif labels.get('com.docker.compose.project.working_dir') == str(ROOT):
            matches.append(i)
    if len(matches) > 1:
        raise RuntimeError('Multiple preview containers found; set PREVIEW_PROJECT explicitly.')
    return matches[0] if matches else None


def default_bind(agent):
    if agent:
        for p in published(agent, int(os.getenv('OH_CANVAS_PORT', '8000'))):
            if private_ipv4(p['HostIp']):
                return p['HostIp']
    return '127.0.0.1'


def compose_bindings(config, target):
    ports = [p for p in config['services']['android-preview']['ports'] if int(p['target']) == target]
    if len(ports) != 1:
        raise RuntimeError(f'Expected exactly one published port for {target}')
    p = ports[0]
    return p.get('host_ip') or '0.0.0.0', int(p['published'])


def compose_command(d, project):
    cmd = d + ['compose', '-p', project, '-f', 'compose.yaml']
    if (ROOT / 'compose.override.yaml').exists():
        cmd += ['-f', 'compose.override.yaml']
    binary = shutil.which('docker') or ''
    is_snap = binary.startswith('/snap/') or os.path.realpath(binary).endswith('/snap')
    if os.getenv('PREVIEW_SNAP', 'auto') == '1' or (os.getenv('PREVIEW_SNAP', 'auto') == 'auto' and is_snap):
        # Do not add a duplicate override if migration already enabled it.
        cmd += ['-f', 'compose.snap.yaml']
        print('Docker Snap compatibility enabled.', flush=True)
    return cmd


def agent_data(d, agent):
    name = agent['Name'].lstrip('/')
    home = out(d + ['exec', name, 'sh', '-c', 'printf %s "$HOME"'])
    mounts = {m['Destination'] for m in agent.get('Mounts', [])}
    data = os.getenv('OH_DATA', home + '/.openhands')
    projects = os.getenv('PROJECTS_PATH', '/projects')
    if not {data, projects} <= mounts:
        raise RuntimeError(f'Unsupported OpenHands mounts: expected {data} and {projects}. Set OH_DATA/PROJECTS_PATH if different.')
    app = os.getenv('APP_PATH', data + '/local-apps/android-live-preview')
    return name, data, projects, app


def canvas_origins(agent, bind, extras=None):
    if extras:
        return extras
    origins = set()
    # Only the selected backend gets automatic access to its artifacts.
    for p in published(agent, int(os.getenv('OH_CANVAS_PORT', '8000'))):
        host, port = p['HostIp'], p['HostPort']
        if host in ('0.0.0.0', '::'):
            host = bind
        if host == '127.0.0.1':
            origins.add(f'http://localhost:{port}')
        if private_ipv4(host):
            origins.add(f'http://{host}:{port}')
    if not origins:
        raise RuntimeError('Could not infer Canvas browser origin. Set CANVAS_ORIGINS to its exact HTTP(S) URL origin.')
    return ','.join(sorted(origins))


def canvas_http_ready(origin):
    """Probe the local published frontend, not a backend JSON endpoint.

    Do not follow redirects or use proxy environment settings. HTTPS and remote
    reverse proxies need explicit CANVAS_ORIGINS.
    """
    import http.client
    from urllib.parse import urlsplit
    u = urlsplit(origin)
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=2)
    try:
        conn.request('GET', '/canvas')
        response = conn.getresponse()
        return response.status == 200 and response.getheader('Content-Type', '').split(';')[0].strip().lower() == 'text/html'
    except (OSError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def discover_canvas_origins(agent, infos, bind, explicit=None, *, probe=None):
    """Prefer the selected backend's actual frontend; otherwise a unique local frontend."""
    if explicit:
        return explicit
    probe = probe or canvas_http_ready
    def verified(info):
        try:
            origins = canvas_origins(info, bind).split(',')
        except RuntimeError:
            return []
        return [origin for origin in origins if probe(origin)]
    own = verified(agent)
    if own:
        return ','.join(own)
    frontends = []
    for info in agent_candidates(infos):
        if info['Name'] == agent['Name']:
            continue
        origins = verified(info)
        if origins:
            frontends.append((info['Name'], origins))
    if len(frontends) == 1:
        name, origins = frontends[0]
        print('Separate Canvas frontend detected:', name, ','.join(origins), flush=True)
        return ','.join(origins)
    if frontends:
        raise RuntimeError('Several Canvas frontends detected: ' + '; '.join(n + ' ' + ','.join(o) for n,o in frontends) + '. Set CANVAS_ORIGINS explicitly.')
    raise RuntimeError('No local HTML frontend at /canvas detected. Set CANVAS_ORIGINS to the actual browser origin (not just the backend API).')


def original_default_network(info, config, service):
    """Use live route via gateway (no DNS or remote service needed), with explicit-priority fallback."""
    nets = config['services'][service].get('networks') or {'default': None}
    # If already using priorities, retain the configured preferred network.
    priorities = [(int((v or {}).get('gw_priority', 0)), k) for k,v in nets.items()]
    top = max(p[0] for p in priorities)
    winners = [k for p,k in priorities if p == top]
    if len(winners) == 1:
        return winners[0]
    if len(nets) == 1:
        return next(iter(nets))
    # Multi-network equal priority is not safe to guess. Prefer the actual current source IP.
    return None


def adb_ready(d, name, network, preview):
    try:
        info = inspect(d, name)
        if env_of(info).get('ADB_SERVER_SOCKET') != ADB or network not in info['NetworkSettings']['Networks']:
            return False
        expected = {p['IPAddress'] for n,p in preview['NetworkSettings']['Networks'].items() if n in info['NetworkSettings']['Networks']} - {''}
        actual = set(out(d + ['exec', name, 'python3', '-c', 'import socket; print(" ".join(socket.gethostbyname_ex("android-preview")[2]))'], timeout=10).split())
        return bool(actual) and actual <= expected and out(d + ['exec', name, 'adb', 'shell', 'getprop', 'sys.boot_completed'], timeout=20) == '1'
    except (sp.SubprocessError, KeyError):
        return False


def wrapper_plan(d, name, data, projects):
    """Inspect monitor files and environment without changing the backend."""
    bindir = data + '/android-preview/bin'
    oldpath = out(d + ['exec', name, 'sh', '-c', 'printf %s "$PATH"'])
    installed = []
    for tool in ('flutter','gradle','npm','npx','yarn','pnpm','dotnet','react-native','expo','eas'):
        real = out(d + ['exec', name, 'sh', '-c', 'command -v "$1" || true', 'sh', tool])
        if not real or not real.startswith('/'):
            continue
        if tool == 'flutter' and '/build-monitor/' in real:
            print('Existing Flutter Build Monitor retained.', flush=True)
            continue
        installed.append(tool)
    expected={'PREVIEW_PROJECTS_DIR':projects,'PREVIEW_MONITOR_DIR':data+'/build-monitor'}
    if oldpath.split(':')[0] != bindir:
        expected['PATH']=bindir+':'+':'.join(x for x in oldpath.split(':') if x!=bindir)
    existing=env_of(inspect(d,name))
    probe = '''import hashlib,json,os,sys
from pathlib import Path
base=Path(sys.argv[1]); monitor=base/'android-preview-build'
digest=hashlib.sha256(monitor.read_bytes()).hexdigest() if monitor.is_file() and not monitor.is_symlink() and os.access(monitor,os.X_OK) else None
shims={name:os.readlink(base/name) if (base/name).is_symlink() else None for name in sys.argv[2:]}
print(json.dumps({'digest':digest,'shims':shims}))'''
    current = json.loads(out(d + ['exec', name, 'python3', '-c', probe, bindir, *installed]))
    digest = hashlib.sha256((ROOT / 'build-tools/monitor').read_bytes()).hexdigest()
    return dict(bindir=bindir, tools=installed,
                environment={k:v for k,v in expected.items() if existing.get(k)!=v},
                install=current['digest'] != digest or any(current['shims'].get(t) != 'android-preview-build' for t in installed))


def install_wrapper(d, name, plan):
    """Apply an already approved monitor plan."""
    if not plan['install']:
        return
    bindir = plan['bindir']
    run(d + ['exec', name, 'mkdir', '-p', bindir])
    with (ROOT / 'build-tools/monitor').open('rb') as f:
        run(d + ['exec', '-i', name, 'sh', '-c', 'umask 022; cat > "$1/.monitor-new"; chmod 755 "$1/.monitor-new"; mv "$1/.monitor-new" "$1/android-preview-build"', 'sh', bindir], stdin=f)
    for tool in plan['tools']:
        run(d + ['exec', name, 'sh', '-c', 'ln -sfn android-preview-build "$1/$2"', 'sh', bindir, tool])
    print('Universal Build Monitor installed; PATH shims: '+(', '.join(plan['tools']) or 'none'), flush=True)
    print('For ./gradlew or custom commands use: '+bindir+'/android-preview-build -- ./gradlew assembleDebug', flush=True)


def confirm_agent_changes(name, changes, *, approved=False, interactive=None, read=None):
    """Confirm backend changes; Enter accepts in an interactive terminal."""
    print(f'Planned changes to OpenHands container {name}:', flush=True)
    for change in changes:
        print('  - ' + change, flush=True)
    if approved:
        print('Approved by --accept-agent-changes.', flush=True)
        return True
    if interactive is None:
        interactive = sys.stdin.isatty()
    if not interactive:
        print('No interactive terminal: OpenHands changes skipped. Rerun interactively or use --accept-agent-changes.', flush=True)
        return False
    read = read or input
    try:
        answer = read('Apply these changes to OpenHands? [Y/n]: ').strip().casefold()
    except (EOFError, KeyboardInterrupt):
        print('\nOpenHands changes cancelled.', flush=True)
        return False
    return answer in ('', 'y', 'yes', 't', 'tak')


def restore_files(old):
    for path, content in old.items():
        if content is None:
            path.unlink(missing_ok=True)
        else:
            write_private(path, content)


def write_private(path, content):
    # Compose dotenv files may contain credentials. Never make backups public.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(content)


def recreate_checked(command, workdir, verify, old, rollback_command):
    """Restore prior Compose files and attempt to restore service on failure."""
    try:
        run(command, cwd=workdir)
        if not verify():
            raise RuntimeError('Agent verification failed after recreation.')
    except (RuntimeError, OSError, sp.SubprocessError) as exc:
        restore_files(old)
        try:
            run(rollback_command, cwd=workdir)
        except (OSError, sp.SubprocessError) as rollback_exc:
            raise RuntimeError('Previous Compose files restored; service rollback failed. Inspect Docker logs and backups.') from rollback_exc
        raise RuntimeError('Agent update failed; previous Compose files restored and service reapplied. Verify its health.') from exc


def agent_api_ready(d, name):
    # Only use a local endpoint; never send credentials or make a model request.
    port = int(os.getenv('OH_CANVAS_PORT', '8000'))
    try:
        run(d + ['exec', name, 'python3', '-c',
                 'import http.client,sys; c=http.client.HTTPConnection("127.0.0.1",int(sys.argv[1]),timeout=3); c.request("GET","/server_info"); r=c.getresponse(); sys.exit(0 if r.status==200 else 1)', str(port)],
            timeout=8, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
        return True
    except (OSError, sp.SubprocessError):
        return False


def connect_agent(d, agent, preview, network, data, projects, allow_change=True, *, approved=False):
    name = agent['Name'].lstrip('/')
    ready = adb_ready(d, name, network, preview)
    if not allow_change:
        if not ready:
            raise RuntimeError('ADB not yet connected. Run without --keep-agent to configure it.')
        print('Existing ADB connection verified; OpenHands configuration and monitor unchanged.', flush=True)
        return True
    monitor = wrapper_plan(d, name, data, projects)
    newenv = monitor['environment']
    monitor_changes = [f"Install/update the build monitor and PATH shims in {monitor['bindir']}"] if monitor['install'] else []
    if ready and not newenv:
        if monitor_changes:
            if not confirm_agent_changes(name, monitor_changes, approved=approved):
                return False
            install_wrapper(d, name, monitor)
        print('Existing ADB connection verified; agent container unchanged.', flush=True)
        return True
    labels = agent['Config'].get('Labels') or {}
    required = ('com.docker.compose.project', 'com.docker.compose.service', 'com.docker.compose.project.working_dir', 'com.docker.compose.project.config_files')
    if not all(labels.get(k) for k in required):
        raise RuntimeError('Automatic persistent ADB configuration requires an OpenHands Compose project; see README for manual connection.')
    workdir = Path(labels[required[2]])
    service = labels[required[1]]
    base = d + ['compose', '--project-directory', str(workdir), '-p', labels[required[0]]]
    envfiles = [Path(f) for f in labels.get('com.docker.compose.project.environment_file', '').split(',') if f]
    envfiles = [f if f.is_absolute() else workdir / f for f in envfiles]
    for path in envfiles:
        if not path.is_file():
            raise RuntimeError(f'Original Compose environment file is missing: {path}')
        base += ['--env-file', str(path)]
    files = [str(Path(f)) for f in labels[required[3]].split(',')]
    explicit = base + [a for f in files for a in ('-f', f)]
    config = json.loads(out(explicit + ['config', '--format', 'json'], cwd=workdir))
    target = config['services'][service]
    if target.get('network_mode'):
        raise RuntimeError('Agent uses network_mode; automatic bridge configuration is unsupported.')
    networks = copy.deepcopy(target.get('networks') or {'default': None})
    original = original_default_network(agent, config, service)
    if original is None:
        # Determine route source via a UDP socket; no packet sent.
        src = out(d + ['exec', name, 'python3', '-c', 'import socket; s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.connect(("192.0.2.1",9)); print(s.getsockname()[0]); s.close()'])
        original = next((k for k in networks if agent['NetworkSettings']['Networks'].get(config['networks'][k]['name'], {}).get('IPAddress') == src), None)
    if original is None:
        raise RuntimeError('Cannot identify the original default network; refusing to alter agent routes.')
    key = next((k for k in networks if config['networks'][k]['name'] == network), None) or 'android_preview_external'
    if key in config['networks'] and config['networks'][key]['name'] != network:
        raise RuntimeError('Preview network key already belongs to another network.')
    if original == key:
        raise RuntimeError('Preview network is currently the default route; configure original route manually.')
    highest = max([int((v or {}).get('gw_priority', 0)) for v in networks.values()] + [0])
    networks[original] = dict(networks[original] or {}, gw_priority=max(100, highest + 1))
    networks[key] = dict(networks.get(key) or {}, gw_priority=0)
    override = workdir / 'compose.android-preview.yaml'
    # --env-file disables the default .env. Persist COMPOSE_FILE in the last
    # original env file so both this run and the user's usual command retain it.
    envfile = envfiles[-1] if envfiles else workdir / '.env'
    if any(':' in f or '\n' in f for f in files):
        raise RuntimeError('Unsupported Compose filename for COMPOSE_FILE.')
    # Keep existing override content when owned by this project (e.g. migrated RC.4).
    existing = json.loads(override.read_text()) if override.exists() else {}
    override_services = existing.setdefault('services', {})
    svc = override_services.setdefault(service, {})
    svc.setdefault('environment', {}).update({'ADB_SERVER_SOCKET': ADB, **newenv})
    svc['networks'] = networks
    if key not in config['networks']:
        existing.setdefault('networks', {})[key] = {'external': True, 'name': network}
    if any(p.is_symlink() for p in (override, envfile)):
        raise RuntimeError('Refusing to overwrite symlinked Compose configuration.')
    old = {p: p.read_bytes() if p.exists() else None for p in (override,envfile)}
    import re
    files = [f for f in files if f != str(override)] + [str(override)]
    oldtext = old[envfile].decode() if old[envfile] is not None else ''
    # Quoted values avoid parsing paths containing spaces.
    if any("'" in f for f in files):
        raise RuntimeError('Unsupported quote in Compose file path.')
    envtext = re.sub(r'(?m)^\s*(?:export\s+)?COMPOSE_FILE\s*=.*$', '', oldtext).rstrip()
    changes = [
        f'Connect the agent to Docker network {network}, preserving its original default gateway',
        f'Set ADB_SERVER_SOCKET={ADB}',
        *monitor_changes,
        *(['Update monitor environment: ' + ', '.join(sorted(newenv))] if newenv else []),
        f'Write {override} and update COMPOSE_FILE in {envfile} (back up existing files)',
        f'Recreate only Compose service {service}; running agent tasks will be interrupted',
    ]
    if not confirm_agent_changes(name, changes, approved=approved):
        return False
    install_wrapper(d, name, monitor)
    stamp = str(time.time_ns())
    for p,v in old.items():
        if v is not None:
            write_private(Path(str(p)+'.backup-'+stamp), v)
    try:
        write_private(override, (json.dumps(existing, indent=2)+'\n').encode())
        write_private(envfile, (envtext+"\nCOMPOSE_FILE='"+':'.join(files)+"'\n").encode())
        resolved = json.loads(out(base + ['config','--format','json'], cwd=workdir))
        updated = resolved['services'][service]
        if updated['environment']['ADB_SERVER_SOCKET'] != ADB or key not in updated['networks']:
            raise RuntimeError('Compose override did not take effect.')
        if (updated['networks'][original] or {}).get('gw_priority',0) <= (updated['networks'][key] or {}).get('gw_priority',0):
            raise RuntimeError('Original gateway priority was not preserved.')
        for other in config['services']:
            if other != service and config['services'][other] != resolved['services'][other]:
                raise RuntimeError('Refusing to change an unrelated service: '+other)
    except Exception:
        restore_files(old)
        raise
    check_api = agent_api_ready(d, name)
    def verify():
        # If the existing backend exposed a working API, require it again.
        for attempt in range(12):
            if adb_ready(d, name, network, preview) and (not check_api or agent_api_ready(d, name)):
                return True
            time.sleep(2)
        return False
    print('Recreating only the development container (agent tasks must be idle).', flush=True)
    action = ['up','-d','--no-deps','--no-build',service]
    recreate_checked(base + action, workdir, verify, old, explicit + action)
    print('Persistent ADB connection verified.', flush=True)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--keep-preview', action='store_true', help='require existing healthy preview without rebuild or recreation')
    parser.add_argument('--rebuild-preview', action='store_true', help='explicitly rebuild/recreate the preview instead of reusing a healthy existing one')
    parser.add_argument('--keep-agent', action='store_true', help='verify existing ADB, never recreate OpenHands')
    parser.add_argument('--accept-agent-changes', action='store_true', help='explicitly approve the printed OpenHands configuration/monitor changes without an interactive prompt')
    parser.add_argument('--preview-only', action='store_true', help='start emulator only, skip OpenHands discovery and Build Tools')
    parser.add_argument('--container', help='explicitly select a running OpenHands container (overrides OH_CONTAINER)')
    parser.add_argument('--list-agents', action='store_true', help='list detected backends without changing any containers')
    args = parser.parse_args()
    if args.preview_only and args.container:
        parser.error('--preview-only and --container are mutually exclusive')
    if args.keep_preview and args.rebuild_preview:
        parser.error('--keep-preview and --rebuild-preview are mutually exclusive')
    if args.accept_agent_changes and (args.keep_agent or args.preview_only or args.list_agents):
        parser.error('--accept-agent-changes cannot be combined with --keep-agent, --preview-only or --list-agents')
    os.chdir(ROOT)
    d = docker_command()
    print(f'=== Android Live Preview {VERSION} ===', flush=True)
    running = containers(d)
    if args.list_agents:
        for info in agent_candidates(running):
            print(describe_agent(info))
        return
    requested = args.container or os.getenv('OH_CONTAINER')
    agent = None if args.preview_only else local_agent(d, running, requested)
    # Inspect compatibility before making changes to the agent. Unsupported layouts
    # can still use the standalone emulator; the reason is printed.
    selected_data = None
    if agent:
        try:
            selected_data = agent_data(d, agent)
        except (RuntimeError, sp.SubprocessError) as exc:
            print(f'Automatic integration unavailable: {exc}', flush=True)
            print('Starting emulator only; see README for manual integration.', flush=True)
            agent = None
    requested_project = os.getenv('PREVIEW_PROJECT')
    all_infos = containers(d,False)
    if agent:
        bridge_name = os.getenv('TOOLS_NAME','android-preview-build-tools')
        bridge = next((i for i in all_infos if i['Name'].lstrip('/') == bridge_name), None)
        if bridge:
            labels = bridge['Config'].get('Labels') or {}
            if labels.get('org.android-preview.component') != 'build-tools':
                raise RuntimeError(f'Container name {bridge_name} is already in use; choose TOOLS_NAME.')
            previous = labels.get('org.android-preview.agent')
            if previous and previous != agent['Name'].lstrip('/'):
                raise RuntimeError(f'Existing Build Tools belongs to {previous}; refusing to switch automatically. Use a separate preview project or intentionally retire that bridge first.')
    existing = find_preview(all_infos, requested_project)
    project = requested_project or (existing['Config']['Labels']['com.docker.compose.project'] if existing else 'android-preview')
    if not (ROOT/'.env').exists() and not os.getenv('PREVIEW_BIND'):
        os.environ['PREVIEW_BIND'] = default_bind(agent)
    if not (ROOT/'.env').exists() and not os.getenv('PREVIEW_NETWORK'):
        os.environ['PREVIEW_NETWORK'] = project+'-net'
    if not (ROOT/'.env').exists() and not existing:
        # Persist only derived safe defaults, not credentials.
        defaults = {'PREVIEW_BIND':os.getenv('PREVIEW_BIND','127.0.0.1'),'PREVIEW_NETWORK':os.getenv('PREVIEW_NETWORK',project+'-net')}
        for k in ('PREVIEW_PORT','ADB_BIND','ADB_PORT','PREVIEW_WIDTH','PREVIEW_HEIGHT','EMULATOR_MEMORY','EMULATOR_CORES','EMULATOR_DATA_PARTITION','EMULATOR_DEVICE'):
            if k in os.environ: defaults[k]=os.environ[k]
        if any(not v or any(c in v for c in ('\n','\r','"',"'",'$')) for v in defaults.values()):
            raise RuntimeError('Invalid persisted environment value.')
        (ROOT/'.env').write_text(''.join(f'{k}={v}\n' for k,v in defaults.items()))
    cmd = compose_command(d, project)
    config = json.loads(out(cmd+['config','--format','json']))
    bind, port = compose_bindings(config,6080)
    adb_bind, adb_port = compose_bindings(config,5037)
    network = config['networks']['preview']['name']
    if not private_ipv4(bind) or not private_ipv4(adb_bind):
        raise RuntimeError('Preview and ADB require explicit loopback or private IPv4 bind; never expose to all interfaces.')
    can_reuse = bool(existing and existing['State'].get('Health',{}).get('Status') == 'healthy' and network in existing['NetworkSettings']['Networks'] and all(any(x['HostIp']==ip and int(x['HostPort'])==n for x in published(existing,p)) for p,ip,n in ((6080,bind,port),(5037,adb_bind,adb_port))))
    if args.keep_preview and not can_reuse:
        raise RuntimeError('--keep-preview requires an existing healthy emulator with matching published ports/network.')
    if can_reuse and not args.rebuild_preview:
        print('Existing healthy emulator retained.', flush=True)
        preview=existing
    else:
        run(cmd+['up','-d','--build','--wait','--wait-timeout','600','android-preview'])
        preview=inspect(d,out(cmd+['ps','-q','android-preview']))
    print(f'Preview URL: http://{bind}:{port}/vnc.html?autoconnect=true&resize=scale', flush=True)
    print(f'ADB on Docker host: tcp:{adb_bind}:{adb_port}', flush=True)
    print(f'ADB in Docker network {network}: {ADB}', flush=True)
    if not agent:
        print('No selected OpenHands Docker backend. Emulator is ready; Build Tools not started. See README.', flush=True)
        return
    name,data,projects,app=selected_data
    try:
        origins=discover_canvas_origins(agent,running,bind,os.getenv('CANVAS_ORIGINS'))
    except RuntimeError as exc:
        print(f'Automatic integration unavailable: {exc}', flush=True)
        print('Emulator ready. Rerun with CANVAS_ORIGINS to enable Build Tools; no agent changes made.', flush=True)
        return
    # Check before changing agent (to avoid a failed late port validation).
    tools_port=int(os.getenv('TOOLS_PORT',str(port+1)))
    if not 1<=tools_port<=65535 or tools_port in (port,adb_port):
        raise RuntimeError('Choose a distinct valid TOOLS_PORT.')
    tools_bind=os.getenv('TOOLS_BIND',bind)
    if not private_ipv4(tools_bind):
        raise RuntimeError('Build Tools bind must be loopback or a private IPv4 address.')
    adb_available=out(d+['exec',name,'sh','-c','command -v adb || true'])
    if adb_available or args.keep_agent:
        if not adb_ready(d,name,network,preview) and not args.keep_agent and not all((agent['Config'].get('Labels') or {}).get('com.docker.compose.'+key) for key in ('project','service','project.working_dir','project.config_files')):
            print('Non-Compose backend detected; emulator ready. Configure ADB manually (README), then rerun for Build Tools.', flush=True)
            return
        if not connect_agent(d,agent,preview,network,data,projects,allow_change=not args.keep_agent,approved=args.accept_agent_changes):
            print('OpenHands unchanged. Emulator remains available standalone; Build Tools and app source were not updated.', flush=True)
            return
    else:
        print('Agent has no adb executable. Preview/Build Tools can run; install Android platform-tools and rerun start_android_preview_only.sh for agent control.',flush=True)
    install_env=dict(os.environ,OH_CONTAINER=name,OH_DATA=data,PROJECTS_PATH=projects,APP_PATH=app,
        TOOLS_BIND=tools_bind,TOOLS_PORT=str(tools_port),PREVIEW_PORT=str(port),CANVAS_ORIGINS=origins,
        DEVICE_NETWORK=network,PREVIEW_DEVICE_CONTROLS=os.getenv("PREVIEW_DEVICE_CONTROLS","1"))
    print('=== Start Build Tools and install app source ===', flush=True)
    run(['bash','build-tools/install.sh'],env=install_env)
    print('=== Ready ===', flush=True)
    print('Canvas origins:',origins,flush=True)
    print('Open Canvas > Customize > Apps > Add App > Backend-Local Path (or Update existing app).',flush=True)
    print('Path:',app,flush=True)
    print('Open Android Live Preview; paste the displayed token once per browser session when requested.',flush=True)


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, ValueError, OSError, sp.SubprocessError, KeyError) as e:
        print('Startup failed:', e, file=sys.stderr)
        sys.exit(1)
