# Revocation and recovery
At this checkpoint all planned installation destinations were absent. No rollback is due.

If the operator terminal is interrupted after a temporary history grant may have been installed, inspect the named active/retired policy and its hash. From a private Nexus terminal use the reviewed protected helper and the following history-only part of ROLLBACK_PLAN.md. A missing /run helper after a reboot requires the reviewed protected-copy and digest check first. Preserve collisions and drift for owner review. An unexpected execute grant requires immediate separate investigation.

```bash
set -euo pipefail
R=/run/jarvis-phase1b2-review
W=/opt/jarvis-provider/phase1b/worker.py
S=jarvis-backend-stage
printf '%s  %s\n' 8cd60e8b02d9427c52aaae781043bd6a71f965b18fe12389108c75353b2d4549 "$R/release_admin.py" | sudo /usr/bin/sha256sum --strict -c -
admin() { sudo /usr/bin/python3.14 -IB "$R/release_admin.py" "$@"; }
if sudo /usr/bin/test -f /etc/sudoers.d/jarvis-phase1b-history; then admin disable-history; fi
sudo /usr/sbin/visudo -c
sudo /usr/bin/test ! -e /etc/sudoers.d/jarvis-phase1b-execute
sudo /usr/bin/test ! -e /etc/sudoers.d/jarvis-phase1b-history
sudo /usr/bin/test ! -e /etc/jarvis-phase1b2-window/active
if sudo /usr/bin/sudo -n -l -U "$S" -u codex-jarvis -- /usr/bin/python3.14 -IB "$W"; then exit 1; fi
if sudo /usr/bin/sudo -n -l -U "$S" -u codex-jarvis -- /usr/bin/python3.14 -IB "$W" --history-only; then exit 1; fi
```

Inspect the complete effective sudo list for the staging identity and confirm genuine policy denials. After a grant was installed and revoked, verify the exact retired policy digest, be180df388f1cd6f5ef353dd70e52b77d98ff435ca3b1aeac828f81d5ac92332. Check for surviving worker and staging processes with pgrep -u codex-jarvis and pgrep -u jarvis-backend-stage, allowing the reviewed bounded 130-second drain. Report any residual process or unverified denial. Keep the inert release, service account, state, custody and retired rule. Do not remove a retired rule, reset a window or retire the installed release as routine cleanup.
