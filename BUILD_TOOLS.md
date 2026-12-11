# Universal Build Tools (0.4.0-rc.9)

The optional sidebar shows framework, recorded build system, latest operation, elapsed time, timestamps, quality checks, logs and Android artifacts (APK/AAB). Project and artifact detection is independent of build monitoring: finding a file never implies the most recent build succeeded.

## Frameworks and recording

| Project | Detection | Recording |
| --- | --- | --- |
| Flutter | pubspec.yaml | Existing Flutter monitor or `flutter build/analyze/test` PATH shim |
| Android / Kotlin / Java / Jetpack Compose | Gradle project files | `gradle assembleDebug`, `gradle lint`, `gradle test`; explicit prefix for `./gradlew` |
| React Native | package.json dependency | `npm run android`, `npx react-native run-android`, Gradle; JS test/lint commands |
| Expo | package.json dependency | `npx expo run:android`, local EAS commands; remote EAS builds not monitored |
| Ionic / Capacitor | config or dependency | Gradle or explicit monitor prefix |
| .NET / MAUI | csproj marker | `dotnet build/publish/test` or explicit prefix |
| Unity | ProjectSettings marker | explicit monitor prefix for batch build commands |
| Other | recorded operation or supported Android artifacts | explicit monitor prefix |

The universal monitor does not install SDKs, infer arbitrary build commands, edit project source, or intercept absolute executables. After explicit approval, `start_android_preview_only.sh` installs PATH shims for available tools in the selected container's persistent `android-preview/bin` directory. The explicit `android-preview-build` command is installed in that directory alongside the shims; its full path is printed. Current monitor files and configuration are reused without a prompt. Keep an existing Flutter monitor if present. Legacy JSON records are read without migration. Automatic monitor setup currently requires ADB in the development container; install Android platform-tools and rerun the launcher if it is missing.

Examples to run **inside the development container/project**, not on the Docker host:

```bash
# Native Android or React Native/Expo android directory
android-preview-build -- ./gradlew assembleDebug
android-preview-build -- ./gradlew bundleRelease
android-preview-build --operation test -- ./gradlew testDebugUnitTest
# React Native / Expo
npm run android
npx expo run:android
# Any custom build command
android-preview-build --operation build -- your-build-command arg1
```

Gradle Wrapper (`./gradlew`) is a project-local script and cannot be intercepted by PATH. Ask the agent to use the prefix or the printed absolute monitor path. The monitor records the **entire observed command**, including installation, dev server lifetime and any other task the command performs; for compile-only duration use a finite build command like `assembleDebug`. Commands that bypass the wrapper still yield artifact discovery but no duration/status/log record. Hard-killed processes can leave a stale recorded `running` status. Nested builds through the new shims suppress duplicate records; explicitly wrapping an older independent Flutter monitor can produce duplicate records, so use that existing monitor directly.

## Log limits and retention

The monitor saves at most **10 MiB per log**, including a truncation notice when the limit is exceeded. It continues forwarding the full command output to the terminal and preserves the command's exit code. This limit applies to the monitor's own files; terminal or container logging needs its own retention settings.

At the start and end of each monitored command, cleanup retains up to **100 inactive runs across all projects** and removes inactive history older than **7 days**. Records and their logs are removed together; abandoned temporary files and orphan logs are also eligible. Active runs are protected by operating-system locks, released automatically if the monitor exits or crashes. Each active run can additionally use up to 10 MiB. Oversized logs from older monitor versions are capped during cleanup. Cleanup runs when the monitor is used, not as a background service, and does not delete APKs, AABs or project files.

## Artifact discovery

The API searches direct child projects of the configured workspace. Common Flutter/Gradle outputs, APK/AAB files in `build/outputs`, `bin`, root and explicit `artifacts`, `output`, `outputs`, `dist`, `builds` directories are recognized. The scan is bounded (depth 12, 12,000 directories and 250 artifacts per project); caches, dependencies, hidden directories and symlink directories are excluded. Export unusual output layouts to `artifacts/`. Files use distinct IDs based on relative path, so same-name APKs from different modules can be downloaded independently. Artifacts over 1 GiB and symlink/non-regular files are not served. APK/AAB filenames use safe ASCII names. AABs can be downloaded, not directly installed; convert them to APKs via appropriate Android tooling. Existing `/api/apk` and `/api/log` clients remain compatible.

## Device controls (optional, authenticated)

Integrated `start_android_preview_only.sh` enables fixed ADB actions on the bundled emulator by default. `PREVIEW_DEVICE_CONTROLS=0 bash start_android_preview_only.sh` disables them. The Build Tools container joins the existing preview network, uses the adb executable copied from the same pinned upstream emulator image, and refuses actions unless exactly `emulator-5554` is connected and booted. The panel installs the selected APK (`pm install -r`, streamed from the validated file descriptor), reports foreground package when Android exposes it, and shows the last successful install initiated **through this panel** since the bridge started. It does not record installations performed directly by the agent. Launch applications using the Android UI or agent ADB; there is no panel launch action or launch API. Split APK installation is not supported. The ADB integration is experimental until tested on a real emulator. No automatic APK installation; actions require a user click. Token-free mode disables device operations entirely. No arbitrary shell endpoint, no Docker socket, and no writable project/monitor mounts.

## Installation and authentication

For a new installation on Linux or Windows, use the `start_android_preview_and_openhands` scripts described in [README](README.md). That stack includes ADB and the explicit `android-preview-build` command, and prepares the Canvas app source automatically. It does not install automatic PATH shims for individual SDK commands. Its token lives in a dedicated Docker volume; read it with `docker compose -f compose.local.yaml exec -T build-tools cat /run/tokens/build-tools-token`. The `.build-tools/token` path and installer behavior below apply to the existing-backend installation instead.

Prefer `bash start_android_preview_only.sh`; for upgrades use `bash start_android_preview_only.sh --keep-preview` with agent tasks idle. The launcher shows required configuration and monitor changes and asks for approval before applying them. Refusal leaves OpenHands unchanged and skips the bridge/app update. Unattended changes require the explicit `--accept-agent-changes` flag; `--keep-agent` instead retains the existing configuration and monitor. The emulator and its persistent AVD are retained. The installer prints the addresses, token and Canvas source path. It verifies the local Canvas HTML endpoint to distinguish the frontend from the agent API, or accepts an explicit CANVAS_ORIGINS override. Update the app under Customize > Apps; paste the token into Build Tools > Configure. The default 5-second poll reports only observed records. Existing token-free installations can opt in again with `BUILD_TOOLS_ALLOW_UNAUTHENTICATED=1` on an explicit private bind; that mode is read-only. The token remains stable in `.build-tools/token`; do not share it. The UI stores the token in session storage, never in URLs. Use HTTPS or a trusted restricted private network. CORS is not authentication.

For a bridge-only install (without modifying agent PATH), explicitly set `OH_CONTAINER`, `CANVAS_ORIGINS`, and optionally `PROJECTS_PATH`, `OH_DATA`, `APP_PATH`, `TOOLS_BIND`, `TOOLS_PORT`, `PREVIEW_PORT`, then run `bash build-tools/install.sh`. The two required persistent mounts default to `/projects` and `$HOME/.openhands`; only projects and `build-monitor` subdirectory are mounted read-only. Named-volume subpaths require a recent Docker Engine. Device actions are off for this manual install unless you explicitly provide `PREVIEW_DEVICE_CONTROLS=1` and `DEVICE_NETWORK` of the bundled emulator. Do not expose noVNC, ADB or Build Tools publicly. HTTPS Canvas requires HTTPS bridge and preview URLs.

## Verification

`bash scripts/validate.sh` exercises local HTTP downloads, metadata, framework identification, explicit and PATH-shim build subprocesses, authentication, fixed device routes using mocked ADB, path restrictions and existing startup helpers. Real SDK builds, Docker and actual Canvas/ADB device integration require target-host testing.
