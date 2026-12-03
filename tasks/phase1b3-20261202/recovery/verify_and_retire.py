"""Run as nexus. The only policy change this program supports is disable-history."""
import csv, datetime, hashlib, io, ipaddress, json, os, re, signal, subprocess, sys, tempfile, zipfile
from pathlib import Path

HERE=Path(__file__).resolve().parent
S='jarvis-backend-stage'
U='codex-jarvis'
W='/opt/jarvis-provider/phase1b/worker.py'
RULE=Path('/etc/sudoers.d/jarvis-phase1b-history')
OLD=RULE.with_name('.jarvis-phase1b-history.disabled')
EXEC=RULE.with_name('jarvis-phase1b-execute')
WINDOW=Path('/etc/jarvis-phase1b2-window/active')
ADMIN='/run/jarvis-phase1b2-review/release_admin.py'
RH='be180df388f1cd6f5ef353dd70e52b77d98ff435ca3b1aeac828f81d5ac92332'
AH='8cd60e8b02d9427c52aaae781043bd6a71f965b18fe12389108c75353b2d4549'
VECTOR=['/usr/bin/python3.14','-IB',W,'--history-only']
BASE=['/usr/bin/sudo','-n']
AS_STAGE=[*BASE,'-u',S,'--','/usr/bin/env','-i','PATH=/usr/bin:/bin','LC_ALL=C']
INNER=[*BASE,'-u',U,'--']
ENV={'PATH':'/usr/sbin:/usr/bin:/bin','LC_ALL':'C','HOME':'/home/nexus'}
def call(args,data=None):
    return subprocess.run(args,input=data or '',capture_output=True,text=True,env=ENV,cwd='/',timeout=20)
def root(*args): return call([*BASE,'--',*map(str,args)])
def good(p): return p.returncode==0
def exact_listing(output):
    lines=[s.strip() for s in output.splitlines() if s.strip()]
    if len(lines)!=7 or lines[:4]!=[f'User {S} may run the following commands on nexus-services:','Sudoers entry:',f'RunAsUsers: {U}',f'RunAsGroups: {U}']:return False
    return lines[4].startswith('Options: ') and set(lines[4][9:].split(', ')) in ({'!authenticate'},{'!authenticate','!setenv'}) and lines[5:]==['Commands:',' '.join(VECTOR)]
def explicit_denial(p):
    msg=(p.stdout+p.stderr).strip().lower()
    return p.returncode==1 and (not msg or 'not allowed to execute' in msg or 'not allowed to run sudo' in msg or 'may not run sudo' in msg)
def no_grants(p):
    return p.returncode in (0,1) and (p.stdout+p.stderr).strip()==f'User {S} is not allowed to run sudo on nexus-services.'
def matches(path,digest,mode):
    meta=root('/usr/bin/stat','-c','%u:%g:%a:%h:%F',path)
    content=root('/usr/bin/sha256sum','--',path) if good(meta) and meta.stdout.strip()==f'0:0:{mode}:1:regular file' else None
    return content is not None and good(content) and content.stdout.split()[0]==digest
def acl(*extra,who=U):
    return root('/usr/bin/sudo','-n','-l','-U',S,'-u',who,'--',*extra)
def record(name,state,detail=''):
    row=dict(time=datetime.datetime.now().astimezone().isoformat(),check=name,status=state,detail=detail)
    print(name,state,detail,flush=True)
    with LOG.open('a') as f: f.write(json.dumps(row)+'\n');f.flush();os.fsync(f.fileno())
def gate(name,value):
    record(name,'PASS' if value else 'FAIL')
    if not value:raise ValueError(name)
def known_absent(p):
    try:p.lstat()
    except FileNotFoundError:return True
    return False
def policy_recording():
    parsed=root('/usr/bin/cvtsudoers.ws','-f','json','/etc/sudoers')
    obj=json.loads(parsed.stdout) if good(parsed) else {}
    keys=set()
    def walk(v):
        if isinstance(v,dict):
            for k,a in v.items():
                if k in {'log_input','log_output','iolog_dir','log_servers','log_subcmds','log_stdin','log_stdout','log_stderr','log_ttyin','log_ttyout'} and a is not False: keys.add(k)
                walk(a)
        if isinstance(v,list):
            for a in v:walk(a)
    walk(obj)
    covered='User_Specs' in obj and S in json.dumps(obj) and known_absent(Path('/etc/sudoers-rs'))
    record('sudo policy content-recording directives','PASS' if covered and not keys else 'UNVERIFIED','No positive directive found in parsed includes' if covered and not keys else 'Protected parse incomplete or scoped recording directives found: '+','.join(sorted(keys)))
    conn=os.environ.get('SSH_CONNECTION','').split()
    if len(conn)==4:
        try:
            peer=str(ipaddress.ip_address(conn[0])); local=str(ipaddress.ip_address(conn[2]))
            criteria=f'user=nexus,addr={peer},host={peer},laddr={local},lport={int(conn[3])}'
            config=root('/usr/sbin/sshd','-T','-C',criteria)
            force=good(config) and 'forcecommand none' in config.stdout.splitlines()
            record('sshd ForceCommand for numeric peer context','PASS' if force else 'UNVERIFIED')
        except ValueError:record('sshd peer context','UNVERIFIED')
    else:record('sshd peer context','UNVERIFIED','No SSH transport tuple supplied.')
    record('external terminal or remote content capture','UNVERIFIED','A guest configuration inspection cannot certify an upstream recorder.')
def terminal_recording():
    chain=[]
    p=os.getpid()
    while p>0 and p not in {a for a,_ in chain}:
        try:
            d=Path('/proc')/str(p)
            name=(d/'comm').read_text().strip()
            chain.append((p,name))
            p=int(re.search(r'^PPid:\s*(\d+)$',(d/'status').read_text(),re.M)[1])
        except (OSError,TypeError):break
    found=set(name for _,name in chain)&{'script','tlog-rec','tlog-rec-session','asciinema','sudosh'}
    record('recognized recording ancestor','FAIL' if found else 'PASS','Detected '+','.join(sorted(found)) if found else 'None among '+','.join(name for _,name in chain))
    # An ssh client/hypervisor can still record outside this process ancestry.
def support_intact():
    path=HERE.parents[1]/'phase1b2-20261201/JARVIS-Phase-1B2-Staging-Acceptance.zip'
    if hashlib.sha256(path.read_bytes()).hexdigest()!='0a26d1b0dae276a015f9cef3b7e4aecd49bfae2a839c1afc33c5cdb4640978d8':return False
    base=Path('/opt/jarvis-provider/qualification-1b2')
    with zipfile.ZipFile(path) as z:
        expected={Path(r['absolute_path']):r['sha256'] for r in csv.DictReader(io.StringIO(z.read('INSTALL_INVENTORY.csv').decode())) if r['absolute_path'].startswith(str(base)+'/')}
    dirs={p for f in expected for p in f.parents if p==base or base in p.parents}
    return len(expected)==290 and {base,*base.rglob('*')}==dirs|set(expected) and all((p.lstat().st_uid,p.lstat().st_gid,p.lstat().st_mode)==(0,0,0o40555) for p in dirs) and all((p.lstat().st_uid,p.lstat().st_gid,p.lstat().st_mode,p.lstat().st_nlink)==(0,0,0o100444,1) and hashlib.sha256(p.read_bytes()).hexdigest()==digest for p,digest in expected.items())
def diagnose():
    gate('qualification image integrity',support_intact())
    gate('installed worker verification',good(root('/usr/bin/python3.14','-IB',ADMIN,'verify-release')))
    gate('execution grant and active window absent',known_absent(EXEC) and known_absent(WINDOW))
    listing=root('/usr/bin/sudo','-n','-ll','-U',S)
    gate('single effective history rule',good(listing) and exact_listing(listing.stdout) and good(acl(*VECTOR)))
    for name,vec,who in [('no mode',VECTOR[:-1],U),('extra argument',VECTOR+['extra'],U),('punctuation',VECTOR[:-1]+[';'],U),('alternate script',[VECTOR[0],'-IB','/tmp/worker.py','--history-only'],U),('alternate interpreter',['/usr/bin/python3',*VECTOR[1:]],U),('root target',VECTOR,'root'),('unrelated executable',['/usr/bin/true'],U)]:
        gate('policy denial '+name, explicit_denial(acl(*vec,who=who)))
    gate('positive listing after denials',good(acl(*VECTOR)))
    for name,flag,path in [('worker home','-x','/home/codex-jarvis'),('operator signer','-r','/etc/jarvis-phase1b2/permit.key'),('worker code','-w',W),('project state','-r','/opt/apps/IT TRAINING PROJECT CODE/projects/JARVIS/data/agent_tasks.json'),('Docker socket','-w','/run/docker.sock')]:
        gate('stage denied '+name,good(call([*AS_STAGE,'/usr/bin/test','!',flag,path])))
    gate('window still absent',known_absent(WINDOW))
    env=call([*AS_STAGE,*BASE,'-u',U,'PYTHONPATH=/qualification-denied',*VECTOR])
    gate('restricted environment denied',env.returncode==1 and ('environment' in env.stderr.lower() or 'PYTHONPATH' in env.stderr))
    result=call([*AS_STAGE,*INNER,*VECTOR])
    expected={'mode':'unarmed-history-preflight','uid':1002,'gid':1002,'groups':None,'stdin_tty':False,'stdout_tty':False}
    d=json.loads(result.stdout) if good(result) else {}
    groups=d.get('groups')
    gate('real UID/GID and pipe diagnostic',isinstance(groups,list) and set(groups)<={1002} and d==dict(expected,groups=groups))
    # Use installed backend transport, read exactly one local initialization response.
    code="""import os,sys,time
sys.path.insert(0,'/opt/jarvis-provider/qualification-1b2/staging')
import canary
from app.agent.codex.session import INIT,LAUNCH,Session
from app.agent.codex.policy import Stop
s=Session((*LAUNCH,'--history-only'),bytes(32),'0'*64,5)
try:
    try: s.rpc('initialize',INIT)
    except Stop as e: assert e.reason=='unexpected_rpc_id'
    else: raise AssertionError('unexpected RPC reply')
    assert not s.turn_written and s.thread is s.turn is None
    deadline=time.monotonic()+4
    while not os.waitid(os.P_PID,s.wire.child.pid,os.WEXITED|os.WNOHANG|os.WNOWAIT):
        assert time.monotonic()<deadline
        time.sleep(.02)
finally: s.wire.close()
assert s.wire.child.returncode==0
"""
    gate('installed backend rejected diagnostic and reaped child',good(call([*AS_STAGE,'/usr/bin/python3.14','-IB','-'],code)))
def main():
    global LOG
    if sys.argv[1:]!=['--verify-and-retire'] or os.getuid()!=1000 or os.uname().nodename!='nexus-services':return 2
    os.umask(0o077)
    with tempfile.NamedTemporaryFile(dir=HERE,prefix='admin-receipt-',suffix='.jsonl',delete=False) as f: LOG=Path(f.name)
    print('Receipt:',LOG,flush=True)
    if subprocess.run(['/usr/bin/sudo','-v'],env=ENV).returncode:return 1
    for sig in (signal.SIGHUP,signal.SIGINT,signal.SIGTERM):
        signal.signal(sig,lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    try:
        # No user-owned code is run as root.
        gate('protected helper pin',good(root('/usr/bin/test','-d','/run/jarvis-phase1b2-review')) and root('/usr/bin/stat','-c','%u:%g:%a:%F',Path(ADMIN).parent).stdout.strip()=='0:0:700:directory' and matches(ADMIN,AH,'400'))
        if not known_absent(RULE):
            gate('history rule bytes and mode',matches(RULE,RH,'440') and known_absent(OLD))
            try:
                gate('host syntax',good(root('/usr/sbin/visudo','-c')))
                policy_recording()
                terminal_recording()
                diagnose()
            finally:
                # The owner authorizes only this named rule retirement. Never retry it.
                retired=root('/usr/bin/python3.14','-IB',ADMIN,'disable-history')
                gate('reviewed retirement command',good(retired))
        else:
            record('active history rule','PASS','Already absent; no mutation attempted.')
            policy_recording();terminal_recording()
    except (Exception,KeyboardInterrupt) as exc:
        record('qualification interrupted','UNVERIFIED',str(exc) if type(exc) is ValueError else type(exc).__name__)
    try:
        gate('active grants absent, retirement verified',known_absent(EXEC) and known_absent(RULE) and matches(OLD,RH,'440'))
        gate('syntax after retirement',good(root('/usr/sbin/visudo','-c')))
        gate('zero effective stage grants',no_grants(root('/usr/bin/sudo','-n','-ll','-U',S)))
        gate('both modes denied after retirement',all(explicit_denial(acl(*v)) for v in [VECTOR,VECTOR[:-1]]))
        gate('no remaining workers, services or live window',all(call(['/usr/bin/pgrep','-u',u]).returncode==1 for u in (S,U)) and known_absent(WINDOW))
    except (Exception,KeyboardInterrupt):
        record('URGENT: revocation or shutdown unverified','FAIL');return 1
    return int(any(json.loads(x)['status']=='FAIL' or json.loads(x)['check']=='qualification interrupted' for x in LOG.read_text().splitlines()))
if __name__=='__main__':sys.exit(main())
