# sshd_guard.ps1 - runs ON the target Windows host (v0.2).
# Assertion-style self-heal for the OpenSSH server: it checks the END STATE
# (service running + start type Automatic + port 22 actually listening on the
# overlay address) and repairs what it finds. Covers both observed failure
# shapes: service stopped / wrong start type after reboot, and service running
# but bound before the overlay address existed (boot race).
# Idempotent; append-only log. Register with install_guard_task.bat.
$ErrorActionPreference = 'SilentlyContinue'
$OverlayIP = 'YOUR_TARGET_OVERLAY_IP'
$LogDir = 'D:\ops\logs'
if (-not (Test-Path $LogDir)) { New-Item -ItemType Directory -Path $LogDir -Force | Out-Null }
$log = Join-Path $LogDir 'sshd_guard.log'
function Log($msg) {
    Add-Content -Path $log -Value "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $msg" -Encoding UTF8
}

$svc = Get-Service sshd
if (-not $svc) { Log 'GUARD sshd service NOT FOUND'; exit 1 }

$acted = $false
if ($svc.StartType -ne 'Automatic') {
    Set-Service sshd -StartupType Automatic
    Log "GUARD fixed StartType $($svc.StartType) -> Automatic"
    $acted = $true
}
$svc = Get-Service sshd
if ($svc.Status -ne 'Running') {
    Start-Service sshd
    Log 'GUARD started sshd (was not running)'
    $acted = $true
    Start-Sleep -Seconds 3
}

function Test-Listen {
    [bool](Get-NetTCPConnection -LocalPort 22 -State Listen -ErrorAction SilentlyContinue |
        Where-Object { $_.LocalAddress -eq $OverlayIP -or $_.LocalAddress -eq '0.0.0.0' -or $_.LocalAddress -eq '::' })
}

if (-not (Test-Listen)) {
    # Possible bind race: wait for the overlay address to exist, then restart.
    $ipReady = $false
    for ($i = 0; $i -lt 6; $i++) {
        if (Get-NetIPAddress -IPAddress $OverlayIP -ErrorAction SilentlyContinue) { $ipReady = $true; break }
        Start-Sleep -Seconds 10
    }
    if ($ipReady) {
        Restart-Service sshd -Force
        Log 'GUARD restarted sshd (was running but not listening; overlay IP present)'
    } else {
        Log 'GUARD WARN sshd not listening and overlay IP absent after 60s'
    }
    $acted = $true
    Start-Sleep -Seconds 3
}

$svc = Get-Service sshd
Log "CHECK sshd=$($svc.Status) start=$($svc.StartType) listen22=$(Test-Listen) acted=$acted"
