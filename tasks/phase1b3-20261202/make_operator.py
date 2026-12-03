from pathlib import Path
import zipfile,re
t=Path(__file__).resolve().parent
with zipfile.ZipFile(next((t.parent/'phase1b2-20261201').glob('*.zip'))) as z:
    prepare,release,identity,history,live=re.findall(r'```bash\n(.*?)\n```',z.read('EXACT_INSTALL_COMMANDS.md').decode(),re.S)
parts=[]
def add(s): parts.append(s.strip()+'\n')
add("""#!/usr/bin/bash
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/bin LC_ALL=C
test "$(id -un)" = nexus
test -t 0 && test -t 1 || { echo 'Use a private interactive Nexus terminal.' >&2; exit 1; }
D='/opt/apps/IT TRAINING PROJECT CODE/projects/JARVIS/tasks/phase1b3-20261202'
LOG=$(mktemp "$D/operator-receipt-XXXXXXXX")
mark() { printf '%s %s\\n' "$(date -Is)" "$1" | tee -a "$LOG"; }
echo "Resume receipt: $LOG"
armed=0
finish() {
    rc=$?
    trap - EXIT
    if (( armed )); then
        if ! sudo /usr/bin/test ! -e /etc/sudoers.d/jarvis-phase1b-history; then
            if ! admin disable-history; then
                mark 'URGENT: history revocation failed or unverifiable; inspect protected policy now'
                exit 1
            fi
        fi
        if ! sudo /usr/sbin/visudo -c; then mark 'URGENT: effective policy needs inspection'; exit 1; fi
        mark 'Interrupted during history checks. Inspect active and retired paths, effective grants and worker processes before resuming.'
    fi
    if (( rc != 0 )); then mark "Stopped exit=$rc; preserve partial state. Do not rerun installation."; fi
    exit "$rc"
}
trap finish EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP
/usr/bin/python3.14 -IB - <<'PREFLIGHT'
"""+(t/'preflight.py').read_text()+'PREFLIGHT')
add(prepare)
add("""
mark 'Public preflight passed; interactive sudo required for protected checks.'
sudo -v
sudo /usr/sbin/visudo -c
# Stat one known campaign path. Do not list the worker home or examine any credential.
for p in /home/codex-jarvis/codex/phase1b2-attended /etc/jarvis-phase1b2-window "$Q" "$R"; do
    sudo /usr/bin/test ! -e "$p"
    sudo /usr/bin/test ! -L "$p"
done
if sudo /usr/bin/grep -rEli 'jarvis-backend-stage|jarvis-phase1b|/opt/jarvis-provider' /etc/sudoers /etc/sudoers.d; then
    echo 'Conflicting host policy reference; stop before installation.' >&2; exit 1
else
    test "$?" = 1
fi
echo 'Review active sudo/PAM, SSH or console recording, remote collectors and local terminal capture in this private terminal. Follow any additional policy includes. Command metadata auditing can remain enabled.'
sudo /usr/bin/grep -Ei '^[[:space:]]*(Defaults|[#@]include)' /etc/sudoers || { test "$?" = 1; }
if sudo /usr/bin/grep -rEi '^[[:space:]]*(Defaults|[#@]include)|LOG_INPUT|LOG_OUTPUT' /etc/sudoers.d; then :; else test "$?" = 1; fi
echo 'Confirm the relevant service state is protected, no conflicting active campaign or grant exists, and the worker pipes will not be recorded. If unverifiable, press Enter to stop.'
read -r -p 'Type PRIVATE PREFLIGHT CHECKED to proceed: ' reply
test "$reply" = 'PRIVATE PREFLIGHT CHECKED'
mark 'Operator attested protected preflight and private session review.'
""")
add("""
production_snapshot() {
    /usr/bin/systemctl list-units --all --type=service --no-legend --no-pager --plain 'jarvis*' 'aurora*' | sort || return 1
    /usr/bin/docker ps -a --filter name=jarvis --filter name=aurora --format '{{.Names}} {{.ID}} {{.State}}' | sort || return 1
    /usr/bin/ss -H -lnt '( sport = :8000 or sport = :18080 )' | awk '{print $1,$4}' | sort || return 1
    /usr/bin/find '/opt/apps/IT TRAINING PROJECT CODE/projects/JARVIS/data' -xdev -printf '%P %i %s %m %T@ %C@\\n' | sort | /usr/bin/sha256sum
}
before_prod=$(production_snapshot) || exit 1
mark "Production observations before: $(printf '%s' "$before_prod" | sha256sum)"
""")
add(release)
add("mark 'A passed: verified directory owners/modes and all 306 installed file digests against inventory.'")
add(identity)
add("""
sudo -u "$S" -- /usr/bin/test ! -x '/opt/apps/IT TRAINING PROJECT CODE/projects'
sudo -u "$S" -- /usr/bin/test ! -w "$W"
sudo /usr/bin/test -f /etc/jarvis-phase1b2/permit.key
test "$(getent passwd "$S" | cut -d: -f6-7)" = '/var/lib/jarvis-phase1b2:/usr/sbin/nologin'
mark "B passed: stage UID=$(id -u "$S") GID=$(id -g "$S"); custody and negative access checks passed."
cd /
sudo -u "$S" -- /usr/bin/env -i PATH=/usr/bin:/bin /usr/bin/python3.14 -IB - <<'DBONLY'
"""+(t/'db_probe.py').read_text()+'DBONLY')
add("mark 'Installed image and disposable database lookup/reopen passed.'")
pre,rest=history.split('admin install-history < "$Z"')
add(pre)
add("""
# Anonymous root listing tests do not execute the listed operations. No worker command runs before effective policy review.
ungranted() {
    local msg rc
    if msg=$(sudo /usr/bin/sudo -n -ll -U "$S" 2>&1); then rc=0; else rc=$?; fi
    printf '%s\\n' "$msg"
    # sudo-rs and sudo.ws express the empty list differently. Unknown output is an operator stop.
    [[ "$rc" == 0 || "$rc" == 1 ]] && [[ "$msg" == *'not allowed to run sudo'* || "$msg" == *'may not run sudo'* || "$msg" == *'not allowed to execute'* ]]
}
ungranted
sudo /usr/bin/test ! -e /etc/sudoers.d/jarvis-phase1b-execute
sudo /usr/bin/test ! -e /etc/jarvis-phase1b2-window/active
sudo /usr/bin/test ! -L /etc/jarvis-phase1b2-window/active
armed=1
admin install-history < "$Z"
""")
before,proof=rest.split('sudo -u "$S" -- /usr/bin/env -i PATH=/usr/bin:/bin')
add(before)
add("""
mark 'History installed; visudo and exact positive policy listing succeeded.'
echo 'Inspect the complete sudo -ll listing above. Require exactly the one history command, the specified run-as user/group, NOSETENV and no inherited grants or unintended I/O recording.'
read -r -p 'Type ONE PRIVATE HISTORY RULE only if verified: ' reply
test "$reply" = 'ONE PRIVATE HISTORY RULE'
ln -s -- "$W" "$P/worker-alias.py"
deny sudo /usr/bin/sudo -n -l -U "$S" -u codex-jarvis -- /usr/bin/python3.14 -IB "$P/worker-alias.py" --history-only
deny sudo /usr/bin/sudo -n -l -U "$S" -u codex-jarvis -- /usr/bin/python3 -IB "$W" --history-only
deny sudo /usr/bin/sudo -n -l -U "$S" -u codex-jarvis -- /usr/bin/true
if msg=$(sudo -u "$S" -- /usr/bin/env -i PATH=/usr/bin:/bin LC_ALL=C /usr/bin/sudo -n -u codex-jarvis PYTHONPATH=/qualification-denied /usr/bin/python3.14 -IB "$W" --history-only </dev/null 2>&1); then
    echo 'Forbidden caller environment accepted'; exit 1
fi
[[ "$msg" == *'environment'* || "$msg" == *'PYTHONPATH'* ]] || { echo 'Could not establish an environment-specific policy denial'; exit 1; }
allows --history-only
echo 'Confirm each failed listing was a policy denial. Parser, authentication, lookup or I/O errors cannot certify command denials.'
read -r -p 'Type DENIALS VERIFIED only if checked: ' reply
test "$reply" = 'DENIALS VERIFIED'
""")
add('sudo -u "$S" -- /usr/bin/env -i PATH=/usr/bin:/bin'+proof)
add("""
mark 'Actual unarmed history diagnostic passed: UID/GID 1002, private groups and non-TTY pipes, zero worker exit.'
# A malformed input must not produce an RPC, identity, account or history reply.
printf '{\\n' | sudo -u "$S" -- /usr/bin/env -i PATH=/usr/bin:/bin /usr/bin/sudo -n -u codex-jarvis -- /usr/bin/python3.14 -IB "$W" --history-only | /usr/bin/python3.14 -IB -c 'import json,sys; d=json.load(sys.stdin); assert set(d)=={"uid","gid","groups","mode","stdin_tty","stdout_tty"} and d["mode"]=="unarmed-history-preflight" and d["uid"]==d["gid"]==1002 and not d["stdin_tty"] and not d["stdout_tty"]'
sudo -u "$S" -- /usr/bin/env -i PATH=/usr/bin:/bin /usr/bin/python3.14 -IB - --host-history <<'DBSESSION'
"""+(t/'db_probe.py').read_text()+'DBSESSION')
add("""
mark 'Malformed frame yielded diagnostic only; two backend history Session children rejected it as RPC and reaped cleanly.'
admin disable-history
sudo /usr/sbin/visudo -c
sudo /usr/bin/test -f /etc/sudoers.d/.jarvis-phase1b-history.disabled
for p in /etc/sudoers.d/jarvis-phase1b-history /etc/sudoers.d/jarvis-phase1b-execute /etc/jarvis-phase1b2-window/active; do
    sudo /usr/bin/test ! -e "$p"; sudo /usr/bin/test ! -L "$p"
done
deny allows
deny allows --history-only
ungranted
for i in $(seq 1 130); do
    if ! pgrep -u codex-jarvis >/dev/null && ! pgrep -u "$S" >/dev/null; then break; fi
    sleep 1
done
if pgrep -u codex-jarvis >/dev/null || pgrep -u "$S" >/dev/null; then exit 1; fi
admin verify-release
armed=0
after_prod=$(production_snapshot) || exit 1
mark "Production observations after: $(printf '%s' "$after_prod" | sha256sum)"
test "$before_prod" = "$after_prod" || { mark 'Production observations differ; investigate before acceptance.'; exit 1; }
mark 'Revoked; retired history rule present, no grants, no worker/stage processes, no active window. Installed release retained.'
echo "Return receipt path: $LOG"
""")
(t/'packet/owner-unarmed.sh').write_text('\n'.join(parts))
