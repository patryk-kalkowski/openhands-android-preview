#!/bin/sh
# Only the bootstrap needs UID 0. It never changes ownership of /dev/kvm
# and never edits /etc/passwd. The long-lived launcher runs unprivileged.
set -eu
[ "$(id -u)" = 0 ] || { echo 'Start with the image default user (UID 0).'; exit 1; }
[ -c /dev/kvm ] || { echo 'Missing /dev/kvm: enable virtualization and pass --device /dev/kvm.' >&2; exit 1; }
getent passwd 1300 >/dev/null || { echo 'Base image user 1300 not found.' >&2; exit 1; }
kvm_gid=$(stat -c '%g' /dev/kvm)
# A dedicated, named Docker volume is required. Do not mount arbitrary host paths.
for dir in /data /data/home /data/home/.android /data/avd; do
    mkdir -p "$dir"
    chown 1300:1301 "$dir"
    chmod 0700 "$dir"
done
mkdir -p /tmp/.X11-unix
chmod 1777 /tmp/.X11-unix
# Remove X11 locks only after checking no live display process exists.
# /tmp is private to this container; host X11 sockets must never be mounted.
if [ -e /tmp/.X0-lock ] || [ -S /tmp/.X11-unix/X0 ]; then
    if ps -eo comm= | grep -Eq '^(Xvfb|Xorg|Xwayland|X)$'; then
        echo 'A display server is already active. Refusing cleanup.' >&2; exit 1
    fi
    rm -f /tmp/.X0-lock /tmp/.X11-unix/X0
fi
export HOME=/data/home USER=androidusr LOGNAME=androidusr
export XDG_RUNTIME_DIR=/data/home/runtime
mkdir -p "$XDG_RUNTIME_DIR"
chown 1300:1301 "$XDG_RUNTIME_DIR"
chmod 0700 "$XDG_RUNTIME_DIR"
exec setpriv --reuid=1300 --regid=1301 --groups="$kvm_gid" --no-new-privs \
    /usr/bin/python3 /opt/android-preview/launcher.py
