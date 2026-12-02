# Owner-run commands on nexus-services

These blocks are prepared for the named approvals. Run each approved block in the same private Bash shell unless Terminal B is specified. Lines prefixed with sudo have **not** run on the host. If a command or negative check fails, stop activation and use ROLLBACK_PLAN.md. Preserve all partial directories for inspection.

## Prepare the verified payload

The out-of-band ZIP SHA-256 is in the delivery message. Compare it before running any code from the ZIP. The installer and qualification tar have independent embedded check values below.

```bash
set -euo pipefail
umask 077
Z='/opt/apps/IT TRAINING PROJECT CODE/projects/JARVIS/tasks/phase1b2-20261201/JARVIS-Phase-1B2-Staging-Acceptance.zip'
sha256sum -- "$Z"
unzip -tqq "$Z"
P=$(mktemp -d /tmp/jarvis-1b2-review-XXXXXXXX)
unzip -q "$Z" -d "$P"
(cd "$P" && sha256sum --strict -c SHA256SUMS >/dev/null)
test "$(hostname -s)" = nexus-services
test "$(id -u codex-jarvis)" = 1002
test "$(id -g codex-jarvis)" = 1002
test "$(id -G codex-jarvis)" = 1002
printf '%s  %s\n' b76a027d6b210f9a8da7aaf321dd235c700f0ef7a794d4a5314b9af6c134f0f0 /opt/codex-jarvis/0.171.0/bin/codex 8bdca9389f256c65e5364eda272cca7ae7a57d9034a252a1fa6a5c20d861582d /etc/ssl/certs/ca-certificates.crt | sha256sum --strict -c -
R=/run/jarvis-phase1b2-review
Q=/opt/jarvis-provider/qualification-1b2
W=/opt/jarvis-provider/phase1b/worker.py
S=jarvis-backend-stage
```

## A. Protected worker and support files

The /run directory is ephemeral. A reboot requires a fresh protected copy of the installer and the same hash check. install-release checks /opt ancestry, final layout and input hashes. The tar contains reviewed regular files only. The following inventory verification covers all installed worker and support files.

```bash
sudo /usr/bin/mkdir -m 0700 "$R"
for n in release_admin.py stage.tgz INSTALL_INVENTORY.csv; do
    sudo /usr/bin/tee "$R/$n" < "$P/$n" >/dev/null
    sudo /usr/bin/chmod 0400 "$R/$n"
done
printf '%s  %s\n' 8cd60e8b02d9427c52aaae781043bd6a71f965b18fe12389108c75353b2d4549 "$R/release_admin.py" c61192b3432cb7021b47e85bb6388af96310217d8284586543f5b71c7d122680 "$R/stage.tgz" 378b94f004d5920b88158cfe6bcf7f167735cb22b10cd4036aea54d90c4777ec "$R/INSTALL_INVENTORY.csv" | sudo /usr/bin/sha256sum --strict -c -
admin() { sudo /usr/bin/python3.14 -IB "$R/release_admin.py" "$@"; }
admin install-release < "$Z"
admin verify-release
sudo /usr/bin/mkdir -m 0700 "$Q"
sudo /usr/bin/tar --no-same-owner -xzf "$R/stage.tgz" -C "$Q"
sudo /usr/bin/find "$Q" -type f -exec /usr/bin/chmod 0444 '{}' +
sudo /usr/bin/find "$Q" -type d -exec /usr/bin/chmod 0555 '{}' +
sudo /usr/bin/python3.14 -IB - "$R/INSTALL_INVENTORY.csv" <<'PYVERIFY'
import csv, hashlib, pathlib, stat, sys
roots = [pathlib.Path('/opt/jarvis-provider/phase1b'), pathlib.Path('/opt/jarvis-provider/qualification-1b2')]
with open(sys.argv[1]) as f:
    expected = {pathlib.Path(r['absolute_path']):r for r in csv.DictReader(f) if r['absolute_path'].startswith('/opt/')}
actual = set()
for root in roots:
    for p in [root, *root.rglob('*')]:
        st = p.lstat()
        assert st.st_uid == st.st_gid == 0
        if stat.S_ISDIR(st.st_mode):
            assert stat.S_IMODE(st.st_mode) == 0o555
        else:
            assert stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and stat.S_IMODE(st.st_mode) == 0o444
            assert hashlib.sha256(p.read_bytes()).hexdigest() == expected[p]['sha256']
            actual.add(p)
assert actual == set(expected)
PYVERIFY
```

## B. Service identity and protected state

```bash
if getent passwd "$S" || getent group "$S"; then exit 1; fi
sudo /usr/sbin/useradd --system --user-group --no-create-home --home-dir /var/lib/jarvis-phase1b2 --shell /usr/sbin/nologin "$S"
id "$S"
test "$(id -G "$S")" = "$(id -g "$S")"
stage() { sudo -u "$S" -- /usr/bin/env -i PATH=/usr/bin:/bin HOME=/var/lib/jarvis-phase1b2 /usr/bin/python3.14 -IB "$Q/staging/canary.py" "$@"; }
owner() { sudo /usr/bin/python3.14 -IB "$Q/staging/issuer.py" "$@"; }
stage settings
owner prepare-custody
sudo -u "$S" -- /usr/bin/test ! -x /home/codex-jarvis
sudo -u "$S" -- /usr/bin/test ! -r /etc/jarvis-phase1b2/permit.key
sudo -u "$S" -- /usr/bin/test ! -w /opt/jarvis-provider/phase1b
sudo -u codex-jarvis -- /usr/bin/test ! -x /var/lib/jarvis-phase1b2
sudo -u codex-jarvis -- /usr/bin/test ! -x /etc/jarvis-phase1b2
sudo -u codex-jarvis -- /usr/bin/test ! -w "$W"
```

## C. History rule and unarmed service-to-worker proof

```bash
cd /
allows() { sudo /usr/bin/sudo -n -l -U "$S" -u codex-jarvis -- /usr/bin/python3.14 -IB "$W" "$@"; }
deny() { if "$@"; then echo "Unexpected permission" >&2; return 1; fi; }
admin install-history < "$Z"
sudo /usr/sbin/visudo -c
sudo /usr/bin/sudo -ll -U "$S"
allows --history-only
deny allows
deny allows --history-only extra
deny allows ';'
deny sudo /usr/bin/sudo -n -l -U "$S" -u root -- /usr/bin/python3.14 -IB "$W" --history-only
deny sudo /usr/bin/sudo -n -l -U "$S" -u codex-jarvis -- /usr/bin/python3.14 -c pass
deny sudo /usr/bin/sudo -n -l -U "$S" -u codex-jarvis -- /usr/bin/python3.14 -IB /tmp/worker.py --history-only
sudo /usr/bin/test ! -e /etc/jarvis-phase1b2-window/active
sudo -u "$S" -- /usr/bin/env -i PATH=/usr/bin:/bin /usr/bin/sudo -n -u codex-jarvis -- /usr/bin/python3.14 -IB "$W" --history-only </dev/null | /usr/bin/python3.14 -IB -c 'import json,sys; d=json.load(sys.stdin); assert d["mode"]=="unarmed-history-preflight" and d["uid"]==d["gid"]==1002 and set(d["groups"])<={1002} and d["stdin_tty"] is d["stdout_tty"] is False; print("UID 1002 unarmed stdio verified")'
```

Review effective command/path aliases, inherited sudo grants, group memberships, sudo I/O logging, PAM/session recording and terminal capture as the actual operator. Alias matching can depend on the installed sudo implementation and inode canonicalization. A path alias to a different executable must never pass. The older host parser did not accept per-rule NOLOG_INPUT/NOLOG_OUTPUT tags. Keep host audit controls intact. Failure to establish private stdio blocks D/E. Disable history if the attended work will not proceed immediately; a retired policy requires a newly reviewed campaign before regrant.

## D. Bind trust, without a turn

Use the private operator TTY after the host recording review. The issuer prompts for independently verified app-server userId and quota accountId and the owner's minimum remaining reserve. Never inspect auth.json to obtain these values. If trusted values are unavailable, hold the canary pending a separately authorized identity ceremony.

```bash
owner bind-account
sudo /usr/bin/test ! -e /etc/jarvis-phase1b2-window/active
```

Execution-rule activation and the one terminal confirmation belong only to decision E in LIVE_CANARY_PLAN.md.
