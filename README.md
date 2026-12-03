# dualpath-remote-ops-kit

A small, boring, resilient way to run commands on a Windows machine you own —
from a Linux box — **without** depending on any single network path, any
vendor remote-access tool, or a human clicking approval prompts at 4 a.m.

Born from a night of failures: the overlay network's proxy layer refused all
*new* connections for ~50 minutes (existing tunnels kept working), a rebooted
target came back with its SSH service stopped, and the vendor tool we used
before gated every command behind an on-screen approval that expired in two
minutes. None of these are exotic. This kit is the set of patterns that made
them non-events.

## The four patterns

### 1. Two paths, always on, sharing no failure point

- **Main path** — SSH over an overlay network (Tailscale-style). The target's
  `sshd` listens *only* on its overlay address: invisible from LAN and WAN,
  key-only auth, admin account. Reaching it from the operator box goes through
  an HTTP CONNECT proxy (`win_ps.py`).
- **Backup path** — a **reverse SSH tunnel the target dials out itself** to a
  cheap relay VPS you control (`revtun_loop.ps1` on the target,
  `win_ps_relay.py` on the operator side). Outbound dialling means NAT and
  overlay outages on the inbound side don't matter.

When one layer dies, you switch paths with one command instead of debugging
someone else's infrastructure at night. In our incident the backup path was
also *faster* (≈5× the throughput of the old single tunnel), because it skips
the overlay's relay hops.

### 2. Loop-hosted processes instead of watchdogs

The reverse tunnel is kept alive by a 6-line pattern: `while ($true) { ssh …;
sleep 5 }`, registered as a logon/startup task. No monitoring service, no
cron, no dashboard. A dead tunnel is back in seconds, and the "supervisor"
is too simple to have its own failure modes. The same idea applies to any
long-lived helper on the target.

### 3. Self-heal assertions on the target

"Service set to Automatic" is not self-healing: a service can be stopped
after reboot, or running but bound to an address that didn't exist yet at
boot. Ship a small guard script on the target that *asserts the end state* —
service running, start type correct, port actually listening on the overlay
address — and repairs what it finds (start it; if it's up but not listening,
wait for the overlay address to appear, then restart the service). Run it at
startup and every few minutes from a scheduled task, SYSTEM context, with a
plain append-only log. Assertions about *outcomes*, not about *settings*. (`scripts/sshd_guard.ps1` is exactly this, ready to register.)

### 4. Bridge-session command landing for GUI work

Some jobs must run inside the target's interactive desktop session (GUI
automation bridges, per-user tooling). Instead of driving them through a
separate remote-desktop tool with its own approvals, land the command through
the SSH channel you already trust: SSH in as admin, invoke the bridge's local
RPC script with an elevated shell, get exit codes and logs back
(`bridge_rpc.py`). The bridge stays a *tool*, never the *channel*.

Supporting habits:

- **Connection reuse everywhere** (SSH `ControlMaster` + `ControlPersist`):
  most "the network is flaky" pain is *new-connection* pain. Reuse one master
  and the flakiness mostly disappears; keep a stale-socket retry for when the
  master dies.
- **EncodedCommand for PowerShell**: send commands as UTF-16LE base64
  (`powershell -EncodedCommand`). Quoting bugs vanish.
- **One entry point**: give your team a single wrapper (`run` / `guest` /
  `health`) that tries main, retries once, then fails over to backup and
  *says which path served*. Nobody should have to remember which script fits
  which failure. (`scripts/dualpath_ctl.py` is ours.)
- **Files ≠ commands**: bulk file transfer should ride the fastest boring
  route available (shared folder, direct download on the target), not your
  command tunnel. Tunnels are for commands and small files; chunk large
  transfers and verify hashes.

## Layout

```
scripts/
  win_ps.py               main path: PowerShell over overlay SSH
  win_ps_relay.py         backup path: via relay reverse tunnel (+ --guest hop)
  bridge_rpc.py           GUI-session bridge calls over the main path
  revtun_loop.ps1         target-side reverse-tunnel keeper (loop-hosted)
  install_revtun_task.bat registers the loop as a logon task on the target
  dualpath_ctl.py         one entry point: run / guest / health with failover
  sshd_guard.ps1          target-side assertion self-heal for the sshd service
  install_guard_task.bat  registers the guard (startup + every 5 minutes)
config.example.env        every value you must fill in
```

## Setup sketch

1. Target: install OpenSSH Server, key-only auth, `ListenAddress` = the
   target's overlay IP only; admin public key in
   `C:\ProgramData\ssh\administrators_authorized_keys` with tight ACLs.
2. Target: place `revtun_loop.ps1`, fill its variables, run
   `install_revtun_task.bat` once.
3. Relay VPS: a normal SSH account that accepts the target's tunnel key;
   the tunnel publishes two loopback ports (host sshd, guest hop).
4. Operator box: copy `config.example.env`, fill it in, and call the scripts.

## Security notes

- Keys are the whole game: one key per role (operator→target, target→relay,
  operator→relay, guest), stored only on the machines that need them, never
  in this repo.
- The target's sshd is not exposed to LAN/WAN by design (overlay address
  only); the relay exposes nothing but normal SSH — the tunnel ports bind to
  the relay's loopback.
- Everything here assumes machines you own and are authorized to administer.

## License

MIT — see `LICENSE`.
