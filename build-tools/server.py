#!/usr/bin/env python3
"""Universal Android build dashboard and optional fixed ADB operations. No OpenHands credentials."""
import hmac
import json
import os
import re
import stat
import subprocess
import sys
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from project_info import framework, artifact_paths, artifact_id
import device
from urllib.parse import urlsplit, parse_qs

PROJECTS = Path(os.getenv('PROJECTS_DIR', '/projects'))
MONITOR = Path(os.getenv('MONITOR_DIR', '/monitor'))
TOKEN_FILE = Path(os.getenv('TOKEN_FILE', '/run/build-tools-token'))
ID = re.compile(r'[a-fA-F0-9]{16,64}\Z')
NAME = re.compile(r'[^\x00-\x1f\x7f/\\]{1,160}\Z')
APK = re.compile(r'[A-Za-z0-9_.-]+\.apk\Z')
OPS = {'build', 'analyze', 'test'}
MAX_FILE = 1024**3


def project_path(name):
    if not isinstance(name,str) or not NAME.fullmatch(name) or name.startswith('.'):
        raise ValueError('Invalid project')
    p = PROJECTS / name
    if p.is_symlink() or not p.is_dir():
        raise ValueError('Project not found')
    return p


def safe_file(base, relative):
    """Reject symlinks in every relative component, including the final file."""
    p = base
    for part in Path(relative).parts:
        if part in ('..', '.', '/'):
            raise ValueError('Invalid path')
        p = p / part
        if p.is_symlink():
            raise ValueError('Symbolic links are not served')
    if not p.is_file() or not p.resolve().is_relative_to(base.resolve()):
        raise ValueError('File not found')
    return p


def open_regular(base, relative):
    """Use directory descriptors to reject symlink swaps during download."""
    parts=Path(relative).parts
    if not parts or any(part in ('..', '.', '/') for part in parts):
        raise ValueError('Invalid path')
    flags=os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd=os.open(base,flags)
    try:
        for part in parts[:-1]:
            child=os.open(part,flags,dir_fd=fd)
            os.close(fd)
            fd=child
        filefd=os.open(parts[-1],os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,dir_fd=fd)
        f=os.fdopen(filefd,'rb')
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            f.close()
            raise ValueError('Not a regular file')
        return f
    finally:
        os.close(fd)


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


def records():
    directory = MONITOR / 'records'
    if directory.is_symlink() or not directory.is_dir():
        return []
    out = []
    for p in directory.glob('*.json'):
        try:
            if not ID.fullmatch(p.stem):
                continue
            p = safe_file(MONITOR, 'records/' + p.name)
            if p.stat().st_size > 128*1024:
                continue
            with open_regular(MONITOR, 'records/' + p.name) as f:
                r = json.loads(f.read(128*1024+1))
            if not isinstance(r, dict) or r.get('operation') not in OPS:
                continue
            name = r.get('project') or Path(r.get('project_path', '')).name
            if not isinstance(name, str):
                continue
            project_path(name)
            state = r.get('status')
            if state not in ('running', 'success', 'failed', 'cancelled', 'interrupted'):
                state = 'unknown'
            d = r.get('duration_seconds')
            if not isinstance(d, (int,float)) or not 0 <= d < 1e8:
                d = None
            started = r.get('started_at')
            finished = r.get('finished_at')
            if not isinstance(started, str):
                started = iso(p.stat().st_mtime)
            try:
                log = safe_file(MONITOR, 'logs/' + p.stem + '.log')
                has_log = log.stat().st_size <= MAX_FILE
            except (OSError, ValueError):
                has_log = False
            out.append(dict(id=p.stem, project=name, operation=r['operation'], status=state,
                            started_at=started, finished_at=finished if isinstance(finished,str) else None,
                            duration_seconds=d, build_type=str(r.get('build_type') or '')[:60],
                            log_available=has_log, mtime=p.stat().st_mtime,
                            build_system=str(r.get('build_system') or ('Flutter' if (PROJECTS/name/'pubspec.yaml').is_file() else 'Unknown'))[:60]))
        except (OSError, ValueError, TypeError, AttributeError):
            continue
    return sorted(out, key=lambda x:x['mtime'], reverse=True)


def dashboard():
    all_records = records()
    result = []
    for p in sorted(PROJECTS.iterdir()):
        try:
            p = project_path(p.name)
        except (OSError, ValueError):
            continue
        history = [r for r in all_records if r['project'] == p.name]
        artifacts = []
        detected = framework(p)
        for rel in artifact_paths(p):
            try:
                f = safe_file(p, rel)
                st = f.stat()
                if st.st_size <= MAX_FILE:
                    artifacts.append(dict(id=artifact_id(rel), name=f.name, path=rel, kind=f.suffix[1:].upper(),size=st.st_size,modified=iso(st.st_mtime),mtime=st.st_mtime))
            except (OSError, ValueError):
                continue
        if detected == 'Other' and not artifacts and not history:
            continue
        artifacts.sort(key=lambda x:x['mtime'], reverse=True)
        result.append(dict(name=p.name, framework=detected, artifacts=artifacts, history=history[:12],
                           **{'latest_'+op: next((r for r in history if r['operation']==op),None) for op in OPS}))
    return {'projects':result, 'monitor_available':(MONITOR/'records').is_dir(), 'time':iso(datetime.now().timestamp())}


class Handler(BaseHTTPRequestHandler):
    server_version = 'AndroidPreviewBuildTools/1'
    def log_message(self, fmt, *args):
        # Avoid logging file names, URLs or authorization headers.
        pass

    def origin_allowed(self):
        origin = self.headers.get('Origin')
        return origin is None or origin in self.server.origins

    def cors(self):
        origin = self.headers.get('Origin')
        if origin and origin in self.server.origins:
            self.send_header('Access-Control-Allow-Origin',origin)
            self.send_header('Vary','Origin')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')

    def json(self, code, payload):
        data=json.dumps(payload,allow_nan=False).encode()
        self.send_response(code)
        self.cors()
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self):
        if not self.origin_allowed():
            self.json(403,{'error':'Origin not permitted'})
            return
        self.send_response(204)
        self.cors()
        self.send_header('Access-Control-Allow-Methods','GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers','Authorization, Content-Type')
        self.end_headers()

    def authenticated(self):
        return bool(self.server.token) and hmac.compare_digest(self.headers.get('Authorization','').encode(),('Bearer '+self.server.token).encode())

    def device_enabled(self):
        return getattr(self.server,'device_enabled',False) and not getattr(self.server,'allow_unauthenticated',False)

    def do_POST(self):
        if not self.origin_allowed(): return self.json(403,{'error':'Origin not permitted'})
        if not self.device_enabled(): return self.json(403,{'error':'Device controls disabled'})
        if not self.authenticated(): return self.json(401,{'error':'Build Tools token required'})
        try:
            if self.headers.get('Content-Type','').split(';')[0] != 'application/json': raise ValueError('Expected JSON')
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=4096: raise ValueError('Invalid request length')
            data=json.loads(self.rfile.read(size))
            if not isinstance(data,dict): raise ValueError('Invalid request')
            if self.path=='/api/device/install':
                project=project_path(data.get('project','')); aid=data.get('id','')
                if not isinstance(aid,str) or not ID.fullmatch(aid): raise ValueError('Invalid artifact ID')
                rel=next((x for x in artifact_paths(project) if artifact_id(x)==aid and x.lower().endswith('.apk')),None)
                if rel is None: raise ValueError('APK unavailable')
                with open_regular(PROJECTS,project.name+'/'+rel) as f:
                    result=device.install(f,Path(rel).name)
            else: return self.json(404,{'error':'Unknown endpoint'})
            return self.json(200,result)
        except (ValueError,TypeError,AttributeError,OSError) as exc:
            return self.json(400,{'error':'Invalid or unavailable request'})
        except (RuntimeError,subprocess.TimeoutExpired) as exc:
            return self.json(409,{'error':str(exc)[-500:]})

    def do_GET(self):
        if not self.origin_allowed():
            return self.json(403,{'error':'Origin not permitted'})
        auth=self.headers.get('Authorization','')
        if not getattr(self.server, 'allow_unauthenticated', False) and not hmac.compare_digest(auth.encode(), ('Bearer '+self.server.token).encode()):
            return self.json(401,{'error':'Build Tools token required'})
        url=urlsplit(self.path)
        q=parse_qs(url.query)
        try:
            if url.path=='/api/dashboard':
                return self.json(200,dict(dashboard(),device_controls=self.device_enabled()))
            if url.path=='/api/device':
                if not self.device_enabled() or not self.authenticated(): return self.json(403,{'error':'Device controls disabled or unauthorized'})
                try: return self.json(200,device.status())
                except (RuntimeError,OSError,subprocess.TimeoutExpired) as exc: return self.json(200,{'ready':False,'error':str(exc)[-500:]})
            if url.path in ('/api/apk','/api/artifact'):
                project=project_path(q.get('project',[''])[0])
                base=PROJECTS
                if url.path == '/api/apk': # RC.6 compatibility, Flutter layout only
                    name=q.get('name',[''])[0]
                    if not APK.fullmatch(name): raise ValueError('Invalid APK')
                    rel='build/app/outputs/flutter-apk/'+name
                else:
                    aid=q.get('id',[''])[0]
                    if not ID.fullmatch(aid): raise ValueError('Invalid artifact ID')
                    rel=next((x for x in artifact_paths(project) if artifact_id(x)==aid),None)
                    if rel is None: raise ValueError('Unknown artifact')
                    name=Path(rel).name
                relative=project.name+'/'+rel
            elif url.path=='/api/log':
                rid=q.get('id',[''])[0]
                if not ID.fullmatch(rid): raise ValueError('Invalid log')
                if not any(r['id']==rid and r['log_available'] for r in records()): raise ValueError('Unknown log')
                base=MONITOR
                relative='logs/'+rid+'.log'
                name=rid+'.log'
            else:
                return self.json(404,{'error':'Unknown endpoint'})
            # Refuse non-regular files and final symlinks even if a file changed since listing.
            with open_regular(base,relative) as f:
                s=os.fstat(f.fileno())
                if not stat.S_ISREG(s.st_mode) or s.st_size>MAX_FILE:
                    raise ValueError('File unavailable or too large')
                self.send_response(200)
                self.cors()
                self.send_header('Content-Type','application/octet-stream')
                self.send_header('Content-Disposition',f'attachment; filename="{name}"')
                self.send_header('Content-Length',str(s.st_size))
                self.end_headers()
                remaining=s.st_size
                while remaining:
                    block=f.read(min(1024*1024,remaining))
                    if not block: break
                    self.wfile.write(block)
                    remaining-=len(block)
        except (BrokenPipeError, ConnectionResetError):
            return
        except (OSError, ValueError, TypeError):
            return self.json(404,{'error':'Artifact unavailable or invalid'})


def main():
    allow_unauthenticated=os.getenv('BUILD_TOOLS_ALLOW_UNAUTHENTICATED', '0') == '1'
    token='' if allow_unauthenticated else TOKEN_FILE.read_text().strip()
    if not allow_unauthenticated and len(token)<32: raise SystemExit('A strong token is required')
    if allow_unauthenticated:
        print('WARNING: unauthenticated Build Tools; trusted private network only', flush=True)
    origins={s.strip() for s in os.environ['CANVAS_ORIGINS'].split(',') if s.strip()}
    if not origins or '*' in origins: raise SystemExit('Set exact Canvas origins')
    server=ThreadingHTTPServer(('0.0.0.0',8080),Handler)
    server.token=token
    server.device_enabled=os.getenv("PREVIEW_DEVICE_CONTROLS","0")=="1" and not allow_unauthenticated
    server.allow_unauthenticated=allow_unauthenticated
    server.origins=origins
    server.serve_forever()

if __name__=='__main__': main()
