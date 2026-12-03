import io, os, subprocess, tarfile, tempfile, zipfile
from pathlib import Path
import sys
os.umask(0o077)
base=Path(__file__).resolve().parent
src=base.parent/'phase1b2-20261201/source/qualification/phase1b2'
sys.path.insert(0,str(src))
from offline import cage
z=next((base.parent/'phase1b2-20261201').glob('*.zip'))
with zipfile.ZipFile(z) as release, tempfile.TemporaryDirectory(dir=base) as tmp:
    with tarfile.open(fileobj=io.BytesIO(release.read('stage.tgz')),mode='r:gz') as tar:
        tar.extractall(tmp,filter='data')
    cmd=cage()+['--ro-bind',tmp,'/opt/jarvis-provider/qualification-1b2','--dir','/var/lib/jarvis-phase1b2','--ro-bind',str(base/'db_probe.py'),'/qa.py','/usr/bin/python3.14','-IB','/qa.py']
    subprocess.run(cmd,check=True,timeout=30)
    subprocess.run(cage()+['--ro-bind',str(z),'/input.zip','--ro-bind',tmp,'/image','/usr/bin/python3.14','-IB','/pack/tests/boundary_cases.py'],check=True,timeout=16)
