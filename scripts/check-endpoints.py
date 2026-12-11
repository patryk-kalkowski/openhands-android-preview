#!/usr/bin/env python3
"""Check the host-published ADB protocol and noVNC WebSocket upgrade."""
import base64
import hashlib
import os
import socket
import sys


def adb_check(port):
    with socket.create_connection(('127.0.0.1', port), timeout=5) as conn:
        conn.settimeout(5)
        command = b'host:devices-l'
        conn.sendall(f'{len(command):04x}'.encode() + command)
        stream = conn.makefile('rb')
        if stream.read(4) != b'OKAY':
            raise RuntimeError('Published ADB server rejected host:devices-l')
        length = int(stream.read(4), 16)
        devices = stream.read(length).decode()
        if not any(line.split()[:2] == ['emulator-5554', 'device'] for line in devices.splitlines()):
            raise RuntimeError('Published ADB endpoint does not list a ready emulator: ' + devices)
        print('Published ADB endpoint OK')


def ws_check(port):
    key = base64.b64encode(os.urandom(16)).decode()
    request = (f'GET /websockify HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n'
               f'Origin: http://127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
               f'Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n'
               'Sec-WebSocket-Protocol: binary\r\n\r\n')
    with socket.create_connection(('127.0.0.1', port), timeout=5) as conn:
        conn.settimeout(5)
        conn.sendall(request.encode())
        stream = conn.makefile('rb')
        status = stream.readline(4096)
        if b' 101 ' not in status:
            raise RuntimeError('noVNC WebSocket upgrade failed: ' + repr(status))
        headers = {}
        for _ in range(50):
            line = stream.readline(4096)
            if line in (b'\r\n', b''): break
            k, _, v = line.partition(b':')
            headers[k.lower()] = v.strip()
        accept = base64.b64encode(hashlib.sha1((key+'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').encode()).digest())
        if headers.get(b'sec-websocket-accept') != accept:
            raise RuntimeError('Invalid WebSocket handshake')
        print('Published noVNC WebSocket endpoint OK')


if __name__ == '__main__':
    adb_check(int(sys.argv[1]))
    ws_check(int(sys.argv[2]))
