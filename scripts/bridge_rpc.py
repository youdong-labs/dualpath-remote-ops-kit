#!/usr/bin/env python3
"""Drive a desktop-automation bridge that lives in the target's GUI session,
by landing commands through the SSH channel (main path).

Pattern ("bridge-session command landing"): some work on a Windows box must
run inside the interactive desktop session (GUI automation, per-user tasks).
Instead of a separate remote-desktop round trip, we SSH in as admin and invoke
the bridge's local RPC script with an elevated PowerShell; the bridge executes
in-session and returns exit codes and logs. No per-command approval prompts.

Usage: bridge_rpc.py <ToolName> '<json-args>'
Set BRIDGE_MUX=1 to reuse one persistent SSH master for the bridge calls.
"""
import base64
import os
import subprocess
import sys

CONFIG = {
    "PROXY": os.environ.get("OPS_PROXY", "your-proxy-host:3130"),
    "TARGET": os.environ.get("OPS_TARGET", "admin@YOUR_TARGET_OVERLAY_IP"),
    "KEY": os.environ.get("OPS_KEY", "~/.ssh/your_target_key"),
    # Directory on the target that holds the bridge's rpc_call.ps1.
    "BRIDGE_DIR": os.environ.get("OPS_BRIDGE_DIR", r"C:\path\to\your-bridge"),
    "DECODE": "gb18030",
}
MUX_SOCKET = os.path.expanduser("~/.ssh/bridge_mux_target")


def ssh_base(mux=False):
    base = [
        "ssh",
        "-o", f"ProxyCommand=nc -X connect -x {CONFIG['PROXY']} %h %p",
        "-o", "ConnectTimeout=60",
        "-o", "StrictHostKeyChecking=no",
        "-i", os.path.expanduser(CONFIG["KEY"]),
        CONFIG["TARGET"],
    ]
    if mux:
        base += [
            "-o", "ControlMaster=auto",
            "-o", "ControlPath=" + os.path.expanduser("~/.ssh/bridge_mux_%r@%h:%p"),
            "-o", "ControlPersist=300",
        ]
    return base


def run_rpc(tool, arguments):
    # Arguments JSON sits inside a PowerShell single-quoted string;
    # escape literal single quotes by doubling them (PowerShell '' escape).
    arguments = arguments.replace("'", "''")
    ps = (
        f"cd {CONFIG['BRIDGE_DIR']}; "
        f".\\rpc_call.ps1 -Tool {tool} -Arguments '{arguments}' -TimeoutSec 85"
    )
    b64 = base64.b64encode(ps.encode("utf-16-le")).decode()
    remote = f"powershell -ExecutionPolicy Bypass -NoProfile -EncodedCommand {b64}"
    mux = os.environ.get("BRIDGE_MUX") == "1"
    r = subprocess.run(ssh_base(mux) + [remote], capture_output=True, timeout=180)
    if r.returncode != 0 and mux:
        # Master may be dead (e.g. this machine rebooted) leaving a stale
        # socket: drop it and retry once over a plain connection.
        try:
            os.unlink(MUX_SOCKET)
        except OSError:
            pass
        r = subprocess.run(ssh_base(False) + [remote], capture_output=True, timeout=180)
    out = r.stdout.decode(CONFIG["DECODE"], errors="replace")
    err = r.stderr.decode(CONFIG["DECODE"], errors="replace")
    if out:
        print(out)
    if err:
        print(err, file=sys.stderr)
    return r.returncode


if __name__ == "__main__":
    tool = sys.argv[1]
    args = sys.argv[2] if len(sys.argv) > 2 else "{}"
    sys.exit(run_rpc(tool, args))
