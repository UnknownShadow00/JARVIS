import hashlib
import json
from pathlib import Path
import subprocess

P=Path(__file__).resolve().parents[1]
WT=Path("/mnt/nexus-archive/shared/audits/JARVIS-Phase-1B-t3u227_k/worktree")
src="app/agent/codex/containment/namespace-argv.json"
base=subprocess.check_output(["git","-C",str(WT),"show","92f3e81ed4a94012b3c3c02ffddbaced2d64d37f:"+src])
candidate=(P/"worker/containment/namespace-argv.json").read_bytes()
def env(raw):
    argv=json.loads(raw)
    i=argv.index("--chdir")
    argv[i:i]=["--setenv","RUST_LOG","off"]
    envargs=[]
    for i,token in enumerate(argv):
        if token=="--setenv":envargs.extend(argv[i:i+3])
        elif token=="--clearenv":envargs.append(token)
    cmd=["/usr/bin/bwrap","--unshare-all","--die-with-parent","--cap-drop","ALL","--ro-bind","/usr","/usr",
         "--symlink","usr/lib","/lib","--symlink","usr/lib64","/lib64",*envargs,"/usr/bin/python3.14","-IB",
         "-c","import os;print(os.environ.get('RUST_LOG','UNSET'))"]
    return subprocess.check_output(cmd,text=True,timeout=5).strip()
before,after=env(base),env(candidate)
assert (before,after)==("UNSET","off")
rules={}
for mode in ("execute","history"):
    p=P/"policy"/("jarvis-phase1b-"+mode)
    for program in ("/usr/sbin/visudo","/usr/sbin/visudo.ws"):
        subprocess.run([program,"-cf",p],check=True,stdout=subprocess.DEVNULL)
    parsed=json.loads(subprocess.check_output(["/usr/bin/cvtsudoers.ws","-f","json",p]))
    fixed="/usr/bin/python3.14 -IB /opt/jarvis-provider/phase1b/worker.py"+(" --history-only" if mode=="history" else "")
    spec=dict(runasusers=[dict(username="codex-jarvis")],runasgroups=[dict(usergroup="codex-jarvis")],
              Options=[dict(authenticate=False),dict(setenv=False)],Commands=[dict(command=fixed)])
    assert parsed==dict(User_Specs=[dict(User_List=[dict(username="jarvis-backend-stage")],
                 Host_List=[dict(hostname="nexus-services")],Cmnd_Specs=[spec])])
    rules[mode]=fixed
print(json.dumps(dict(status="PASS",sudoers="sudo-rs and sudo.ws syntax; sudo.ws parsed exact specifications",
                      host_effective_grants_tested=False,rules=rules,RUST_LOG_before=before,RUST_LOG_after=after,
                      base_argv_sha256=hashlib.sha256(base).hexdigest(),candidate_argv_sha256=hashlib.sha256(candidate).hexdigest())))
