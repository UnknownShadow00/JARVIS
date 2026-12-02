#!/usr/bin/python3.14 -IB
"""Namespace-only stand-in for the uninstalled host sudo grant. Never switch users."""
import json,os,sys
from pathlib import Path
assert Path("/qa-marker").is_dir() and os.getuid()==0 and not Path("/home/codex-jarvis").exists()
assert not Path("/opt/codex-jarvis").exists() and len(Path("/proc/net/route").read_text().splitlines())==1
prefix=["-n","-u","codex-jarvis","--","/usr/bin/python3.14","-IB","/opt/jarvis-provider/phase1b/worker.py"]
args=sys.argv[1:]
assert args==prefix or args==prefix+["--history-only"]
with open("/tmp/peer/launches","a") as f:
    print(json.dumps({"argv":args,"pid":os.getpid()}),file=f)
sys.path.insert(0,"/opt/jarvis-provider/phase1b")
from edge import serve
sys.exit(serve([sys.executable,"-IB","/peer.py","/tmp/peer","normal"],args!=prefix))
