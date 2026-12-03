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
