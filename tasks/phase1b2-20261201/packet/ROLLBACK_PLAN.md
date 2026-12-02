# Close the attended campaign

Revoke execution first. Revoking rules prevents future launches; an already running worker requires separate verification. Preserve native history, signed envelopes and SQLite state for the owner. None of these steps requires a production restart or ledger migration.

```bash
set -euo pipefail
R=/run/jarvis-phase1b2-review
W=/opt/jarvis-provider/phase1b/worker.py
S=jarvis-backend-stage
printf '%s  %s\n' 8cd60e8b02d9427c52aaae781043bd6a71f965b18fe12389108c75353b2d4549 "$R/release_admin.py" | sudo /usr/bin/sha256sum --strict -c -
admin() { sudo /usr/bin/python3.14 -IB "$R/release_admin.py" "$@"; }
for g in execute history; do
    if sudo /usr/bin/test -f "/etc/sudoers.d/jarvis-phase1b-$g"; then admin "disable-$g"; fi
done
sudo /usr/sbin/visudo -c
if sudo /usr/bin/sudo -n -l -U "$S" -u codex-jarvis -- /usr/bin/python3.14 -IB "$W"; then exit 1; fi
if sudo /usr/bin/sudo -n -l -U "$S" -u codex-jarvis -- /usr/bin/python3.14 -IB "$W" --history-only; then exit 1; fi
T=/etc/jarvis-phase1b2-window
if sudo /usr/bin/test -d "$T/active"; then
    sudo /usr/bin/test ! -e "$T/.revoked"
    sudo /usr/bin/mv -T --no-clobber "$T/active" "$T/.revoked"
    sudo /usr/bin/test ! -e "$T/active"
fi
for i in $(seq 1 130); do
    if ! pgrep -u codex-jarvis >/dev/null && ! pgrep -u "$S" >/dev/null; then break; fi
    sleep 1
done
if pgrep -u codex-jarvis >/dev/null || pgrep -u "$S" >/dev/null; then exit 1; fi
admin retire-release
sudo /usr/bin/test ! -e /opt/jarvis-provider/phase1b
sudo /usr/bin/test -d /opt/jarvis-provider/.phase1b-retired-1b2
```

The retired active worker tree and dot-prefixed disabled rules stay under root control. The qualification image, service account, custody keys and databases remain inert pending an owner retention decision. The one-shot campaign directory is never reset by these commands. If the root installer was lost after reboot, repeat only its protected-copy/hash check in a fresh root-owned /run directory. If a disable command fails, a rule has drifted, the retired destination exists, another grant matches, or a worker survives its deadline, cease staging and resolve the specific host condition before claiming rollback.
