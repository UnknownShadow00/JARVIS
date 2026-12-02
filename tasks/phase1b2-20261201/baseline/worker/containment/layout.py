import hashlib, json, stat
from pathlib import Path
def build_layout(packet, base, repo, custody):
    argv=json.loads(packet.read('namespace-argv.json'))
    pins=json.loads(packet.read('binary-pins.json'))
    binary=Path('/opt/codex-jarvis/0.171.0/bin/codex')
    st=binary.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid!=0 or st.st_mode&0o222:
        raise SystemExit('untrusted runtime')
    with binary.open('rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=pins[0][2]:raise SystemExit('runtime pin')
    ca=Path('/etc/ssl/certs/ca-certificates.crt')
    if not ca.is_file() or ca.stat().st_uid!=0 or ca.stat().st_mode&0o022:raise SystemExit('CA trust metadata')
    for item in ['candidate.toml','model-catalog.json']:
        (base/item).write_bytes(packet.read(item))
    if hashlib.sha256((base/'model-catalog.json').read_bytes()).hexdigest()!='a75ad4d48bcfb7984205b547f0f9a71ac16a72b041da39e055b3e02ab95c1047':raise SystemExit('catalog pin')
    i=argv.index('/fixture')
    argv[i-1:i+1]=['--ro-bind',str(repo),'/fixture']
    i=argv.index('--chdir')
    argv[i:i]=['--bind',str(custody),'/home/lab/codex','--ro-bind',str(base/'gate'),'/transport/gate','--ro-bind',str(ca),str(ca),'--ro-bind',str(base/'candidate.toml'),'/home/lab/codex/config.toml','--ro-bind',str(base/'model-catalog.json'),'/policy/model-catalog.json']
    return argv,binary,ca
