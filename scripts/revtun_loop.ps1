# revtun_loop.ps1 - runs ON the target Windows host.
# Keeps a reverse SSH tunnel to the relay VPS alive forever: the ssh process
# is wrapped in an endless loop; when it exits (network drop, relay reboot),
# it is relaunched after a short pause. No scheduler/watchdog service needed.
#
# Publishes on the relay's loopback:
#   RELAY_PORT_HOST  -> this host's sshd (reached via its overlay address)
#   RELAY_PORT_GUEST -> a second hop inside this host (e.g. a VM guest's ssh)
# Fill the variables below (or adapt to your config scheme) before use.
$RelayUserHost = 'root@YOUR_RELAY_VPS_IP'
$KeyPath       = 'D:\ops\tunnel_key'      # key the relay accepts for this host
$LogPath       = 'D:\ops\revtun.log'
$TargetSsh     = 'YOUR_TARGET_OVERLAY_IP:22'      # this host's sshd endpoint
$GuestSsh      = '127.0.0.1:2222'                 # second hop (host-forward to guest)
$RelayPortHost = 12224
$RelayPortGuest = 12222

while ($true) {
  ssh.exe -N -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -o ExitOnForwardFailure=yes -i $KeyPath -R "127.0.0.1:${RelayPortHost}:${TargetSsh}" -R "127.0.0.1:${RelayPortGuest}:${GuestSsh}" $RelayUserHost >> $LogPath 2>&1
  Start-Sleep -Seconds 5
}
