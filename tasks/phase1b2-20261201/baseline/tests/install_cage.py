"""Runs only as namespace root in the disposable test tree created by rehearsal."""
from pathlib import Path
import hashlib, os, shutil, subprocess, sys
assert os.getuid() == 0 and Path('/qa-marker').is_dir() and not Path('/home/nexus').exists()
os.umask(0o022)
Path('/etc/passwd').write_text('root:x:0:0::/root:/bin/sh\njarvis-backend-stage:x:1200:1200::/none:/usr/sbin/nologin\ncodex-jarvis:x:1002:1002::/none:/bin/bash\n')
Path('/etc/group').write_text('root:x:0:\njarvis-backend-stage:x:1200:\ncodex-jarvis:x:1002:\n')
Path('/etc/sudoers').write_text('root ALL=(ALL:ALL) ALL\n@includedir /etc/sudoers.d\n')
Path('/etc/sudoers').chmod(0o440)
Path('/etc/sudoers.d').mkdir()
cmd=['/usr/bin/python3.14','-IB','/pack/release_admin.py']
def run(action,success=True):
    with open('/input.zip','rb') as z:
        p=subprocess.run(cmd+[action],stdin=z,capture_output=True,timeout=12)
    if (p.returncode==0)!=success:
        sys.stderr.buffer.write(p.stderr);raise RuntimeError(action)
run('install-release')
run('verify-release')
run('install-release',False)
run('install-history')
assert not Path('/etc/sudoers.d/jarvis-phase1b-execute').exists()
run('install-execute')
run('retire-release',False)
run('disable-execute')
assert Path('/etc/sudoers.d/jarvis-phase1b-history').is_file()
run('disable-history')
p=Path('/opt/jarvis-provider/phase1b/edge.py');data=p.read_bytes()
p.chmod(0o644);p.write_bytes(data+b'\n');p.chmod(0o444)
run('verify-release',False)
p.chmod(0o644);p.write_bytes(data);p.chmod(0o444)
run('retire-release')
assert not Path('/opt/jarvis-provider/phase1b').exists()
print('{"status":"PASS","kernel_scope":"single-ID user namespace","relocation":"disabled entries retained","checks":["root ownership and hashes","no overwrite","history-only installation","separate execution rule","refuse retirement while rules enabled","independent revocation","modified byte refusal","restore and retire"]}')
