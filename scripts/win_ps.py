#!/usr/bin/env python3
"""Run an arbitrary PowerShell command on a Windows host over SSH (main path).

Route: this machine --(HTTP CONNECT proxy)--> overlay-network address of the
target --> target's OpenSSH server (key-only, admin account).

The target's sshd listens ONLY on its overlay-network address, so the port is
invisible from LAN/WAN. Commands are sent as powershell -EncodedCommand
(UTF-16LE base64), which sidesteps every shell-quoting problem.

Usage: win_ps.py '<powershell command>'
Output is decoded with the target console's codepage (adjust DECODE to yours).

Setup: copy config.example.env values into your environment, or edit CONFIG.
"""
import base64
import os
import subprocess
import sys

CONFIG = {
    # HTTP CONNECT proxy that can reach the overlay network (host:port).
    "PROXY": os.environ.get("OPS_PROXY", "your-proxy-host:3130"),
    # Target's overlay-network IP and admin user.
    "TARGET": os.environ.get("OPS_TARGET", "admin@YOUR_TARGET_OVERLAY_IP"),
    "KEY": os.environ.get("OPS_KEY", "~/.ssh/your_target_key"),
    # Persistent master connection: later calls reuse one handshake instead of
    # paying a fresh (and, on flaky proxies, failure-prone) connect each time.
    "CONTROL_PATH": os.path.expanduser("~/.ssh/cm-target"),
    "DECODE": "gb18030",  # console codepage of the target; e.g. cp936 / utf-8
}


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    ps = sys.argv[1]
    b64 = base64.b64encode(ps.encode("utf-16-le")).decode()
    remote = f"powershell -ExecutionPolicy Bypass -NoProfile -EncodedCommand {b64}"
    ssh = [
        "ssh",
        "-o", f"ProxyCommand=nc -X connect -x {CONFIG['PROXY']} %h %p",
        "-o", "ConnectTimeout=60",
        "-o", "StrictHostKeyChecking=no",
        "-o", "ServerAliveInterval=30",
        "-o", "ServerAliveCountMax=3",
        "-o", "ControlMaster=auto",
        "-o", f"ControlPath={CONFIG['CONTROL_PATH']}",
        "-o", "ControlPersist=120",
        "-i", os.path.expanduser(CONFIG["KEY"]),
        CONFIG["TARGET"],
    ]
    r = subprocess.run(ssh + [remote], capture_output=True, timeout=170)
    out = r.stdout.decode(CONFIG["DECODE"], errors="replace")
    err = r.stderr.decode(CONFIG["DECODE"], errors="replace")
    if out:
        print(out)
    if err:
        print(err, file=sys.stderr)
    sys.exit(r.returncode)


if __name__ == "__main__":
    main()
