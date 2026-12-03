#!/usr/bin/env python3
"""Run a PowerShell command on the Windows target via the BACKUP path:
a reverse SSH tunnel that the target itself dials out to a relay VPS.

Route: this machine --> relay VPS (public SSH) --> ports the target's
outbound reverse tunnel published on the relay's loopback --> target sshd
(and optionally a second hop inside the target, e.g. a VM guest).

The two paths (see win_ps.py for the main one) share no failure point: when
the overlay/proxy layer is down, this path usually still works, and vice
versa. Local forwards to the relay are established on demand and reused.

Usage:
  win_ps_relay.py '<powershell command>'        # target host
  win_ps_relay.py --guest '<shell command>'     # second-hop guest via target

Setup: fill CONFIG via environment (see config.example.env). Run with a
Python whose codecs cover your target's console codepage.
"""
import base64
import os
import socket
import subprocess
import sys
import time

CONFIG = {
    "RELAY": os.environ.get("OPS_RELAY", "root@YOUR_RELAY_VPS_IP"),
    "RELAY_KEY": os.environ.get("OPS_RELAY_KEY", "~/.ssh/your_relay_key"),
    "TARGET_KEY": os.environ.get("OPS_KEY", "~/.ssh/your_target_key"),
    "TARGET_USER": os.environ.get("OPS_TARGET_USER", "admin"),
    "GUEST_KEY": os.environ.get("OPS_GUEST_KEY", "~/.ssh/your_guest_key"),
    "GUEST_USER": os.environ.get("OPS_GUEST_USER", "guestuser"),
    # Ports published by the target's reverse tunnel on the relay loopback.
    "RELAY_PORT_HOST": int(os.environ.get("OPS_RELAY_PORT_HOST", "12224")),
    "RELAY_PORT_GUEST": int(os.environ.get("OPS_RELAY_PORT_GUEST", "12222")),
    # Local forwards this script maintains.
    "LOCAL_PORT_HOST": 11224,
    "LOCAL_PORT_GUEST": 11222,
    "DECODE": "gb18030",
    "LOG": os.path.expanduser("~/ops_relay_forward.log"),
    # Optional: command used as ProxyCommand to reach the relay itself
    # (e.g. when your egress needs an HTTP CONNECT hop). Empty = direct.
    "RELAY_PROXY_COMMAND": os.environ.get("OPS_RELAY_PROXY_COMMAND", ""),
}


def relay_ssh_base():
    cmd = ["ssh", "-o", "StrictHostKeyChecking=accept-new",
           "-o", "ConnectTimeout=20",
           "-i", os.path.expanduser(CONFIG["RELAY_KEY"])]
    if CONFIG["RELAY_PROXY_COMMAND"]:
        cmd += ["-o", f"ProxyCommand={CONFIG['RELAY_PROXY_COMMAND']}"]
    cmd += [CONFIG["RELAY"]]
    return cmd


def port_open(port):
    s = socket.socket()
    s.settimeout(1.5)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    finally:
        s.close()


def ensure_forward():
    hp, gp = CONFIG["LOCAL_PORT_HOST"], CONFIG["LOCAL_PORT_GUEST"]
    if port_open(hp) and port_open(gp):
        return
    log = open(CONFIG["LOG"], "ab")
    subprocess.Popen(
        relay_ssh_base()[:-1] + ["-N", "-o", "ExitOnForwardFailure=yes",
                                 "-o", "ServerAliveInterval=30",
                                 "-o", "ServerAliveCountMax=3",
                                 "-L", f"127.0.0.1:{hp}:127.0.0.1:{CONFIG['RELAY_PORT_HOST']}",
                                 "-L", f"127.0.0.1:{gp}:127.0.0.1:{CONFIG['RELAY_PORT_GUEST']}",
                                 CONFIG["RELAY"]],
        stdout=log, stderr=log, start_new_session=True)
    for _ in range(20):
        if port_open(hp) and port_open(gp):
            return
        time.sleep(1)
    raise SystemExit(f"relay forward did not come up; see {CONFIG['LOG']}")


def main():
    args = sys.argv[1:]
    guest = bool(args and args[0] == "--guest")
    if guest:
        args = args[1:]
    if not args:
        raise SystemExit(__doc__)
    ensure_forward()
    if guest:
        cmd = ["ssh", "-p", str(CONFIG["LOCAL_PORT_GUEST"]),
               "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=20",
               "-i", os.path.expanduser(CONFIG["GUEST_KEY"]),
               f"{CONFIG['GUEST_USER']}@127.0.0.1", args[0]]
        r = subprocess.run(cmd, capture_output=True, timeout=170)
        sys.stdout.write(r.stdout.decode("utf-8", errors="replace"))
        sys.stderr.write(r.stderr.decode("utf-8", errors="replace"))
        sys.exit(r.returncode)
    ps = args[0]
    b64 = base64.b64encode(ps.encode("utf-16-le")).decode()
    remote = f"powershell -ExecutionPolicy Bypass -NoProfile -EncodedCommand {b64}"
    cmd = ["ssh", "-p", str(CONFIG["LOCAL_PORT_HOST"]),
           "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=20",
           "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=3",
           "-i", os.path.expanduser(CONFIG["TARGET_KEY"]),
           f"{CONFIG['TARGET_USER']}@127.0.0.1", remote]
    r = subprocess.run(cmd, capture_output=True, timeout=170)
    out = r.stdout.decode(CONFIG["DECODE"], errors="replace")
    err = r.stderr.decode(CONFIG["DECODE"], errors="replace")
    if out:
        print(out)
    if err:
        print(err, file=sys.stderr)
    sys.exit(r.returncode)


if __name__ == "__main__":
    main()
