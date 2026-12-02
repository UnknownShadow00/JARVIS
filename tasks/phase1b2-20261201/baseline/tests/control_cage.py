"""Exercise packaged canary enrollment, key separation and permit verification entirely in tmpfs."""
import copy
import json
import os
from pathlib import Path
import sys

assert os.getuid()==0 and len(Path("/proc/net/route").read_text().splitlines())==1
assert not Path("/home/codex-jarvis").exists() and not Path("/opt/jarvis-provider").exists()
sys.path.insert(0,"/image/staging")
import canary
import issuer

checks=[]
def refused(fn):
    try: fn()
    except (ValueError,FileExistsError,canary.AuthorityError):return
    raise AssertionError("expected refusal")

canary.STATE=Path("/tmp/disposable")
canary.STATE.mkdir(mode=0o700)
ledger_key,recovery_key,permit_key,key=(os.urandom(32) for _ in range(4))
profile=canary.enroll(ledger_key,recovery_key)
checks.append("new disposable authority enrolled")
refused(lambda:canary.enroll(ledger_key,recovery_key))
checks.append("existing enrollment preserved")
a=canary.open_store(ledger_key,recovery_key,profile)
try:
    tag="f"*64;cfg=canary.CFG;actor=canary.SERVICE_ACTOR
    backend=canary.Backend(a,actor,canary.OperatorPermits(permit_key),cfg["principal"],key,tag)
    try:
        assert not backend.readiness()["execution_enabled"] and not backend.readiness()["reconciliation_enabled"]
        assert a.recovery_decision_status()["verified"];checks.append("opened enrolled store and verified registry")
        challenge=dict(binding=backend.binding(cfg["request_id"],cfg["goal"]),checkpoint=a._ledger.history()[0])
        signed=issuer.sign(challenge,profile,tag,permit_key)
        auth=backend.permits.verify(signed,actor,cfg["request_id"],"codex_text_v1",challenge["binding"])
        assert auth["principal"]==cfg["principal"] and auth["checkpoint"]==a._ledger.history()[0]
        checks.append("independent owner signature verified by pinned OperatorPermits")
        refused(lambda:backend.submit(actor,cfg["request_id"],cfg["goal"],signed))
        assert not a.receipt(actor,cfg["request_id"]);checks.append("disabled submit leaves zero admissions")
        for field,value in (("store","different"),("request_id","different"),("scope","different"),
                            ("digest","0"*64),("worker_uid",0),("provider","other"),("account_binding","0"*64)):
            other=copy.deepcopy(challenge);other["binding"][field]=value
            refused(lambda:issuer.sign(other,profile,tag,permit_key))
        checks.append("seven altered approval bindings refused")
        issuer.ROOT=Path("/tmp/operator");issuer.ROOT.mkdir(mode=0o700)
        issuer.write("one.permit",issuer.encode(signed),0)
        refused(lambda:issuer.write("one.permit",b"replacement",0))
        assert json.loads((issuer.ROOT/"one.permit").read_bytes())==signed
        checks.append("duplicate permit cannot replace original")
    finally:backend.close()
finally:a.close()
print(json.dumps(dict(status="PASS",provider_calls=0,checks=checks)))
