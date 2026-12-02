"""Privileged, one-shot staging owner utility. Standard library only, no provider access."""
from datetime import datetime, timedelta, timezone
import getpass
import grp
import fcntl
import tempfile
import hashlib
import hmac
import json
import os
from pathlib import Path
import pwd
import re
import stat
import sys
import uuid

ROOT = Path("/etc/jarvis-phase1b1")
STATE = Path("/var/lib/jarvis-phase1b1")
STAGE = "jarvis-backend-stage"
CFG = json.loads(Path(__file__).with_name("settings.json").read_bytes())
HEX = re.compile(r"[0-9a-f]{64}")


def need(ok):
    if not ok:
        raise ValueError("owner_gate_refused")


def encode(value):
    return (json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode("ascii")


def write(name, data, group):
    path = ROOT/name
    fd=os.open(ROOT,os.O_DIRECTORY)
    pending=None
    try:
        fcntl.flock(fd,fcntl.LOCK_EX)
        need(not os.path.lexists(path))
        with tempfile.NamedTemporaryFile(dir=ROOT,prefix=".pending-",delete=False) as f:
            pending=Path(f.name)
            f.write(data);f.flush()
            os.fchown(f.fileno(),0,group);os.fchmod(f.fileno(),0o440)
            os.fsync(f.fileno())
        pending.rename(path)
        pending=None
        os.fsync(fd)
    finally:
        if pending is not None:pending.unlink()
        os.close(fd)


def artifact():
    raw = sys.stdin.buffer.read(32769)
    need(len(raw)<=32768)
    return json.loads(raw)


def sign(challenge,witness,tag,key):
    bind = challenge["binding"]
    expected = dict(operation="codex_text_v1",request_id=CFG["request_id"],scope="local-service",
                    store=witness["config"]["store_id"],generation=bind["generation"],model="gpt-6.2-sol",
                    provider="codex",worker_uid=1002,account_binding=tag,
                    digest=hashlib.sha256(CFG["goal"].encode()).hexdigest())
    need(bind==expected and type(bind["generation"]) is int and bind["generation"]>0)
    head=challenge["checkpoint"]
    need(type(head) is dict and type(head.get("sequence")) is int and head["sequence"]>0 and HEX.fullmatch(head["sha256"]))
    now=datetime.now(timezone.utc)
    body=dict(request_id=CFG["request_id"],scope="local-service",principal=CFG["principal"],command="codex_text_v1",
              checkpoint=head,payload_hash=hashlib.sha256(encode(bind)).hexdigest(),
              issued_at=now.isoformat(),expires_at=(now+timedelta(seconds=90)).isoformat())
    return {"body":body,"hmac_sha256":hmac.new(key,encode(body),hashlib.sha256).hexdigest()}


def main(action):
    os.umask(0o077)
    need(os.getuid()==os.geteuid()==0 and os.getegid()==0)
    stage=pwd.getpwnam(STAGE)
    need(stage.pw_uid not in (0,1000,1002) and stage.pw_shell.endswith("/nologin")
         and set(os.getgrouplist(STAGE,stage.pw_gid))=={stage.pw_gid})
    group=grp.getgrgid(stage.pw_gid)
    need(group.gr_name==STAGE and set(group.gr_mem)<={STAGE}
         and all(u.pw_name==STAGE for u in pwd.getpwall() if u.pw_gid==stage.pw_gid))
    if action == "prepare-custody":
        need(not os.path.lexists(ROOT) and not os.path.lexists(STATE))
        ROOT.mkdir(mode=0o700)
        os.chown(ROOT,0,stage.pw_gid); ROOT.chmod(0o750)
        for name in ("ledger","recovery","permit","identity"):
            write(name+".key",os.urandom(32),stage.pw_gid)
        STATE.mkdir(mode=0o700)
        os.chown(STATE,stage.pw_uid,stage.pw_gid)
        return
    st=ROOT.lstat()
    need(stat.S_ISDIR(st.st_mode) and st.st_uid==0 and st.st_gid==stage.pw_gid and stat.S_IMODE(st.st_mode)==0o750)
    if action == "bind-account":
        with open("/dev/tty","w") as tty:
            owner=getpass.getpass("Verified app-server userId: ",stream=tty)
            workspace=getpass.getpass("Verified quota accountId: ",stream=tty)
        need(all(s and s==s.strip() and len(s)<=512 for s in (owner,workspace)))
        tag=hmac.new((ROOT/"identity.key").read_bytes(),json.dumps([owner,workspace],separators=(",",":")).encode(),
                     hashlib.sha256).hexdigest()
        write("account.tag",tag.encode(),stage.pw_gid)
        return
    if action == "seal-witness":
        profile=artifact()
        need(set(profile)=={"enrollment","trust","config","reference"})
        cfg=profile["config"]
        need(cfg["database"]==str(STATE/"registry-data/registry.sqlite") and cfg["custody"]==str(STATE/"registry-custody")
             and cfg["checkpoints"]==str(STATE/"anchors") and cfg["disposable_only"] is True)
        uuid.UUID(cfg["store_id"])
        write("witness.json",encode(profile),stage.pw_gid)
        return
    need(action=="authorize-one")
    challenge=artifact()
    permit=sign(challenge,json.loads((ROOT/"witness.json").read_bytes()),(ROOT/"account.tag").read_text(),
                (ROOT/"permit.key").read_bytes())
    with open("/dev/tty","w") as tty:
        tty.write("Authorize ONE subscription turn for '"+CFG["goal"]+"' on request "+CFG["request_id"]+
                  "? Type AUTHORIZE ONE and press Enter.\n")
        tty.flush()
        with open("/dev/tty") as response:
            need(response.readline(40).strip()=="AUTHORIZE ONE")
    write("one.permit",encode(permit),stage.pw_gid)


if __name__=="__main__":
    try:
        main(sys.argv[1])
        print("Staging custody action recorded.")
    except Exception:
        sys.exit("Staging custody action blocked. Inspect existing custody without displaying private data.")
