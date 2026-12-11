# syntax=docker/dockerfile:1
# Digest exported from the working Android 14 installation.
FROM budtmo/docker-android:emulator_14.0@sha256:777bdf6b514d9fc143bc21d8c53f87de8418d93d8c89178c8d936460a43d636a
USER 0:0
RUN apt-get update && apt-get install -y --no-install-recommends x11-xserver-utils \
    && rm -rf /var/lib/apt/lists/*
COPY docker/ /opt/android-preview/
RUN chmod 755 /opt/android-preview/entrypoint.sh /opt/android-preview/launcher.py /opt/android-preview/healthcheck.py \
    && command -v setpriv && command -v Xvfb && command -v x11vnc \
    && command -v openbox \
    && test -x /opt/noVNC/utils/novnc_proxy \
    && test -x /opt/android/emulator/emulator \
    && test -x /opt/android/platform-tools/adb \
    && test -d /opt/android/system-images/android-34/google_apis/x86_64 \
    && printf '\n/* Android Preview background override */\nhtml, body, #noVNC_container, #noVNC_screen { background: #252525 !important; }\n' >> /opt/noVNC/app/styles/base.css
ENV ANDROID_HOME=/opt/android ANDROID_SDK_ROOT=/opt/android \
    ANDROID_USER_HOME=/data/home/.android ANDROID_AVD_HOME=/data/avd \
    DISPLAY=:0 HOME=/data/home \
    PREVIEW_WIDTH=1600 PREVIEW_HEIGHT=1060 \
    EMULATOR_MEMORY=4096 EMULATOR_CORES=4 EMULATOR_DATA_PARTITION=4096m \
    EMULATOR_DEVICE=pixel_6
WORKDIR /data
EXPOSE 6080 5037
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=20s --timeout=12s --start-period=180s --retries=3 CMD ["/usr/bin/python3", "/opt/android-preview/healthcheck.py"]
ENTRYPOINT ["/opt/android-preview/entrypoint.sh"]
CMD []
