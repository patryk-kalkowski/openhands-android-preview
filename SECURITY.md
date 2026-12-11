# Security model

This is a single-user development tool, not a multi-tenant service or public Android hosting platform.

- noVNC and ADB allow device control without an independent login. Bind them to loopback or a restricted private interface; restrict access at the network layer. All containers on the preview network must be trusted.
- Build Tools requires a separate random token by default. It mounts project artifacts and monitor records read-only. A valid token can read artifacts/logs and, when enabled, install APKs. Logs can themselves contain secrets. No Docker socket or arbitrary shell API is exposed. CORS is not an authentication mechanism.
- HTTP traffic (including the token) is not encrypted. For remote use, use an encrypted trusted tunnel or HTTPS proxy; protect both preview and Build Tools. Never publish the ports on the internet.
- Optional unauthenticated mode disables device operations but makes artifacts/logs readable to anyone with network access. Do not enable it outside a trusted restricted network.
- The installer needs Docker access. Before changing the selected agent's Compose configuration or monitor, `start_android_preview_only.sh` prints the plan and asks for confirmation with Yes as the default: pressing Enter approves (unattended use still requires `--accept-agent-changes`). Refusal leaves OpenHands unchanged; the emulator can still run standalone. Approved changes may recreate the agent and interrupt active tasks. Treat the host and development workspace as trusted, keep tasks idle and maintain backups. Directly invoking `build-tools/install.sh` explicitly requests the bridge and app-source installation; it does not edit the agent's Compose configuration.
- The pinned upstream Android image and locally installed OS packages are external dependencies. Image vulnerability scanning, runtime isolation review and license review of the exact image remain the operator's responsibility. The Snap override relaxes two container options for compatibility; it does not disable host AppArmor.

If you find a vulnerability, contact the repository maintainer privately (for example via GitHub private vulnerability reporting if enabled). Do not include tokens, project contents, logs with credentials, or internal infrastructure details in public issues.
