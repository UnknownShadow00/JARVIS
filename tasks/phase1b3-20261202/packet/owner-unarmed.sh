#!/usr/bin/bash
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/bin LC_ALL=C
test "$(id -un)" = nexus
test -t 0 && test -t 1 || { echo 'Use a private interactive Nexus terminal.' >&2; exit 1; }
D='/opt/apps/IT TRAINING PROJECT CODE/projects/JARVIS/tasks/phase1b3-20261202'
LOG=$(mktemp "$D/operator-receipt-XXXXXXXX")
mark() { printf '%s %s\n' "$(date -Is)" "$1" | tee -a "$LOG"; }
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
from pathlib import Path, PurePosixPath
import ast, csv, grp, hashlib, io, json, os, pwd, shutil, socket, stat, tarfile, zipfile

zpath = Path('/opt/apps/IT TRAINING PROJECT CODE/projects/JARVIS/tasks/phase1b2-20261201/JARVIS-Phase-1B2-Staging-Acceptance.zip')
digest = lambda data: hashlib.sha256(data).hexdigest()
assert digest(zpath.read_bytes()) == '0a26d1b0dae276a015f9cef3b7e4aecd49bfae2a839c1afc33c5cdb4640978d8'
with zipfile.ZipFile(zpath) as z:
    files = z.namelist()
    pairs = [l.split('  ', 1) for l in z.read('SHA256SUMS').decode().splitlines()]
    assert len(files) == len(set(files)) == len(pairs)+1 == 54 and z.testzip() is None
    assert {k for h,k in pairs} == set(files)-{'SHA256SUMS'}
    for h,k in pairs:
        assert not PurePosixPath(k).is_absolute() and '..' not in PurePosixPath(k).parts and digest(z.read(k)) == h
    rows = list(csv.DictReader(io.StringIO(z.read('INSTALL_INVENTORY.csv').decode())))
    inventory = {r['absolute_path']:r['sha256'] for r in rows}
    assert len(rows) == len(inventory) == 308
    expected = {}
    ast_root = ast.parse(z.read('release_admin.py'))
    pin, = [ast.literal_eval(a.value) for a in ast_root.body if isinstance(a, ast.Assign) and any(isinstance(n,ast.Name) and n.id=='PIN' for n in a.targets)]
    for name,h in pin.items():
        assert digest(z.read(name)) == h
        prefix,sub = name.split('/',1)
        expected[{'worker':'/opt/jarvis-provider/phase1b/', 'policy':'/etc/sudoers.d/'}[prefix]+sub] = h
    with tarfile.open(fileobj=io.BytesIO(z.read('stage.tgz')),mode='r:gz') as image:
        seen=set()
        for m in image:
            p=PurePosixPath(m.name)
            assert m.isfile() and not p.is_absolute() and '..' not in p.parts and str(p)==m.name and p not in seen
            seen.add(p)
            expected['/opt/jarvis-provider/qualification-1b2/'+m.name] = digest(image.extractfile(m).read())
        cfg=json.load(image.extractfile('staging/settings.json'))
        assert cfg['execute'] is cfg['reconcile'] is False
    assert expected == inventory
    assert all(r['owner']==r['group']=='root' and r['mode']==('0440' if r['absolute_path'].startswith('/etc/') else '0444') for r in rows)
    def trusted(path, directory=False):
        for parent in list(reversed(path.parents))+[path]:
            s=parent.lstat()
            assert s.st_uid==s.st_gid==0 and not s.st_mode & 0o022, parent
            assert (stat.S_ISDIR(s.st_mode) if directory or parent!=path else stat.S_ISREG(s.st_mode)),parent
    for name,size,h in json.loads(z.read('worker/containment/binary-pins.json')):
        p=Path('/opt/codex-jarvis/0.171.0/bin')/name
        trusted(p)
        with p.open('rb') as f: assert p.stat().st_size==size and hashlib.file_digest(f,'sha256').hexdigest()==h
    ca=Path('/etc/ssl/certs/ca-certificates.crt')
    trusted(ca)
    assert digest(ca.read_bytes()) == z.read('worker/ca.sha256').decode().split()[0]
assert socket.gethostname().split('.')[0]=='nexus-services'
w=pwd.getpwnam('codex-jarvis')
assert w.pw_uid==w.pw_gid==1002 and w.pw_dir=='/home/codex-jarvis' and os.getgrouplist(w.pw_name,1002)==[1002]
assert grp.getgrgid(1002).gr_name==w.pw_name
for fn in (pwd.getpwnam,grp.getgrnam):
    try: fn('jarvis-backend-stage')
    except KeyError: pass
    else: raise SystemExit('Existing staging principal. Stop and reconcile.')
for base in ('/opt','/run','/var/lib','/etc/sudoers.d'):
    trusted(Path(base),True)
trusted(Path('/usr/bin/python3.14'))
paths=['/opt/jarvis-provider','/etc/jarvis-phase1b2','/etc/jarvis-phase1b2-window','/run/jarvis-phase1b2-review','/var/lib/jarvis-phase1b2']
paths+= [str(p) for p in Path('/etc/sudoers.d').iterdir() if 'jarvis-phase1b' in p.name]
for path in paths:
    try: os.lstat(path)
    except FileNotFoundError: pass
    else: raise SystemExit('Conflicting path: '+path)
for path in Path('/proc').glob('[0-9]*'):
    try: uid=path.stat().st_uid
    except FileNotFoundError: continue
    assert uid!=1002, 'Worker busy'
for root in ('/opt','/run','/tmp'):
    assert shutil.disk_usage(root).free > 64*1024*1024
print('Release verified: 54 ZIP CRCs, 53 manifest hashes, 308 inventory rows, 3 native binary pins, CA pin. Host preflight passed for visible paths.')
PREFLIGHT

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

production_snapshot() {
    /usr/bin/systemctl list-units --all --type=service --no-legend --no-pager --plain 'jarvis*' 'aurora*' | sort || return 1
    /usr/bin/docker ps -a --filter name=jarvis --filter name=aurora --format '{{.Names}} {{.ID}} {{.State}}' | sort || return 1
    /usr/bin/ss -H -lnt '( sport = :8000 or sport = :18080 )' | awk '{print $1,$4}' | sort || return 1
    /usr/bin/find '/opt/apps/IT TRAINING PROJECT CODE/projects/JARVIS/data' -xdev -printf '%P %i %s %m %T@ %C@\n' | sort | /usr/bin/sha256sum
}
before_prod=$(production_snapshot) || exit 1
mark "Production observations before: $(printf '%s' "$before_prod" | sha256sum)"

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

mark 'A passed: verified directory owners/modes and all 306 installed file digests against inventory.'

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

sudo -u "$S" -- /usr/bin/test ! -x '/opt/apps/IT TRAINING PROJECT CODE/projects'
sudo -u "$S" -- /usr/bin/test ! -w "$W"
sudo /usr/bin/test -f /etc/jarvis-phase1b2/permit.key
test "$(getent passwd "$S" | cut -d: -f6-7)" = '/var/lib/jarvis-phase1b2:/usr/sbin/nologin'
mark "B passed: stage UID=$(id -u "$S") GID=$(id -g "$S"); custody and negative access checks passed."
cd /
sudo -u "$S" -- /usr/bin/env -i PATH=/usr/bin:/bin /usr/bin/python3.14 -IB - <<'DBONLY'
import os
from pathlib import Path
import sys
import tempfile

image=Path('/opt/jarvis-provider/qualification-1b2')
sys.path.insert(0,str(image/'staging'))
import canary
from app.agent.codex.policy import Stop
from app.agent.codex.session import INIT, LAUNCH, Session

os.umask(0o077)
parent=canary.STATE
with tempfile.TemporaryDirectory(dir=parent, prefix='offline-qualification-') as scratch:
    canary.STATE=Path(scratch)
    keys=(os.urandom(32),os.urandom(32))
    profile=canary.enroll(*keys)
    for _ in range(2):
        authority=canary.open_store(*keys,profile)
        try:
            head=authority._ledger.history()[0]
            assert authority.receipt(canary.SERVICE_ACTOR,canary.CFG['request_id']) is None
            assert authority._ledger.history()[0]==head
        finally:
            authority.close()
    print('Disposable database reopened; two local lookups returned no receipt.')
if sys.argv[1:]==['--host-history']:
    import pwd
    assert os.getuid()==os.geteuid()==pwd.getpwnam('jarvis-backend-stage').pw_uid
    assert LAUNCH[-1]=='/opt/jarvis-provider/phase1b/worker.py'
    for _ in range(2):
        s=Session((*LAUNCH,'--history-only'),os.urandom(32),'0'*64,8)
        try:
            try: s.rpc('initialize',INIT)
            except Stop as exc: assert exc.reason=='unexpected_rpc_id', exc.reason
            else: raise SystemExit('Worker returned an RPC result while unarmed')
            assert not s.turn_written and s.turn is s.thread is None
            # Allow a naturally exiting monitor to finish before wire.close signals its group.
            import time
            deadline=time.monotonic()+5
            while not os.waitid(os.P_PID,s.wire.child.pid,os.WEXITED|os.WNOHANG|os.WNOWAIT):
                assert time.monotonic()<deadline
                time.sleep(.02)
        finally: s.wire.close()
        assert s.wire.child.returncode==0
    print('Two installed backend Session children returned an unarmed diagnostic, rejected as RPC; both exited zero.')
DBONLY

mark 'Installed image and disposable database lookup/reopen passed.'

cd /
allows() { sudo /usr/bin/sudo -n -l -U "$S" -u codex-jarvis -- /usr/bin/python3.14 -IB "$W" "$@"; }
deny() { if "$@"; then echo "Unexpected permission" >&2; return 1; fi; }

# Anonymous root listing tests do not execute the listed operations. No worker command runs before effective policy review.
ungranted() {
    local msg rc
    if msg=$(sudo /usr/bin/sudo -n -ll -U "$S" 2>&1); then rc=0; else rc=$?; fi
    printf '%s\n' "$msg"
    # sudo-rs and sudo.ws express the empty list differently. Unknown output is an operator stop.
    [[ "$rc" == 0 || "$rc" == 1 ]] && [[ "$msg" == *'not allowed to run sudo'* || "$msg" == *'may not run sudo'* || "$msg" == *'not allowed to execute'* ]]
}
ungranted
sudo /usr/bin/test ! -e /etc/sudoers.d/jarvis-phase1b-execute
sudo /usr/bin/test ! -e /etc/jarvis-phase1b2-window/active
sudo /usr/bin/test ! -L /etc/jarvis-phase1b2-window/active
armed=1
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

sudo -u "$S" -- /usr/bin/env -i PATH=/usr/bin:/bin /usr/bin/sudo -n -u codex-jarvis -- /usr/bin/python3.14 -IB "$W" --history-only </dev/null | /usr/bin/python3.14 -IB -c 'import json,sys; d=json.load(sys.stdin); assert d["mode"]=="unarmed-history-preflight" and d["uid"]==d["gid"]==1002 and set(d["groups"])<={1002} and d["stdin_tty"] is d["stdout_tty"] is False; print("UID 1002 unarmed stdio verified")'

mark 'Actual unarmed history diagnostic passed: UID/GID 1002, private groups and non-TTY pipes, zero worker exit.'
# A malformed input must not produce an RPC, identity, account or history reply.
printf '{\n' | sudo -u "$S" -- /usr/bin/env -i PATH=/usr/bin:/bin /usr/bin/sudo -n -u codex-jarvis -- /usr/bin/python3.14 -IB "$W" --history-only | /usr/bin/python3.14 -IB -c 'import json,sys; d=json.load(sys.stdin); assert set(d)=={"uid","gid","groups","mode","stdin_tty","stdout_tty"} and d["mode"]=="unarmed-history-preflight" and d["uid"]==d["gid"]==1002 and not d["stdin_tty"] and not d["stdout_tty"]'
sudo -u "$S" -- /usr/bin/env -i PATH=/usr/bin:/bin /usr/bin/python3.14 -IB - --host-history <<'DBSESSION'
import os
from pathlib import Path
import sys
import tempfile

image=Path('/opt/jarvis-provider/qualification-1b2')
sys.path.insert(0,str(image/'staging'))
import canary
from app.agent.codex.policy import Stop
from app.agent.codex.session import INIT, LAUNCH, Session

os.umask(0o077)
parent=canary.STATE
with tempfile.TemporaryDirectory(dir=parent, prefix='offline-qualification-') as scratch:
    canary.STATE=Path(scratch)
    keys=(os.urandom(32),os.urandom(32))
    profile=canary.enroll(*keys)
    for _ in range(2):
        authority=canary.open_store(*keys,profile)
        try:
            head=authority._ledger.history()[0]
            assert authority.receipt(canary.SERVICE_ACTOR,canary.CFG['request_id']) is None
            assert authority._ledger.history()[0]==head
        finally:
            authority.close()
    print('Disposable database reopened; two local lookups returned no receipt.')
if sys.argv[1:]==['--host-history']:
    import pwd
    assert os.getuid()==os.geteuid()==pwd.getpwnam('jarvis-backend-stage').pw_uid
    assert LAUNCH[-1]=='/opt/jarvis-provider/phase1b/worker.py'
    for _ in range(2):
        s=Session((*LAUNCH,'--history-only'),os.urandom(32),'0'*64,8)
        try:
            try: s.rpc('initialize',INIT)
            except Stop as exc: assert exc.reason=='unexpected_rpc_id', exc.reason
            else: raise SystemExit('Worker returned an RPC result while unarmed')
            assert not s.turn_written and s.turn is s.thread is None
            # Allow a naturally exiting monitor to finish before wire.close signals its group.
            import time
            deadline=time.monotonic()+5
            while not os.waitid(os.P_PID,s.wire.child.pid,os.WEXITED|os.WNOHANG|os.WNOWAIT):
                assert time.monotonic()<deadline
                time.sleep(.02)
        finally: s.wire.close()
        assert s.wire.child.returncode==0
    print('Two installed backend Session children returned an unarmed diagnostic, rejected as RPC; both exited zero.')
DBSESSION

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
