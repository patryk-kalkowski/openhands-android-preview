#!/usr/bin/env python3
"""Small foreground supervisor; does not execute Docker Android's destructive startup."""
import fcntl
import os
import re
import shutil
import signal
import socket
import subprocess as sp
import sys
import time
from pathlib import Path

SDK = Path('/opt/android')
ADB = str(SDK / 'platform-tools/adb')
EMU = str(SDK / 'emulator/emulator')
AVD_HOME = Path(os.environ['ANDROID_AVD_HOME'])
NAME = 'AndroidPreview'
SERIAL = 'emulator-5554'
PACKAGE = 'system-images;android-34;google_apis;x86_64'
children = {}
stopping = False


def log(message):
    print('[android-preview]', message, flush=True)


def integer_env(name, minimum, maximum):
    value = int(os.environ[name])
    if not minimum <= value <= maximum:
        raise ValueError(f'{name} must be in {minimum}..{maximum}')
    return str(value)


def start(name, args):
    log('Starting ' + name)
    proc = sp.Popen(args, start_new_session=True)
    children[name] = proc
    return proc


def check_children():
    for name, child in children.items():
        if child.poll() is not None:
            raise RuntimeError(f'{name} exited with code {child.returncode}')


def wait_for(test, seconds, description):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline and not stopping:
        check_children()
        if test():
            return
        time.sleep(0.5)
    raise RuntimeError('Timed out waiting for ' + description)


def listen(port):
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=1):
            return True
    except OSError:
        return False


def x_display_ready():
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(1)
            conn.connect('/tmp/.X11-unix/X0')
            return True
    except OSError:
        return False


def call_ok(args):
    try:
        return sp.run(args, stdout=sp.DEVNULL, stderr=sp.DEVNULL, timeout=3).returncode == 0
    except sp.TimeoutExpired:
        return False


def cleanup_avd_locks(avd):
    # The volume flock is held for the lifetime of the emulator; a second
    # instance cannot touch its locks. Also refuse cleanup if a local QEMU
    # process exists. Only known stale lock names are touched, never disk images.
    assert_no_local_emulator()
    for name in ('multiinstance.lock', 'hardware-qemu.ini.lock'):
        p = avd / name
        if p.is_symlink() or p.is_file():
            p.unlink()
            log('Removed stale ' + name)
        elif p.is_dir():
            # QEMU can represent locks as directories with PID markers.
            # This is our private AVD, protected by the volume flock above.
            shutil.rmtree(p)
            log('Removed stale ' + name)


def assert_no_local_emulator():
    for proc in Path('/proc').glob('[0-9]*/comm'):
        try:
            name = proc.read_text().strip().lower()
        except OSError:
            continue
        if name.startswith(('qemu-system', 'emulator')):
            raise RuntimeError('An emulator process is already active')


def ensure_avd():
    avd = AVD_HOME / (NAME + '.avd')
    ini = AVD_HOME / (NAME + '.ini')
    config = avd / 'config.ini'
    if config.is_file() and ini.is_file():
        log('Using persistent AVD')
    elif avd.exists() or ini.exists():
        raise RuntimeError('Incomplete persistent AVD; refusing to overwrite it.')
    else:
        candidates = sorted(SDK.glob('cmdline-tools/*/bin/avdmanager'))
        manager = shutil.which('avdmanager') or (str(candidates[-1]) if candidates else None)
        if not manager:
            raise RuntimeError('avdmanager not found in base image')
        device = os.environ.get('EMULATOR_DEVICE', 'pixel_6')
        log('Creating Android 14 AVD: ' + device)
        # Never pass --force or wipe data. The image contains the system image.
        sp.run([manager, 'create', 'avd', '-n', NAME, '-k', PACKAGE, '-d', device, '-p', str(avd)],
               input='no\n', text=True, check=True, timeout=120)
        if not config.is_file() or not ini.is_file():
            raise RuntimeError('AVD creation did not produce expected files')
    cleanup_avd_locks(avd)


def on_signal(*_):
    global stopping
    stopping = True


def shutdown():
    log('Stopping child processes')
    # Graceful emulator shutdown first, then terminate the supervised groups.
    if 'emulator' in children and children['emulator'].poll() is None:
        try:
            sp.run([ADB, '-H', '127.0.0.1', '-P', '5037', '-s', SERIAL, 'emu', 'kill'], timeout=5, check=False,
                   stdout=sp.DEVNULL, stderr=sp.DEVNULL)
            children['emulator'].wait(timeout=12)
        except (OSError, sp.TimeoutExpired):
            pass
    for p in reversed(list(children.values())):
        try:
            os.killpg(p.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    deadline = time.monotonic() + 8
    for p in children.values():
        try:
            p.wait(timeout=max(0.1, deadline-time.monotonic()))
        except sp.TimeoutExpired:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.wait()


def main():
    if not os.access('/dev/kvm', os.R_OK | os.W_OK):
        raise RuntimeError('KVM is not accessible to the emulator user; check host KVM group permissions')
    width = integer_env('PREVIEW_WIDTH', 800, 3840)
    height = integer_env('PREVIEW_HEIGHT', 600, 2160)
    memory = integer_env('EMULATOR_MEMORY', 2048, 16384)
    cores = integer_env('EMULATOR_CORES', 2, 16)
    partition = os.environ['EMULATOR_DATA_PARTITION']
    if not re.fullmatch(r'[1-9][0-9]{2,5}m', partition):
        raise ValueError('EMULATOR_DATA_PARTITION must be a value in MiB, e.g. 4096m')
    # Never allow two launchers to use the same persistent AVD volume.
    with open('/data/.preview.lock', 'a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('Another emulator is using this data volume')
        try:
            ensure_avd()
            start('Xvfb', ['Xvfb', ':0', '-screen', '0', f'{width}x{height}x24', '-nolisten', 'tcp', '-ac'])
            wait_for(x_display_ready, 20, 'X display')
            if shutil.which('xsetroot'):
                call_ok(['xsetroot', '-display', ':0', '-solid', '#252525'])
            start('openbox', ['openbox', '--config-file', '/opt/android-preview/openbox.xml'])
            # Loopback VNC only; browser transport is noVNC. No raw VNC host port.
            start('VNC', ['x11vnc', '-display', ':0', '-localhost', '-rfbport', '5900', '-forever', '-shared', '-nopw'])
            wait_for(lambda: listen(5900), 20, 'VNC')
            start('noVNC', ['/opt/noVNC/utils/novnc_proxy', '--vnc', '127.0.0.1:5900', '--listen', '6080'])
            wait_for(lambda: listen(6080), 20, 'noVNC')
            # A single ADB server; clients use ADB_SERVER_SOCKET=tcp:android-preview:5037.
            start('ADB', [ADB, '-a', '-P', '5037', 'nodaemon', 'server'])
            wait_for(lambda: listen(5037), 20, 'ADB server')
            start('emulator', [EMU, '@'+NAME, '-port', '5554', '-gpu', 'swiftshader', '-accel', 'on',
                  '-memory', memory, '-cores', cores, '-partition-size', partition[:-1],
                  '-no-snapshot', '-no-boot-anim', '-noskin', '-feature', '-Vulkan'])
            log('Emulator starting; healthcheck will report boot readiness')
            while not stopping:
                check_children()
                time.sleep(1)
        finally:
            shutdown()


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    try:
        main()
    except Exception as exc:
        log(str(exc))
        sys.exit(0 if stopping else 1)
