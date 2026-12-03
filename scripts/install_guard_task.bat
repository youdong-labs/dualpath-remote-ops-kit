@echo off
REM Registers the sshd guard on the target host: runs at startup and every
REM 5 minutes as SYSTEM. Run once, elevated. Adjust paths to your layout.
schtasks /create /tn SshdGuard /tr "powershell -ExecutionPolicy Bypass -NoProfile -WindowStyle Hidden -File D:\ops\scripts\sshd_guard.ps1" /sc minute /mo 5 /ru SYSTEM /rl HIGHEST /f
schtasks /create /tn SshdGuard-Boot /tr "powershell -ExecutionPolicy Bypass -NoProfile -WindowStyle Hidden -File D:\ops\scripts\sshd_guard.ps1" /sc onstart /ru SYSTEM /rl HIGHEST /f
schtasks /run /tn SshdGuard
