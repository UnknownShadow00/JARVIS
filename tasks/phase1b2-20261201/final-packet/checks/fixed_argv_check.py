"""Verify the disposable command stand-in against the actual parsed static rules; no host sudo."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading


def inside():
    assert os.getuid()==0 and Path("/qa-marker").is_dir() and not Path("/home/codex-jarvis").exists()
    assert len(Path("/proc/net/route").read_text().splitlines())==1
    worker="/opt/jarvis-provider/phase1b/worker.py"
    prefix=["-n","-u","codex-jarvis","--","/usr/bin/python3.14","-IB",worker]
    parsed={}
    for mode in ("execute","history"):
        rule="/pack/policy/jarvis-phase1b-"+mode
        subprocess.run(["/usr/sbin/visudo","-cf",rule],stdout=subprocess.DEVNULL,check=True)
        parsed[mode]=json.loads(subprocess.check_output(["/usr/bin/cvtsudoers.ws","-f","json",rule]))["User_Specs"][0]["Cmnd_Specs"][0]
        assert parsed[mode]["Commands"]==[{"command":" ".join(prefix[4:])+(" --history-only" if mode=="history" else "")}]
        assert {"setenv":False} in parsed[mode]["Options"]
    Path("/tmp/alias.py").symlink_to(worker)
    trials={
        "alternate interpreter":prefix[:4]+["/tmp/python","-IB",worker],
        "script alias":prefix[:-1]+["/tmp/alias.py"],
        "alternate script":prefix[:-1]+["/tmp/other.py"],
        "extra argument":prefix+["extra"],
        "shell punctuation":prefix+[";"],
        "environment assignment":prefix[:3]+["PYTHONPATH=/tmp",*prefix[3:]],
        "recovery extra action":prefix+["--history-only","start"],
        "different target":prefix[:2]+["root",*prefix[3:]],
    }
    opcodes=[]
    with socket.socket(socket.AF_UNIX) as server:
        server.bind("/test-transport");server.listen(2);server.settimeout(5)
        def serve():
            for _ in range(2):
                conn,_=server.accept()
                with conn:
                    opcodes.append(conn.recv(1))
                    while conn.recv(1024):pass
        thread=threading.Thread(target=serve);thread.start()
        def run(args):
            return subprocess.run(["/usr/bin/sudo",*args],cwd="/tmp",env={"PATH":"/tmp","PYTHONPATH":"/tmp"},
                                  input=b"",capture_output=True,timeout=3).returncode
        try:
            assert all(run(argv)!=0 for argv in trials.values())
            assert run(prefix)==0 and run(prefix+["--history-only"])==0
        finally:thread.join(6)
    assert opcodes==[b"E",b"H"]
    print(json.dumps(dict(status="PASS",denied=list(trials),accepted=["execute","history"],host_transition=False)))


if __name__=="__main__":
    if sys.argv[1:]==["--inside"]:
        inside()
    else:
        src=Path(sys.argv[1]).resolve()/"qualification/phase1b2"
        sys.path.insert(0,str(src))
        from offline import cage
        subprocess.run(cage()+["--ro-bind",str(Path(__file__).resolve()),"/checks.py",
                       "--ro-bind",str(src/"tests/sudo_transport.py"),"/etc/alternatives/sudo",
                       "--ro-bind","/usr/lib/cargo/bin/visudo","/etc/alternatives/visudo",
                       "/usr/bin/python3.14","-IB","/checks.py","--inside"],check=True,timeout=12)
