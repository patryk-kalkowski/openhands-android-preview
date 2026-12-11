#!/usr/bin/env python3
"""Verify Android boot, VNC handshake and actual browser HTTP endpoint."""
import socket
import subprocess
import sys
import urllib.request


def check():
    boot = subprocess.check_output(['/opt/android/platform-tools/adb', '-H', '127.0.0.1', '-P', '5037', '-s', 'emulator-5554', 'shell', 'getprop', 'sys.boot_completed'], timeout=4, text=True).strip()
    if boot != '1':
        raise RuntimeError('Android not booted')
    with socket.create_connection(('127.0.0.1', 5900), timeout=2) as s:
        s.settimeout(2)
        if not s.makefile('rb').read(12).startswith(b'RFB '):
            raise RuntimeError('VNC handshake failed')
    with urllib.request.urlopen('http://127.0.0.1:6080/vnc.html', timeout=2) as r:
        if r.status != 200 or b'noVNC' not in r.read(65536):
            raise RuntimeError('noVNC page unavailable')
    print('Android booted; ADB, VNC and noVNC available')


if __name__ == '__main__':
    try:
        check()
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
