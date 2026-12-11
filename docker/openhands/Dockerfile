FROM ghcr.io/openhands/agent-canvas@sha256:e1867ef627d57a54c109d2b24d50578aea06c1c0f32c70672b8d1d4081e19943
USER root
RUN apt-get update && apt-get install -y --no-install-recommends adb \
    && rm -rf /var/lib/apt/lists/*
COPY app/ /opt/android-preview/app/
COPY build-tools/monitor /opt/android-preview/bin/android-preview-build
COPY docker/openhands/start.sh /opt/android-preview/start.sh
RUN chmod 755 /opt/android-preview/start.sh /opt/android-preview/bin/android-preview-build
ENV PATH=/opt/android-preview/bin:${PATH} \
    PREVIEW_PROJECTS_DIR=/projects \
    PREVIEW_MONITOR_DIR=/home/openhands/.openhands/build-monitor
USER openhands
ENTRYPOINT ["tini", "--", "/opt/android-preview/start.sh"]
