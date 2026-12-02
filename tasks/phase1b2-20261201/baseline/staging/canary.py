"""Attended CLI for one enrolled staging store. Invocation without a mode is local-only."""
from datetime import datetime,timedelta,timezone
import json
import os
from pathlib import Path
import pwd
import stat
import sys
import time
import uuid

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent/"src"),str(HERE.parent/"deps")]
from app.agent.authority import Authority, AuthorityError
from app.agent.enrollment import OfflineEnrollment, EMPTY_HEAD, policy
from app.agent.ledger import LedgerGuard
from app.agent.recovery import OperatorPermits
from app.agent.recovery_decisions import RecoveryRegistry
from app.agent.runtime import SERVICE_ACTOR
from app.agent.codex.backend import Backend, status, FINAL
from app.agent.codex.session import Session, LAUNCH
from app.agent.codex.worker import trusted_release

ROOT=Path("/etc/jarvis-phase1b1")
STATE=Path("/var/lib/jarvis-phase1b1")
CFG=json.loads((HERE/"settings.json").read_bytes())


def need(ok,reason):
    if not ok:
        raise ValueError(reason)


def output(**fields):
    print(json.dumps(fields,sort_keys=True),flush=True)


def exclusive(path,value):
    with path.open("x") as f:
        json.dump(value,f);f.flush();os.fsync(f.fileno())


def trust(name):
    p=ROOT/name;st=p.lstat()
    need(stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_gid==os.getgid() and
         st.st_nlink==1 and stat.S_IMODE(st.st_mode)==0o440 and st.st_size<=32768,"custody")
    return p.read_bytes()


def times():
    n=datetime.now(timezone.utc)
    return (n-timedelta(seconds=1)).isoformat(), (n+timedelta(seconds=235)).isoformat()


def enroll(ledger_key,recovery_key):
    # Only creates empty, explicitly disposable state. Any partial initialization blocks reuse.
    need(not any(STATE.iterdir()),"nonempty_campaign")
    uid=lambda:str(uuid.uuid4())
    for name in ("custody","anchors","registry-data","registry-custody"):
        (STATE/name).mkdir(mode=0o700)
    store=uid()
    g=LedgerGuard(STATE/"anchors",ledger_key,store,initialize=True,rollover=True,epoch_capacity=64,recovery=True)
    start,end=times()
    r=dict(format="jarvis-empty-store-reservation-v1",enrollment_id=uid(),store_id=store,key_id=g.key_id,
           destination=str(STATE/"new-store"),custody=str(STATE/"custody"),checkpoints=str(g.directory),
           trust_id=uid(),policy=policy(g),initial_checkpoint=EMPTY_HEAD,issued_at=start,expires_at=end,disposable_only=True)
    permits=OperatorPermits(recovery_key)
    service=OfflineEnrollment(g,STATE/"custody",r,permits)
    grant=permits.issue(request_id=r["enrollment_id"],principal="staging-enroller",scope=SERVICE_ACTOR.scope,
                        command="enroll_authority",payload=service.payload,checkpoint=EMPTY_HEAD,issued_at=start,expires_at=end)
    g.acquire(STATE/"new-store/state.sqlite")
    try: witness=service.enroll(SERVICE_ACTOR,grant,disposable=True)["witness"]
    finally:g.close()
    g=LedgerGuard(STATE/"anchors",ledger_key,store,rollover=True,epoch_capacity=64,recovery=True)
    a=Authority(STATE/"new-store/state.sqlite",ledger=g,enrollment_context=witness)
    try:
        start,end=times();ref=g.trust_reference(valid_from=start,expires_at=end);g.trust_context=ref
        config=dict(format="jarvis-recovery-registry-v1",registry_id=uid(),store_id=store,key_id=g.key_id,
                    database=str(STATE/"registry-data/registry.sqlite"),custody=str(STATE/"registry-custody"),
                    checkpoints=str(g.directory),initial_reference=ref,capacity=64,disposable_only=True)
        anchor=dict(registry_id=config["registry_id"],sequence=0,event_sha256="0"*64,witness=dict(renewal_id=None,checkpoint=ref))
        reg=RecoveryRegistry(g,config,anchor,permits);rid=uid()
        grant=permits.issue(request_id=rid,principal="staging-registry-owner",scope=SERVICE_ACTOR.scope,
                            command="recovery_initialize",payload=config,checkpoint=g.history()[0],issued_at=start,expires_at=end)
        reg.apply(SERVICE_ACTOR,rid,"initialize",config,grant,initialize=True)
        return dict(enrollment=witness,config=config,trust=ref,reference=reg.inspect()["reference"])
    finally:a.close()


def open_store(ledger_key,recovery_key,profile):
    cfg=profile["config"]
    need(cfg["database"]==str(STATE/"registry-data/registry.sqlite") and cfg["custody"]==str(STATE/"registry-custody")
         and cfg["checkpoints"]==str(STATE/"anchors"),"wrong_store")
    g=LedgerGuard(STATE/"anchors",ledger_key,cfg["store_id"],rollover=True,epoch_capacity=64,recovery=True,
                  trust_context=profile["trust"])
    reg=RecoveryRegistry(g,cfg,profile["reference"],OperatorPermits(recovery_key))
    return Authority(STATE/"new-store/state.sqlite",ledger=g,enrollment_context=profile["enrollment"],recovery_registry=reg)


def show(row):
    output(state=row["state"],thread_id=row["thread_id"],turn_id=row["turn_id"],progress=row["progress"],
           usage=row["usage"],reason=row["reason"],evidence=row["evidence"],
           expected_answer=row.get("result","")== "17" if row["state"]=="COMPLETED" else None)


def main(mode):
    os.umask(0o077)
    need(CFG["execute"] is CFG["reconcile"] is False and CFG["daily_budget"]==CFG["concurrency"]==1, "default_flags")
    if mode=="settings":
        output(execute=False,reconcile=False,budget=1,concurrency=1);return
    need(mode in {"enroll","await-one","lookup","history"},"invalid_mode")
    service=pwd.getpwnam("jarvis-backend-stage")
    need(os.getuid()==os.geteuid()==service.pw_uid and os.getgid()==service.pw_gid
         and service.pw_uid not in (0,1000,1002) and set(os.getgroups())<={service.pw_gid},"service_identity")
    st=STATE.lstat()
    need(stat.S_ISDIR(st.st_mode) and st.st_uid==os.getuid() and stat.S_IMODE(st.st_mode)==0o700,"state_identity")
    os.chdir(STATE)
    ledger_key,recovery_key=trust("ledger.key"),trust("recovery.key")
    if mode=="enroll":
        exclusive(STATE/"witness.request",enroll(ledger_key,recovery_key))
        output(enrolled=True);return
    a=open_store(ledger_key,recovery_key,json.loads(trust("witness.json")))
    backend=None
    try:
        key,tag=trust("identity.key"),trust("account.tag").decode()
        rid,goal=CFG["request_id"],CFG["goal"]
        backend=Backend(a,SERVICE_ACTOR,OperatorPermits(trust("permit.key")),CFG["principal"],key,tag,
                        execute=mode=="await-one",reconcile=mode=="history",daily_budget=1,concurrency=1,
                        timeout=CFG["timeout"],pause_seconds=CFG["pause_seconds"])
        if mode=="await-one":
            need(not a.receipt(SERVICE_ACTOR,rid) and not (ROOT/"one.permit").exists(),"existing_campaign")
            need(trusted_release(),"release_unavailable")
            exclusive(STATE/"one.challenge",dict(binding=backend.binding(rid,goal),checkpoint=a._ledger.history()[0]))
            output(awaiting_owner=True,request_id=rid)
            end=time.monotonic()+95
            while not (ROOT/"one.permit").exists() and time.monotonic()<end:
                time.sleep(.15)
            grant=json.loads(trust("one.permit"))
            receipt=backend.submit(SERVICE_ACTOR,rid,goal,grant)
            need(not receipt["replayed"],"duplicate")
            end=time.monotonic()+75;prev=None
            while time.monotonic()<end:
                row=status(a,SERVICE_ACTOR,rid)
                signature=(row["state"],dict(row["progress"]))
                if signature!=prev:show(row);prev=signature
                if row["state"] in FINAL|{"UNKNOWN"}:
                    need(row["state"]=="COMPLETED" and row["evidence"]=="provider_history" and row["result"]=="17"
                         and row["thread_id"] and row["turn_id"] and row["progress"].get("item/agentMessage/delta",0)>0,
                         "canary_incomplete")
                    return
                time.sleep(.15)
            raise ValueError("deadline")
        if mode=="history":
            row=status(a,SERVICE_ACTOR,rid)
            if row["state"] in FINAL:
                # Backend.recover returns an already terminal row locally. Explicitly verify the original cursor.
                need(row["state"]=="COMPLETED" and row["thread_id"] and row["turn_id"] and trusted_release(),"no_verified_pair")
                need(a.recovery_decision_status().get("verified"),"registry")
                with a._transaction():
                    backend._check_pause()
                    stored=a._get("codex_run_v1",rid,SERVICE_ACTOR.scope)
                    need(stored["account_binding"]==tag and stored["store"]==a._ledger.store_id
                         and stored["provider"]=="codex" and stored["principal"]==CFG["principal"],"run_binding")
                    for field in ("thread","turn"):
                        reverse=a._get("codex_"+field+"_v1",row[field+"_id"],SERVICE_ACTOR.scope)
                        need(reverse["request_id"]==rid,"reverse_identity")
                s=Session((*LAUNCH,"--history-only"),key,tag,20)
                try:
                    s.open();s.thread,s.turn=row["thread_id"],row["turn_id"]
                    verified=s.history(row["observed"])
                    need(verified["state"]=="COMPLETED" and verified["result"]==row["result"]=="17","history_mismatch")
                    output(history_confirmed=True,thread_id=s.thread,turn_id=s.turn)
                finally:s.wire.close()
            else:
                row=backend.recover(SERVICE_ACTOR,rid)
                show(row)
                need(row["state"]=="COMPLETED" and row["result"]=="17","unresolved")
        else:show(status(a,SERVICE_ACTOR,rid))
    finally:
        if backend:backend.close()
        a.close()


if __name__=="__main__":
    try:main(sys.argv[1] if len(sys.argv)==2 else "settings")
    except Exception:
        sys.exit("Qualification blocked or incomplete. Preserve the original request and use local lookup.")
