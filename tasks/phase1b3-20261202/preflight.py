from pathlib import Path, PurePosixPath
import ast, csv, grp, hashlib, io, json, os, pwd, shutil, socket, stat, tarfile, zipfile

zpath = Path('/opt/apps/IT TRAINING PROJECT CODE/projects/JARVIS/tasks/phase1b2-20261201/JARVIS-Phase-1B2-Staging-Acceptance.zip')
digest = lambda data: hashlib.sha256(data).hexdigest()
assert digest(zpath.read_bytes()) == '0a26d1b0dae276a015f9cef3b7e4aecd49bfae2a839c1afc33c5cdb4640978d8'
with zipfile.ZipFile(zpath) as z:
    files = z.namelist()
    pairs = [l.split('  ', 1) for l in z.read('SHA256SUMS').decode().splitlines()]
    assert len(files) == len(set(files)) == len(pairs)+1 == 54 and z.testzip() is None
    assert {k for h,k in pairs} == set(files)-{'SHA256SUMS'}
    for h,k in pairs:
        assert not PurePosixPath(k).is_absolute() and '..' not in PurePosixPath(k).parts and digest(z.read(k)) == h
    rows = list(csv.DictReader(io.StringIO(z.read('INSTALL_INVENTORY.csv').decode())))
    inventory = {r['absolute_path']:r['sha256'] for r in rows}
    assert len(rows) == len(inventory) == 308
    expected = {}
    ast_root = ast.parse(z.read('release_admin.py'))
    pin, = [ast.literal_eval(a.value) for a in ast_root.body if isinstance(a, ast.Assign) and any(isinstance(n,ast.Name) and n.id=='PIN' for n in a.targets)]
    for name,h in pin.items():
        assert digest(z.read(name)) == h
        prefix,sub = name.split('/',1)
        expected[{'worker':'/opt/jarvis-provider/phase1b/', 'policy':'/etc/sudoers.d/'}[prefix]+sub] = h
    with tarfile.open(fileobj=io.BytesIO(z.read('stage.tgz')),mode='r:gz') as image:
        seen=set()
        for m in image:
            p=PurePosixPath(m.name)
            assert m.isfile() and not p.is_absolute() and '..' not in p.parts and str(p)==m.name and p not in seen
            seen.add(p)
            expected['/opt/jarvis-provider/qualification-1b2/'+m.name] = digest(image.extractfile(m).read())
        cfg=json.load(image.extractfile('staging/settings.json'))
        assert cfg['execute'] is cfg['reconcile'] is False
    assert expected == inventory
    assert all(r['owner']==r['group']=='root' and r['mode']==('0440' if r['absolute_path'].startswith('/etc/') else '0444') for r in rows)
    def trusted(path, directory=False):
        for parent in list(reversed(path.parents))+[path]:
            s=parent.lstat()
            assert s.st_uid==s.st_gid==0 and not s.st_mode & 0o022, parent
            assert (stat.S_ISDIR(s.st_mode) if directory or parent!=path else stat.S_ISREG(s.st_mode)),parent
    for name,size,h in json.loads(z.read('worker/containment/binary-pins.json')):
        p=Path('/opt/codex-jarvis/0.171.0/bin')/name
        trusted(p)
        with p.open('rb') as f: assert p.stat().st_size==size and hashlib.file_digest(f,'sha256').hexdigest()==h
    ca=Path('/etc/ssl/certs/ca-certificates.crt')
    trusted(ca)
    assert digest(ca.read_bytes()) == z.read('worker/ca.sha256').decode().split()[0]
assert socket.gethostname().split('.')[0]=='nexus-services'
w=pwd.getpwnam('codex-jarvis')
assert w.pw_uid==w.pw_gid==1002 and w.pw_dir=='/home/codex-jarvis' and os.getgrouplist(w.pw_name,1002)==[1002]
assert grp.getgrgid(1002).gr_name==w.pw_name
for fn in (pwd.getpwnam,grp.getgrnam):
    try: fn('jarvis-backend-stage')
    except KeyError: pass
    else: raise SystemExit('Existing staging principal. Stop and reconcile.')
for base in ('/opt','/run','/var/lib','/etc/sudoers.d'):
    trusted(Path(base),True)
trusted(Path('/usr/bin/python3.14'))
paths=['/opt/jarvis-provider','/etc/jarvis-phase1b2','/etc/jarvis-phase1b2-window','/run/jarvis-phase1b2-review','/var/lib/jarvis-phase1b2']
paths+= [str(p) for p in Path('/etc/sudoers.d').iterdir() if 'jarvis-phase1b' in p.name]
for path in paths:
    try: os.lstat(path)
    except FileNotFoundError: pass
    else: raise SystemExit('Conflicting path: '+path)
for path in Path('/proc').glob('[0-9]*'):
    try: uid=path.stat().st_uid
    except FileNotFoundError: continue
    assert uid!=1002, 'Worker busy'
for root in ('/opt','/run','/tmp'):
    assert shutil.disk_usage(root).free > 64*1024*1024
print('Release verified: 54 ZIP CRCs, 53 manifest hashes, 308 inventory rows, 3 native binary pins, CA pin. Host preflight passed for visible paths.')
