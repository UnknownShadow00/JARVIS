"""Exercise the pinned inner layout with a synthetic /bin/codex. No upstream gate is started."""
import ast
import contextlib
import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import sys
import tempfile
import time

PACK = Path(__file__).resolve().parents[1]
WT = Path("/mnt/nexus-archive/shared/audits/JARVIS-Phase-1B-t3u227_k/worktree")
sys.path.insert(0, str(WT))
from app.agent.codex import worker
from app.agent.codex.containment.layout import build_layout
from app.agent.codex.containment.origin_gate import ORIGINS, connect_authority, AuthorityDenied
from app.agent.codex.session import Session, account_tag
from app.agent.codex.policy import Stop

class Packet:
    def read(self, name):
        return (PACK/"worker/containment"/name).read_bytes()


def inner_source(history):
    # Extract only the installed start expression. Confirm exact equality to the expression we exercise.
    tree = ast.parse((PACK/"worker/worker.py").read_bytes())
    call = next(x for x in ast.walk(tree) if isinstance(x, ast.Call) and ast.unparse(x.func) == "inner.write_bytes")
    expression = compile(ast.Expression(call.args[0]), "pinned-worker-expression", "eval")
    from types import SimpleNamespace
    return eval(expression, {"packet":Packet(), "Path":Path, "__file__":str(PACK/"worker/worker.py"),
                             "sys":SimpleNamespace(argv=["worker.py"]+(["--history-only"] if history else []))})


def make_argv(base, fixture_store, mode, history=False):
    # All writable paths are private, newly created synthetic data.
    base.mkdir()
    repo = base/"fixture"
    repo.mkdir()
    gate = socket.socket(socket.AF_UNIX)
    gate.bind(str(base/"gate"))
    gate.close()  # inert socket, no relay process or route
    args, binary, ca = build_layout(Packet(), base, repo, fixture_store)
    assert hashlib.sha256(ca.read_bytes()).hexdigest() == (PACK/"worker/ca.sha256").read_text().strip()
    fake = base/"codex"
    fake.write_text("""#!/bin/python
import json, os, pathlib, runpy, sys
p=pathlib.Path
assert sys.argv[1:] == ['app-server','--listen','stdio://']
assert os.getuid()==os.getgid()==65534 and os.getcwd()=='/fixture'
status=p('/proc/self/status').read_text()
assert 'CapEff:\\t0000000000000000' in status and 'NoNewPrivs:\\t1' in status
assert len(p('/proc/net/route').read_text().splitlines())==1
assert not any(p(x).exists() for x in ('/home/nexus','/home/codex-jarvis','/mnt/nexus-archive','/var/run/docker.sock','/bin/sh'))
assert not any(x.startswith('OPENAI_') for x in os.environ)
assert os.environ.get('RUST_LOG')=='off'
assert not (p('/home/lab/codex/skills')/'SYNTHETIC-MARKER').exists()
assert not (p('/home/lab/codex/log')/'SYNTHETIC-MARKER').exists()
try: (p('/fixture')/'should-be-read-only').touch()
except OSError: pass
else: raise SystemExit(97)
sys.argv=['/peer.py','/home/lab/codex',MODE]
runpy.run_path('/peer.py',run_name='__main__')
""".replace("MODE",repr(mode)))
    fake.chmod(0o500)
    args[args.index("/bin/codex")-1] = str(fake)
    (base/"app.py").write_bytes(inner_source(history))
    (base/"empty").mkdir()
    worker.mask_skills(args, base/"empty")
    i = args.index("--chdir")
    args[i:i] = ["--ro-bind",str(base/"app.py"),"/worker.py","--tmpfs","/home/lab/codex/log",
                 "--setenv","RUST_LOG","off","--ro-bind",str(WT/"qualification/phase1b/peer.py"),"/peer.py"]
    args[-1] = "/worker.py"
    return args


def main():
    assert os.getuid() != 0
    checks=[]
    with tempfile.TemporaryDirectory(prefix="jarvis-b1-layout-") as tmp:
        base=Path(tmp); custody=base/"custody";custody.mkdir()
        for name in ("skills","log"):
            (custody/name).mkdir()
            (custody/name/"SYNTHETIC-MARKER").touch()
        key=b"fixture-comparison-key"*2
        tag=account_tag(key,"fixture-private-user","SYNTHETIC_PRIVATE_VALUE_DO_NOT_EXPORT")
        def session(name, mode, history=False):
            return Session(make_argv(base/name,custody,mode,history),key,tag,12)
        def shutdown(s):
            pid=s.wire.child.pid
            s.wire.close()
            assert s.wire.child.poll() is not None
            try: os.killpg(pid,0)
            except ProcessLookupError: return
            raise AssertionError("remaining process group")
        s=session("first","normal")
        try:
            s.open();tid=s.start_thread();uid=s.start_turn("Return 17.",lambda:None)
            while not s.observed:s.poll()
            assert s.history(s.observed)["result"]=="17"
            checks += ["stdio completion","progress"] if s.progress.get("item/agentMessage/delta") else []
            assert len(checks)==2
        finally: shutdown(s)
        s=session("recover","normal",True)
        try:
            s.open();s.thread=tid;s.turn=uid
            assert s.history(None)["result"]=="17"
            checks.append("fresh history-only worker matched original IDs")
            try:s.start_thread()
            except Stop:pass
            else:raise AssertionError("history-only admitted a start")
            checks.append("history-only refuses start")
        finally: shutdown(s)
        s=session("cancel","hold")
        try:
            s.open();s.start_thread();s.start_turn("Synthetic waiting task.",lambda:None)
            s.interrupt()
            while not s.observed:s.poll()
            assert s.history(s.observed)["state"]=="CANCELLED"
            checks.append("cancellation verified from history")
        finally:shutdown(s)
        calls=json.loads((custody/"synthetic-provider.json").read_bytes())["calls"]
        assert calls.count("turn/start")==2 and calls.count("turn/interrupt")==1
        assert all((custody/n/"SYNTHETIC-MARKER").exists() for n in ("skills","log"))
        for origin in sorted(ORIGINS|{b"denied.invalid:443"}):
            with contextlib.ExitStack() as stack:
                a,b=socket.socketpair();stack.enter_context(a);stack.enter_context(b)
                a.sendall(b"CONNECT "+origin+b" HTTP/1.1\r\nHost: "+origin+b"\r\n\r\n")
                if origin in ORIGINS: assert connect_authority(b)==origin[:-4]
                else:
                    try:connect_authority(b)
                    except AuthorityDenied:pass
                    else:raise AssertionError("unexpected CONNECT authority")
        checks += ["RUST_LOG=off observed in the child","inner uid/gid 65534, zero caps and no-new-privs","no default route or upstream gate",
                   "read-only fixture, masked skills/log, no host project or auth mounts","two-origin parser",
                   "children reaped, process groups gone","two synthetic turns, zero recovery resubmissions"]
    print(json.dumps({"status":"PASS","checks":checks,"synthetic_turns":2,"provider_calls":0,
                      "host_sudo_or_worker_account_used":False}))

if __name__=="__main__":
    main()
