[CmdletBinding()]
param([switch]$EnableKvm, [switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

function Invoke-Docker {
    & docker @args
    if ($LASTEXITCODE -ne 0) { throw "Docker command failed (exit $LASTEXITCODE)." }
}

$osType = & docker info --format '{{.OSType}}'
if ($LASTEXITCODE -ne 0 -or $osType -ne 'linux') {
    throw 'Start Docker Desktop with the WSL2 backend and Linux containers first.'
}
if ($EnableKvm) {
    # Explicit opt-in; affects this running WSL kernel only. Never restarts WSL.
    $kvmSetup = 'set -eu; if grep -q GenuineIntel /proc/cpuinfo; then modprobe kvm_intel; elif grep -q AuthenticAMD /proc/cpuinfo; then modprobe kvm_amd; else echo Unsupported CPU >&2; exit 1; fi; test -c /dev/kvm; chmod g+rw /dev/kvm; ls -l /dev/kvm'
    & wsl --distribution docker-desktop --user root --exec sh -c $kvmSetup
    if ($LASTEXITCODE -ne 0) { throw 'WSL KVM setup failed. See the Windows troubleshooting section in README.' }
}
# Probe real nested virtualization, not merely the existence of a device node.
$probe = 'import os,fcntl; f=os.open(''/dev/kvm'',os.O_RDWR); assert os.fstat(f).st_mode & 0o060 == 0o060, ''KVM group needs read/write access''; assert fcntl.ioctl(f,0xAE00,0)==12; v=fcntl.ioctl(f,0xAE01,0); os.close(v); os.close(f); print(''KVM available'')'
Invoke-Docker run --rm --network none --read-only --cap-drop ALL --device /dev/kvm python:3.12-slim python3 -c $probe
Invoke-Docker compose -f compose.local.yaml config --quiet
if ($CheckOnly) {
    Write-Host 'KVM and Compose checks passed; no services started or updated.'
    return
}
Invoke-Docker compose -f compose.local.yaml up -d --build --wait --wait-timeout 600
function Get-ServicePort($service, $containerPort) {
    $binding = Invoke-Docker compose -f compose.local.yaml port $service $containerPort
    if ($binding -notmatch ':(\d+)\s*$') { throw "Cannot determine published port for $service." }
    return $Matches[1]
}
$canvasPort = Get-ServicePort 'openhands' 8000
$previewPort = Get-ServicePort 'android-preview' 6080
$toolsPort = Get-ServicePort 'build-tools' 8080
Write-Host ''
Write-Host 'Ready: separate local OpenHands + Android Preview installation.'
Write-Host "1. Open OpenHands: http://127.0.0.1:$canvasPort/canvas/"
Write-Host '   Use this address, even if another OpenHands instance is already open.'
Write-Host '2. Go to Customize > Apps > Add app. Enter App source:'
Write-Host '   /home/openhands/.openhands/local-apps/android-live-preview'
Write-Host '   This is a path inside the OpenHands container, not a Windows folder.'
Write-Host '3. Install and enable Android Live Preview; accept Enable trusted app.'
Write-Host '4. Open Android Preview in the sidebar. In preview settings enter:'
Write-Host "   noVNC URL: http://127.0.0.1:$previewPort/"
Write-Host '5. In Build Tools > Configure enter:'
Write-Host "   Build Tools URL: http://127.0.0.1:$toolsPort/"
Write-Host '   Access token: paste the token below, then click Connect.'
Write-Host '6. Create/open your Android project under /projects/PROJECT_NAME in OpenHands.'
Write-Host 'To read the token again: docker compose -f compose.local.yaml exec -T build-tools cat /run/tokens/build-tools-token'
Write-Host 'Build Tools token (private):'
Invoke-Docker compose -f compose.local.yaml exec -T build-tools cat /run/tokens/build-tools-token
Write-Host 'Recommended OpenHands settings (not required for the live preview itself):'
Write-Host '  Native Tool Calling: Enabled - use direct tool calls with a compatible model, e.g. terminal or configured MCP tools.'
Write-Host '  Disable Vision: False - allow screenshot analysis when the model and integration support image input.'
Write-Host 'These settings do not automatically send the live preview to the agent.'
