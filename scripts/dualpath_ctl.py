#!/usr/bin/env python3
"""dualpath_ctl - one entry point over the dual-path kit (v0.2).

Your team should never have to remember which script fits which failure:
  run    -> main path, retry once, then automatic failover to the backup path
  guest  -> second-hop guest: local forward first, then the backup path
  health -> probe both paths + assert the target's sshd end state

Usage:
  dualpath_ctl.py run '<powershell command>'
  dualpath_ctl.py guest '<shell command>'
  dualpath_ctl.py health

Exit codes: 0 ok; 2 main failed but backup served (run/guest); 1 all failed.
Point MAIN_SCRIPT / RELAY_SCRIPT at win_ps.py / win_ps_relay.py from this kit.
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MAIN = [sys.executable, os.environ.get("OPS_MAIN_SCRIPT", os.path.join(HERE, "win_ps.py"))]
RELAY = [sys.executable, os.environ.get("OPS_RELAY_SCRIPT", os.path.join(HERE, "win_ps_relay.py"))]
EXPECTED_HOSTNAME = os.environ.get("OPS_EXPECTED_HOSTNAME", "YOUR_TARGET_HOSTNAME")
GUEST_LOCAL = ["ssh", "-p", os.environ.get("OPS_GUEST_LOCAL_PORT", "12222"),
               "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=15",
               "-i", os.path.expanduser(os.environ.get("OPS_GUEST_KEY", "~/.ssh/your_guest_key")),
               f"{os.environ.get('OPS_GUEST_USER', 'guestuser')}@127.0.0.1"]
RUN_TIMEOUT = 180
DECODE = "gb18030"  # target console codepage; adjust to yours


def call(argv, timeout=RUN_TIMEOUT):
    try:
        r = subprocess.run(argv, capture_output=True, timeout=timeout)
        return (r.returncode,
                r.stdout.decode(DECODE, errors="replace"),
                r.stderr.decode(DECODE, errors="replace"))
    except subprocess.TimeoutExpired:
        return 124, "", f"timeout after {timeout}s"
    except Exception as e:  # noqa: BLE001
        return 1, "", f"{type(e).__name__}: {e}"


def cmd_run(ps):
    rc, out, _ = call(MAIN + [ps])
    if rc == 0:
        print(out, end="")
        return 0
    print("[ctl] main path failed, retrying once...", file=sys.stderr)
    time.sleep(3)
    rc, out, _ = call(MAIN + [ps])
    if rc == 0:
        print(out, end="")
        return 0
    print("[ctl] main path failed again, failing over to backup...", file=sys.stderr)
    rc2, out2, err2 = call(RELAY + [ps])
    if out2:
        print(out2, end="")
    if err2:
        print(err2, file=sys.stderr)
    if rc2 == 0:
        print("[ctl] served by backup path", file=sys.stderr)
        return 2
    print(f"[ctl] BOTH paths failed (backup rc={rc2})", file=sys.stderr)
    return 1


def cmd_guest(cmd):
    rc, out, _ = call(GUEST_LOCAL + [cmd], timeout=120)
    if rc == 0:
        print(out, end="")
        return 0
    print("[ctl] guest local forward failed, trying backup path...", file=sys.stderr)
    rc2, out2, err2 = call(RELAY + ["--guest", cmd], timeout=120)
    if out2:
        print(out2, end="")
    if rc2 == 0:
        print("[ctl] guest served by backup path", file=sys.stderr)
        return 2
    print(f"[ctl] guest BOTH paths failed (backup rc={rc2})", file=sys.stderr)
    return 1


def probe(argv, label):
    t0 = time.time()
    rc, out, _ = call(argv, timeout=90)
    ok = rc == 0 and EXPECTED_HOSTNAME in out
    print(f"{label}: {'OK' if ok else 'FAIL'} ({time.time() - t0:.1f}s)")
    return ok


def cmd_health():
    main_ok = probe(MAIN + ["hostname"], "main   (overlay)")
    backup_ok = probe(RELAY + ["hostname"], "backup (relay revtun)")
    path = MAIN if main_ok else (RELAY if backup_ok else None)
    if path is None:
        print("sshd assertion: SKIPPED (no path up)")
        return 1
    ps = ("$s = Get-Service sshd; "
          "$listen = Get-NetTCPConnection -LocalPort 22 -State Listen -ErrorAction SilentlyContinue; "
          "\"sshd=$($s.Status) start=$($s.StartType) listen22=$([bool]$listen)\"")
    rc, out, _ = call(path + [ps], timeout=90)
    if "sshd=" not in out:  # first-use module load can swallow the first run
        rc, out, _ = call(path + [ps], timeout=90)
    line = out.strip().splitlines()[-1] if out.strip() else ""
    healthy = "Running" in line and "Automatic" in line and "True" in line
    print(f"sshd assertion: {'OK' if healthy else 'CHECK'} [{line}]")
    return 0


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    mode = sys.argv[1]
    if mode == "run" and len(sys.argv) >= 3:
        return cmd_run(sys.argv[2])
    if mode == "guest" and len(sys.argv) >= 3:
        return cmd_guest(sys.argv[2])
    if mode == "health":
        return cmd_health()
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
