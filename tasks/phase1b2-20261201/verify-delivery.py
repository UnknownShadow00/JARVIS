from pathlib import Path
import ast
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile

base=Path(__file__).resolve().parent
out=base/"final-packet";q=base/"source/qualification/phase1b2"
sys.path.insert(0,str(q))
from offline import cage
os.umask(0o077)
expected={"EXECUTIVE_SUMMARY.md","ARCHITECTURE_AND_RUNTIME.md","WORKER_SECURITY_REVIEW.md",
"SUDO_BOUNDARY_REVIEW.md","STDIO_AND_CREDENTIAL_REVIEW.md","IMPLEMENTATION_CHANGES.md","FILES_CHANGED.csv",
"TEST_RESULTS.md","OFFLINE_END_TO_END_RECEIPT.md","RECOVERY_AND_CANCELLATION_RESULTS.md",
"SUBSCRIPTION_AND_QUOTA_REVIEW.md","OWNER_APPROVALS.md","EXACT_INSTALL_COMMANDS.md","LIVE_CANARY_PLAN.md",
"ROLLBACK_PLAN.md","OPEN_ISSUES.md","SHA256SUMS"}
# Syntax-check every owner and replay command without executing any host operation.
for f in out.glob("*.md"):
    for script in re.findall(r'```bash\n(.*?)\n```',f.read_text(),re.S):
        subprocess.run(["/usr/bin/bash","-n"],input=script.encode(),check=True)
manifest=out/"SHA256SUMS"
names=sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file() and p!=manifest)
assert expected-{"SHA256SUMS"} <= set(names)
assert all(not (out/n).is_symlink() for n in names)
sha=lambda b:hashlib.sha256(b).hexdigest()
manifest.write_text("".join(sha((out/n).read_bytes())+"  "+n+"\n" for n in names))
subprocess.run(["sha256sum","--strict","--check","SHA256SUMS"],cwd=out,stdout=subprocess.DEVNULL,check=True)
target=base/"JARVIS-Phase-1B2-Staging-Acceptance.zip"
tmp=target.with_suffix(".pending")
with zipfile.ZipFile(tmp,"x",zipfile.ZIP_DEFLATED,compresslevel=9) as z:
    for n in [*names,"SHA256SUMS"]:
        info=zipfile.ZipInfo(n,(2026,12,1,0,0,0));info.external_attr=(0o100644<<16);info.compress_type=zipfile.ZIP_DEFLATED
        z.writestr(info,(out/n).read_bytes())
with zipfile.ZipFile(tmp) as z:
    assert z.testzip() is None
    assert len(z.namelist())==len(names)+1 and set(z.namelist())==set(names)|{"SHA256SUMS"}
    pairs=[line.split("  ",1) for line in z.read("SHA256SUMS").decode().splitlines()]
    assert len(pairs)==len(names) and {n for h,n in pairs}==set(names)
    assert all(sha(z.read(n))==h for h,n in pairs)
assert tmp.stat().st_size<=4*1024*1024
# Rehearse installer using the final outer ZIP bytes, including rollback, in a disposable namespace.
cmd=cage()+["--ro-bind",str(tmp),"/input.zip","--ro-bind","/usr/lib/cargo/bin/visudo","/etc/alternatives/visudo",
            "/usr/bin/python3.14","-IB","/pack/tests/install_cage.py"]
receipt=json.loads(subprocess.check_output(cmd,timeout=25))
assert receipt["status"]=="PASS"
subprocess.run(["unzip","-tqq",str(tmp)],check=True)
if target.exists():
    assert sha(target.read_bytes())=="d4c4030c2c2c69a2eebfe196a44630feabefa4841f2fd3207aaddd9fb4ac7002"
tmp.replace(target)
print(json.dumps(dict(zip=str(target),size=target.stat().st_size,sha256=sha(target.read_bytes()),
                     payload_members=len(names),crc_entries=len(names)+1,installer_from_final_zip=receipt["status"])))
