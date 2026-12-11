# Android Live Preview for OpenHands

## Build Android apps with an AI agent. See them run inside OpenHands.

**An interactive Android emulator, live device preview and build dashboard — together in your development workspace.**

Android Live Preview connects AI-assisted development with a running Android device. Follow the agent's work, inspect build results, install the generated APK and interact with the app directly in OpenHands Agent Canvas.

The device screen sits alongside build status, elapsed time, downloadable artifacts and logs. You can move from a code change to a running application, check its appearance and behavior, and give the agent concrete feedback for the next iteration.

**Write code → Build → Install → Test → Iterate.**

## Why this project exists

An agent can generate Android code and run build commands, but terminal output alone does not show whether an app looks or behaves as intended. Checking the result usually means switching to a separate emulator and manually finding the latest APK.

This project connects that feedback loop: build the app, inspect the recorded operation, install its APK and interact with Android directly from Canvas.

## Features

- **Interactive Android preview** — an Android 14 emulator embedded in Canvas through noVNC, with mouse interaction.
- **Agent access through ADB** — OpenHands can install applications, launch activities and inspect the device using Android platform-tools.
- **Build monitoring** — record command status, elapsed time and logs, with project detection for Flutter, native Android, React Native, Expo and other supported layouts.
- **Artifact downloads** — find and download APK/AAB files and build logs; install a selected APK through the authenticated Build Tools panel.

## Screenshots

Android home screen with the build dashboard and device status panel.

![Android home screen with the build dashboard and device status panel.](screenshots/Zrzut%20ekranu%202026-12-10%20141441.png)

A Flutter app running inside OpenHands, alongside build results and APK controls.

![A Flutter app running inside OpenHands, alongside build results and APK controls.](screenshots/Zrzut%20ekranu%202026-12-10%20141503.png)


## Requirements

| Requirement | Details |
| --- | --- |
| CPU | x86-64 with hardware virtualization enabled; ARM is not supported |
| Virtualization | Working KVM in the Linux environment running Docker |
| Docker | Compose 2.36+ and support for volume subpath mounts |
| Resources | At least 8 GiB available RAM and approximately 20 GiB free disk space |
| Windows | Docker Desktop with WSL2, Linux containers and working nested virtualization |
| App development | The appropriate SDK inside the development container for your framework |


## Quick start

Clone or extract the repository and open a terminal in its root directory. These commands create a **separate OpenHands installation** with its own data volumes.

### Linux

Check Docker and KVM, then start the stack:

```bash
docker info
ls -l /dev/kvm
bash start_android_preview_and_openhands.sh
```

If `/dev/kvm` is missing, load the module for your CPU:

```bash
sudo modprobe kvm_intel   # Intel; use kvm_amd for AMD
```

The device group needs read/write access, normally mode `0660`. If necessary, run `sudo chmod g+rw /dev/kvm` and configure persistent KVM permissions through your distribution's udev rules.

### Windows

Start Docker Desktop with the WSL2 backend and Linux containers. In PowerShell, run:

```powershell
powershell -ExecutionPolicy Bypass -File .\start_android_preview_and_openhands.ps1 -EnableKvm
```

`-EnableKvm` loads the CPU-specific KVM module in the running Docker Desktop WSL environment and grants the device group access. The script checks that KVM can actually create a virtual machine before starting the stack. It does not restart Docker or WSL.

For later starts, when KVM is already available:

```powershell
powershell -ExecutionPolicy Bypass -File .\start_android_preview_and_openhands.ps1
```

To check the environment without starting or updating services:

```powershell
powershell -ExecutionPolicy Bypass -File .\start_android_preview_and_openhands.ps1 -CheckOnly
```

KVM setup may need repeating after a reboot. Support depends on the CPU, nested virtualization and the WSL kernel; Docker Desktop alone is not sufficient. The Windows preview was tested on an Intel host.

### Add the app to Canvas

After startup, follow the numbered instructions printed by the launcher next to the Build Tools token. They include the actual published URLs, app source path and settings to enter, including custom ports from your configuration. The `start_android_preview_and_openhands` scripts create a separate OpenHands instance; use its printed URL rather than a browser tab for an older installation. The default is [OpenHands Canvas](http://127.0.0.1:8000/canvas/).

1. Go to **Customize → Apps → Add app**.
2. Enter this backend-local **App source**:

   ```text
   /home/openhands/.openhands/local-apps/android-live-preview
   ```

3. Install and enable **Android Live Preview**, then accept **Enable trusted app**.
4. Open **Android Preview** from the sidebar.
5. In preview settings, use the printed **noVNC URL** (default `http://127.0.0.1:6080/`). In **Build Tools → Configure**, enter the printed **Build Tools URL** (default `http://127.0.0.1:6081/`) and the token from the same installation, then click **Connect**.

Retrieve the local-stack token again with:

```text
docker compose -f compose.local.yaml exec -T build-tools cat /run/tokens/build-tools-token
```

This token is generated locally and stored in a dedicated volume. It is separate from OpenHands and LLM-provider credentials; keep it out of public issues and screenshots.

### Recommended OpenHands settings

These settings help the agent use tools and inspect application screenshots. They are **not required to display or interact with Android Preview**.

| Setting | Recommended value | Purpose |
| --- | --- | --- |
| Native Tool Calling | **Enabled** | Use direct tool calls with a compatible model, such as terminal commands or configured MCP tools. |
| Disable Vision | **False** | Allow the agent to analyze screenshots when the selected model and integration support image input. |


## Example workflow

1. Open a workspace under `/projects/PROJECT_NAME` in OpenHands.
2. Ask the agent to create or update an Android application using the project's installed SDK.
3. Run the build through the monitor, inside the development container:

   ```bash
   android-preview-build -- ./gradlew assembleDebug
   ```

4. Inspect the build status, duration and logs in **Build Tools**.
5. Select the APK and click **Install APK on emulator**.
6. Launch the app through Android or agent ADB commands and inspect its behavior in the live preview.

The local stack provides the explicit monitor command. Commands that bypass it can still produce discoverable artifacts, but will not have recorded duration or logs. AABs can be downloaded but cannot be installed directly.

## Use an existing OpenHands installation

On **Linux**, start your OpenHands Compose backend and run:

```bash
bash start_android_preview_only.sh
```

This installer additionally requires host Python 3.10+ and Bash. The backend needs ADB and persistent mounts at `/projects` and `$HOME/.openhands`; custom locations can be supplied through `PROJECTS_PATH` and `OH_DATA`.

The script discovers backends, lets you select one when necessary and shows required changes before asking:

```text
Apply these changes to OpenHands? [Y/n]:
```

Enter approves; refusal keeps the emulator available standalone and skips backend changes. Connecting the agent can recreate its container, so keep active tasks idle. The installer preserves the original gateway and Compose environment-file options, backs up modified configuration files and attempts rollback if recreation fails. This rollback does not cover monitor contents or Build Tools replacement.

## Configuration and lifecycle

Default addresses for the local stack:

| Service | Address |
| --- | --- |
| OpenHands | http://localhost:8000/canvas/ |
| Android preview | http://localhost:6080/vnc.html |
| Build Tools | http://localhost:6081/ |
| Host ADB server | `tcp:127.0.0.1:5038` |

To use different ports, create `.env` before starting:

```dotenv
CANVAS_PORT=18095
PREVIEW_PORT=16080
TOOLS_PORT=16081
ADB_PORT=15038
```

The local stack uses `compose.local.yaml` and the project name `android-preview-local`. Keep the same checkout, project name and volumes for later runs. When running multiple installations, use separate checkouts, distinct ports and distinct `PREVIEW_NETWORK` values.

```text
# Status and emulator logs
docker compose -f compose.local.yaml ps
docker compose -f compose.local.yaml logs --tail=80 android-preview

# Restart or stop; retain data volumes
docker compose -f compose.local.yaml restart
docker compose -f compose.local.yaml down
```

`down -v` deletes volumes and their data. To update source, rerun the appropriate `start_android_preview_and_openhands` script with agent tasks idle, then select **Update** for the app in Canvas. After changing ports, also edit previously saved preview and Build Tools URLs.

For the existing-backend installer, retain its original `.env`, overrides and Compose project name; use `bash start_android_preview_only.sh --keep-preview` for an upgrade that preserves the emulator. Its custom `TOOLS_PORT`, `TOOLS_BIND` and `CANVAS_ORIGINS` settings are exported environment variables. Do not mix the lifecycle commands for the two installation paths.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Missing `/dev/kvm` or failed VM creation | Firmware virtualization, KVM modules and nested virtualization; on Windows retry `-EnableKvm` after a restart |
| Emulator cannot access KVM | The device group must have read/write permissions |
| Port already in use | Set unused ports in `.env` before starting |
| Preview works but Build Tools does not | Check its URL, token and exact Canvas origin; the service root is not a standalone dashboard |
| Project or build missing from the dashboard | Use `/projects/PROJECT_NAME` and prefix build commands with `android-preview-build --` |
| HTTPS Canvas blocks the preview | Use HTTPS proxies for both noVNC/WebSocket and Build Tools, with exact HTTPS origins; the bundled local stack is HTTP |

Verify the device connection in the local stack:

```text
docker compose -f compose.local.yaml exec openhands adb devices
docker compose -f compose.local.yaml exec openhands adb shell getprop sys.boot_completed
```

Expect `emulator-5554 device` and boot value `1`. The full local stack has not been validated with Snap Docker; the emulator-only configuration provides `compose.snap.yaml` for that environment.

## Testing

```bash
# Unit tests, syntax, manifests and Compose configuration
bash scripts/validate.sh

# Emulator boot, two restarts and persistent-data checks on Linux/KVM
bash scripts/smoke-test.sh
```

## Security and licensing

This is a local development tool for a trusted user. The local stack publishes ports only on loopback. Build Tools uses token authentication and read-only mounts; noVNC and ADB have no independent login. Keep them off public networks. See [Security](SECURITY.md) for the full model.

The project's own code is covered by the [MIT license](LICENSE). Android SDK components, OpenHands, Docker Android and other dependencies retain their own licenses. Review [Third-party notices](THIRD_PARTY_NOTICES.md) before distributing derived container images.

Independent project; not affiliated with OpenHands or Google.
