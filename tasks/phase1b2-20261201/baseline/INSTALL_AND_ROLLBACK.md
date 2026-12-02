# Installation, verification and rollback

The following Bash commands target nexus-services. Only the first block is unprivileged preparation. Each later block requires separate owner authorization. Keep one terminal open for the functions and paths defined below. Stop on any failed check, unexpected existing path, or policy outside the two specified grants. Do not replace an existing release or change the production service.

## Verify and reconstruct locally

Compare the ZIP's SHA-256 to the digest delivered independently with the review. In addition to archive CRCs, the manifest covers every payload member.

```bash
set -euo pipefail
umask 077
D=/mnt/nexus-archive/shared/audits/JARVIS-Phase-1B1-FEqpYkIj
P="$D/packet"
Z="$D/JARVIS-Phase-1B1-Worker-Launch-Review.zip"
WT=/mnt/nexus-archive/shared/audits/JARVIS-Phase-1B-t3u227_k/worktree
sha256sum "$Z"
unzip -tqq "$Z"
(cd "$P" && sha256sum --strict -c SHA256SUMS)
(cd "$P/worker" && sha256sum --strict -c ../WORKER_SHA256SUMS)
test "$(git -C "$WT" rev-parse HEAD)" = 92f3e81ed4a94012b3c3c02ffddbaced2d64d37f
test -z "$(git -C "$WT" status --porcelain)"
test "$(hostname -s)" = nexus-services
test "$(id -u codex-jarvis)" = 1002
test "$(id -g codex-jarvis)" = 1002
test "$(id -G codex-jarvis)" = 1002
printf '%s  %s\n' b76a027d6b210f9a8da7aaf321dd235c700f0ef7a794d4a5314b9af6c134f0f0 /opt/codex-jarvis/0.171.0/bin/codex 235b718f4be20cac6880259e4668813550ba1255b35c03ccc66c24b2e0f87b2f /etc/ssl/certs/ca-certificates.crt | sha256sum --strict -c -
BUILD=$(mktemp -d "$D/review-build-XXXXXXXX")
/usr/bin/python3.14 -IB "$P/build_stage_image.py" "$BUILD/stage.tgz"
printf '%s  %s\n' 48ed5cc00bd8ca6d31d393a44dcf15373cdc47e36d1a7ad224ce330acc90c5df "$BUILD/stage.tgz" | sha256sum --strict -c -
```

## Approved host installation only

Create a private verification directory on the root-owned /run filesystem. Validate the protected copies before running the installer or extracting the allowlisted, deterministic staging image. The installer uses the ZIP on stdin only as data and independently pins every installed worker and policy byte. Files under /run are ephemeral. After a reboot repeat the protected-copy and hash checks in a fresh root-owned directory before using the installer.

```bash
R=/run/jarvis-phase1b1-review
Q=/opt/jarvis-provider/qualification-1b1
sudo /usr/bin/mkdir -m 0700 "$R"
sudo /usr/bin/tee "$R/release_admin.py" < "$P/release_admin.py" >/dev/null
sudo /usr/bin/tee "$R/stage.tgz" < "$BUILD/stage.tgz" >/dev/null
printf '%s  %s\n' 4c7e53589793850839fe7a1961392c87576c23399986ac671a938f44f64a735c "$R/release_admin.py" 48ed5cc00bd8ca6d31d393a44dcf15373cdc47e36d1a7ad224ce330acc90c5df "$R/stage.tgz" | sudo /usr/bin/sha256sum --strict -c -
admin() { sudo /usr/bin/python3.14 -IB "$R/release_admin.py" "$@"; }
admin install-release < "$Z"
admin verify-release
sudo /usr/bin/mkdir -m 0700 "$Q"
sudo /usr/bin/tar --no-same-owner -xzf "$R/stage.tgz" -C "$Q"
sudo /usr/bin/find "$Q" -type f -exec chmod 0444 '{}' +
sudo /usr/bin/find "$Q" -type d -exec chmod 0555 '{}' +
unsafe_entry=$(sudo /usr/bin/find "$Q" \( ! -user root -o ! -group root -o -perm /0222 \) -print -quit)
test -z "$unsafe_entry"
```

The ten worker files are installed at /opt/jarvis-provider/phase1b with mode 0444. Its directories are 0555; the parent is root-owned. verify-release checks ownership, modes, exact inventory and file digests. A previous installation or mismatched bytes require investigation. No existing runtime binary is overwritten.

## Proposed service principal and history permission

Approve a separate staging principal before running these commands. The privileged nexus account must not receive a worker rule. If either name already exists, stop for attribution and an effective privilege review. No production unit or persistent listener is required.

```bash
if getent passwd jarvis-backend-stage || getent group jarvis-backend-stage; then exit 1; fi
sudo /usr/sbin/useradd --system --user-group --no-create-home --home-dir /var/lib/jarvis-phase1b1 --shell /usr/sbin/nologin jarvis-backend-stage
id jarvis-backend-stage
test "$(id -G jarvis-backend-stage)" = "$(id -g jarvis-backend-stage)"
admin install-history < "$Z"
sudo /usr/sbin/visudo -c
W=/opt/jarvis-provider/phase1b/worker.py
allows() { sudo /usr/bin/sudo -n -l -U jarvis-backend-stage -u codex-jarvis -- /usr/bin/python3.14 -IB "$W" "$@"; }
allows --history-only
if allows; then exit 1; fi
if allows --extra; then exit 1; fi
sudo /usr/bin/sudo -ll -U jarvis-backend-stage
```

Review all effective rules and host settings as the operator. Require only the single expected rule at this point. Confirm sudo, PAM, terminal/session recorders and service instrumentation do not capture stdio, environment or private identity entry. The host uses sudo-rs. Its parser rejected per-rule NOLOG_INPUT/NOLOG_OUTPUT tags in rehearsal. The provided rules consequently require independent verification of the effective I/O policy. Keep host controls in place. If IO privacy, stdio transport or effective access cannot be established, hold the canary. A namespace with no-new-privileges cannot qualify a setuid transition. The actual staging service context must support this narrow launch under existing controls.

## Execution permission for the attended window

Run only after reviewing the custody procedure, authorizing exactly one live staging turn, checking for other UID 1002 processes and verifying the pinned release. These commands check command authorization without invoking the worker. Stop if any negative check succeeds.

```bash
cd /
if pgrep -u codex-jarvis >/dev/null; then exit 1; fi
close_window() {
    for grant in execute history; do
        if sudo /usr/bin/test -f "/etc/sudoers.d/jarvis-phase1b-$grant"; then
            admin "disable-$grant" || echo "Operator revocation required for $grant" >&2
        fi
    done
}
trap close_window EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
admin verify-release
admin install-execute < "$Z"
allows
allows --history-only
if allows --history-only extra; then exit 1; fi
if sudo /usr/bin/sudo -n -l -U jarvis-backend-stage -u codex-jarvis -- /usr/bin/python3.14 -c pass; then exit 1; fi
if sudo /usr/bin/sudo -n -l -U jarvis-backend-stage -u root -- /usr/bin/python3.14 -IB "$W"; then exit 1; fi
sudo /usr/bin/sudo -ll -U jarvis-backend-stage
```

Keep terminal A open through verification and revocation. Its exit trap attempts to revoke any remaining grants if a step fails. After a lost terminal, power loss or failed sudo, check and revoke both grants explicitly from a fresh operator shell. Complete the two-terminal procedure in CUSTODY_AND_CANARY.md. On interruption or an unexpected outcome, close admission immediately. Removing a sudoers grant prevents later launches; existing processes need to shut down and be checked independently.

## Rollback

From the same owner shell, disable each installed rule exactly once. A collision, altered rule or unexpected effective permission requires operator investigation. Run history verification between the two revocations only while separately approved. If a rule was already disabled during the canary, skip its disable command. Keep the staging database, witness, permits and custody in place for investigation.

```bash
if sudo /usr/bin/test -f /etc/sudoers.d/jarvis-phase1b-execute; then admin disable-execute; fi
if allows; then exit 1; fi
if sudo /usr/bin/test -f /etc/sudoers.d/jarvis-phase1b-history; then admin disable-history; fi
if allows --history-only; then exit 1; fi
sudo /usr/sbin/visudo -c
if pgrep -u codex-jarvis >/dev/null || pgrep -u jarvis-backend-stage >/dev/null; then exit 1; fi
admin retire-release
sudo /usr/bin/test ! -e /opt/jarvis-provider/phase1b
sudo /usr/bin/test -d /opt/jarvis-provider/.phase1b-retired-92f3e81e
```

Retirement moves the verified tree under the same root-owned parent. Disabled rules remain dot-prefixed for inspection. Leave the staging account and offline support image inert pending a separate retention decision. Rollback requires no production restart, auth-store operation, database downgrade or firewall change.
