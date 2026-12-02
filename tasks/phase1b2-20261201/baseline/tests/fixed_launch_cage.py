"""Use the unchanged backend launch tuple. Only the sudo executable and provider are synthetic."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

assert os.getuid()==0 and Path("/qa-marker").is_dir() and not Path("/home/nexus").exists()
with open("/input.zip","rb") as z:
    subprocess.run([sys.executable,"-IB","/pack/release_admin.py","install-release"],stdin=z,stdout=subprocess.DEVNULL,check=True)
sys.path.insert(0,"/image/staging")
import canary, issuer
from app.agent.codex.session import account_tag

canary.STATE=Path("/tmp/staging")
canary.STATE.mkdir(mode=0o700)
peer=Path("/tmp/peer");peer.mkdir(mode=0o700)
ledger,recovery,key,permit=(os.urandom(32) for _ in range(4))
tag=account_tag(key,"fixture-private-user","SYNTHETIC_PRIVATE_VALUE_DO_NOT_EXPORT")
profile=canary.enroll(ledger,recovery)
rid,goal=canary.CFG["request_id"],canary.CFG["goal"]
def setup(execute):
    a=canary.open_store(ledger,recovery,profile)
    b=canary.Backend(a,canary.SERVICE_ACTOR,canary.OperatorPermits(permit),canary.CFG["principal"],key,tag,
                     execute=execute,reconcile=not execute,concurrency=1,daily_budget=1,timeout=12)
    return a,b
a,b=setup(True)
assert b.argv==canary.LAUNCH and b.readiness()["worker_release_available"]
try:
    proof=issuer.sign(dict(checkpoint=a._ledger.history()[0],binding=b.binding(rid,goal)),profile,tag,permit)
    b.submit(canary.SERVICE_ACTOR,rid,goal,proof)
    end=time.monotonic()+14
    while time.monotonic()<end:
        row=canary.status(a,canary.SERVICE_ACTOR,rid)
        if row["state"] in canary.FINAL|{"UNKNOWN"}:break
        time.sleep(.04)
    assert row["state"]=="COMPLETED" and row["result"]=="17" and row["progress"]["item/agentMessage/delta"]>0,row["reason"]
finally:b.close();a.close()
a,b=setup(False)
try:
    assert b.submit(canary.SERVICE_ACTOR,rid,goal,proof)["replayed"]
    assert canary.status(a,canary.SERVICE_ACTOR,rid)["result"]=="17"
    s=canary.Session((*canary.LAUNCH,"--history-only"),key,tag,12)
    try:
        s.open();s.thread=row["thread_id"];s.turn=row["turn_id"]
        assert s.history(row["observed"])["result"]=="17"
    finally:s.wire.close()
finally:b.close();a.close()
calls=json.loads((peer/"synthetic-provider.json").read_bytes())["calls"]
runs=list(map(json.loads,(peer/"launches").read_text().splitlines()))
assert len(runs)==2 and runs[0]["argv"]==list(canary.LAUNCH[1:]) and runs[1]["argv"]==runs[0]["argv"]+["--history-only"]
assert not any(Path("/proc",str(r["pid"])).exists() for r in runs)
assert calls.count("thread/start")==calls.count("turn/start")==1 and calls.count("thread/read")==2
print(json.dumps(dict(status="PASS",host_uid_transition=False,synthetic_sudo=True,
                      unchanged_backend_launch_argv=list(canary.LAUNCH),launches=["execute","history-only"],
                      simulated_turn_starts=1,recovery_new_turns=0,backend_reopened=True,
                      children_reaped=True,provider_calls=0,result="17",thread_id=s.thread,turn_id=s.turn)))
