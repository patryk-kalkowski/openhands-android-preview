FROM budtmo/docker-android:emulator_14.0@sha256:777bdf6b514d9fc143bc21d8c53f87de8418d93d8c89178c8d936460a43d636a AS adb_source
FROM python:3.12-slim
WORKDIR /app
COPY server.py project_info.py device.py /app/
COPY --from=adb_source /opt/android/platform-tools/adb /opt/preview-adb/adb
ENV HOME=/tmp
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
EXPOSE 8080
ENTRYPOINT ["python3", "/app/server.py"]
