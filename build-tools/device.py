"""Optional fixed-operation ADB bridge to the bundled emulator, never arbitrary shell."""
import os, re, subprocess, threading
from datetime import datetime, timezone

SERIAL = 'emulator-5554'
LOCK = threading.Lock()
LAST_INSTALL = None


def adb(*args, stdin=None, timeout=15, select=True):
    cmd=['/opt/preview-adb/adb','-H','android-preview','-P','5037']
    if select: cmd+=['-s',SERIAL]
    result=subprocess.run(cmd+list(args),stdin=stdin if stdin is not None else subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=timeout,text=True,errors='replace')
    if result.returncode: raise RuntimeError(result.stdout.strip()[-500:] or 'ADB failed')
    return result.stdout.strip()


def require_device():
    lines=adb('devices',select=False).splitlines()
    devices=[l.split()[:2] for l in lines[1:] if len(l.split())>=2]
    if devices != [[SERIAL,'device']]: raise RuntimeError('Expected exactly one ready bundled emulator')
    if adb('shell','getprop','sys.boot_completed') != '1': raise RuntimeError('Android not ready')


def status():
    if not LOCK.acquire(blocking=False): return {'ready':False,'busy':True,'last_install':LAST_INSTALL}
    try:
        require_device()
        activity=adb('shell','dumpsys','activity','activities')
        match=re.search(r'(?:topResumedActivity|mResumedActivity)[^\n]*?\s([A-Za-z][A-Za-z0-9_.]*)/[A-Za-z0-9_.$]+',activity)
        return {'ready':True,'foreground':match.group(1) if match else None,'last_install':LAST_INSTALL}
    finally: LOCK.release()


def install(file, name):
    global LAST_INSTALL
    if not LOCK.acquire(blocking=False): raise RuntimeError('Another device action is running')
    try:
        require_device(); size=os.fstat(file.fileno()).st_size
        if not 0<size<=1024**3: raise ValueError('Invalid APK size')
        output=adb('shell','-T','pm','install','-r','-S',str(size),stdin=file,timeout=300)
        if output.strip()!='Success': raise RuntimeError(output[-500:] or 'Installation failed')
        LAST_INSTALL={'name':name,'at':datetime.now(timezone.utc).isoformat()}
        return {'message':'APK installed','last_install':LAST_INSTALL}
    finally: LOCK.release()

