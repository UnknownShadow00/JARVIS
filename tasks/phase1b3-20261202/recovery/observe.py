"""Read-only VM161 checkpoint. No data-file contents, privileged subprocesses or worker launches."""
import csv, datetime, grp, hashlib, io, json, os, pathlib, pwd, re, stat, subprocess, zipfile
from collections import Counter
from pathlib import Path

HERE=Path(__file__).resolve().parent
TASK=HERE.parent
PROJECT=TASK.parents[1]
ZIP=PROJECT/'tasks/phase1b2-20261201/JARVIS-Phase-1B2-Staging-Acceptance.zip'
RULE=Path('/etc/sudoers.d/jarvis-phase1b-history')
WORKER=Path('/opt/jarvis-provider/phase1b')
IMAGE=WORKER.parent/'qualification-1b2'
RECEIPT=TASK/'operator-receipt-npEVT6w3'
ENV={'PATH':'/usr/sbin:/usr/bin:/bin','LC_ALL':'C'}
def sha(data): return hashlib.sha256(data).hexdigest()
def run(*args):
    return subprocess.run(args,capture_output=True,text=True,env=ENV,timeout=30,check=True).stdout
def metadata(path):
    try: s=path.lstat()
    except FileNotFoundError: return 'absent'
    except PermissionError: return 'unreadable'
    return f'{s.st_uid}:{s.st_gid} {stat.S_IMODE(s.st_mode):04o} {stat.filemode(s.st_mode)[0]} links={s.st_nlink}'
def inventory():
    with ZIP.open('rb') as f: assert hashlib.file_digest(f,'sha256').hexdigest()=='0a26d1b0dae276a015f9cef3b7e4aecd49bfae2a839c1afc33c5cdb4640978d8'
    with zipfile.ZipFile(ZIP) as z: rows=list(csv.DictReader(io.StringIO(z.read('INSTALL_INVENTORY.csv').decode())))
    expected={Path(r['absolute_path']):r['sha256'] for r in rows if r['absolute_path'].startswith('/opt/')}
    assert len(expected)==306
    dirs={p for f in expected for p in f.parents if p in (WORKER,IMAGE) or WORKER in p.parents or IMAGE in p.parents}
    for p in (Path('/'),Path('/opt'),WORKER.parent):
        s=p.lstat()
        assert stat.S_ISDIR(s.st_mode) and (s.st_uid,s.st_gid)==(0,0) and not s.st_mode&0o022
    for p in dirs: assert metadata(p).startswith('0:0 0555 d ')
    paths={p for root in (WORKER,IMAGE) for p in root.rglob('*')}|{WORKER,IMAGE}
    assert paths==set(expected)|dirs
    for p,h in expected.items():
        assert metadata(p)=='0:0 0444 - links=1' and sha(p.read_bytes())==h,p.name
    return {'files':len(expected),'directories':len(dirs),'worker_files':sum(WORKER in p.parents for p in expected),'qual_files':sum(IMAGE in p.parents for p in expected),'extra_paths':0}
def pam(entry):
    seen=set(); modules=set(); unknown=[]
    def visit(name):
        if name in seen:return
        seen.add(name)
        for line in (Path('/etc/pam.d')/name).read_text().splitlines():
            line=line.split('#',1)[0].strip()
            if not line:continue
            match=re.fullmatch(r'@include\s+([\w.-]+)',line) or re.match(r'^-?\w+\s+(?:include|substack)\s+([\w.-]+)$',line)
            if match: visit(match[1]);continue
            mod=re.match(r'^-?\w+\s+(?:\[[^\]]+\]|\w+)\s+(pam_\w+\.so)(?:\s|$)',line)
            if mod: modules.add(mod[1])
            else: unknown.append(name)
    visit(entry)
    standard={'pam_'+n+'.so' for n in 'unix deny permit cap env limits umask nologin selinux loginuid keyinit motd mail systemd lastlog'.split()}
    return {'includes':sorted(seen),'modules':sorted(modules),'unknown_modules':sorted(modules-standard),'unclassified_lines':len(unknown)}
def production():
    lines=sorted(run('systemctl','list-units','--all','--type=service','--no-legend','--no-pager','--plain','jarvis*','aurora*').splitlines())
    lines+=sorted(run('docker','ps','-a','--filter','name=jarvis','--filter','name=aurora','--format','{{.Names}} {{.ID}} {{.State}}').splitlines())
    lines+=sorted(' '.join([v[0],v[3]]) for line in run('ss','-H','-lnt','( sport = :8000 or sport = :18080 )').splitlines() if (v:=line.split()))
    listing=run('find',str(PROJECT/'data'),'-xdev','-printf','%P %i %s %m %T@ %C@\n')
    data=sha(('\n'.join(sorted(listing.splitlines()))+'\n').encode())
    lines.append(data+'  -')
    return {'metadata_sha256':data,'snapshot_sha256':sha('\n'.join(lines).encode()),'same_as_operator_baseline':sha('\n'.join(lines).encode())=='b92549b9bf15b9844424259578319adfbed69869a75f4001e376cf680c9615f8'}
def processes():
    drivers=[]; identities=[]; recorders=[]
    for p in Path('/proc').glob('[0-9]*'):
        try:
            uid=p.stat().st_uid
            if uid in (999,1002): identities.append((p.name,uid))
            comm=(p/'comm').read_text().strip()
            if comm in {'tlog-rec','tlog-rec-session','sudoreplay','asciinema','script','sudosh','auditd','systemd-journal-upload','filebeat','fluent-bit','vector'}:recorders.append(comm)
            if comm=='bash' and uid==1000 and any(x.split(b'/')[-1]==b'owner-unarmed.sh' for x in (p/'cmdline').read_bytes().split(b'\0')):drivers.append(p.name)
        except (FileNotFoundError,ProcessLookupError,PermissionError): continue
    return {'original_driver_pids':drivers,'stage_or_worker_pids':identities,'recognized_recorder_processes':sorted(set(recorders))}
def logging():
    files=[Path('/etc/rsyslog.conf'),*sorted(Path('/etc/rsyslog.d').glob('*.conf'))]
    lines=[x.strip() for f in files for x in f.read_text().splitlines() if x.strip() and not x.lstrip().startswith('#')]
    routes=[x for x in lines if re.search(r'omfwd|omrelp|omhttp|omprog|@@?|target\s*=|\|\s*/',x,re.I)]
    return {'rsyslog_files':[f.name for f in files],'forwarding_candidates':len(routes),'include_statements':[x for x in lines if 'include' in x.lower()],'local_auth_route':any('/var/log/auth.log' in x for x in lines),'sudo_conf_active_lines':sum(bool(x.strip()) and not x.lstrip().startswith('#') for x in Path('/etc/sudo.conf').read_text().splitlines()),'services':run('systemctl','list-units','--all','--type=service','--no-legend','--plain','audit*','tlog*','rsyslog*','systemd-journal-upload*','sudo_logsrvd*','sssd*').splitlines()}
def journal():
    since='2026-12-02 19:53:27'
    rows=[json.loads(x).get('MESSAGE','') for x in run('journalctl','--since',since,'_COMM=sudo','--no-pager','-o','json','--output-fields=MESSAGE').splitlines()]
    commands=[s.partition('COMMAND=')[2] for s in rows if 'COMMAND=' in s]
    hist='/opt/jarvis-provider/phase1b/worker.py'
    return {'since_local':since,'sudo_entries':len(rows),'policy_listings_for_worker':sum(hist in c and ' -l ' in c for c in commands),'worker_command_events':sum(hist in c and ' -l ' not in c and ('-IB '+hist) in c for c in commands),'live_action_events':sum(any(w in c.split() for w in ('install-execute','bind-account','authorize-one','await-one','seal-witness')) for c in commands),'revocations':sum('disable-history' in c.split() for c in commands)}
def collect():
    win=Path('/etc/jarvis-phase1b2-window')
    paths=[RULE,RULE.with_name('.jarvis-phase1b-history.disabled'),RULE.with_name('jarvis-phase1b-execute'),RULE.with_name('.jarvis-phase1b-execute.disabled'),win,win/'active',win/'.preparing',win/'.revoked',Path('/etc/jarvis-phase1b2'),Path('/var/lib/jarvis-phase1b2')]
    return {'timestamp':datetime.datetime.now().astimezone().isoformat(),'host':os.uname().nodename,'sudo':run('sudo','-V').splitlines()[0],'receipt_sha256':sha(RECEIPT.read_bytes()),'inventory':inventory(),'paths':{str(p):metadata(p) for p in paths},'identities':{u:{'uid':(x:=pwd.getpwnam(u)).pw_uid,'gid':x.pw_gid,'group':grp.getgrgid(x.pw_gid).gr_name,'groups':os.getgrouplist(u,x.pw_gid),'home':x.pw_dir,'shell':x.pw_shell} for u in ('jarvis-backend-stage','codex-jarvis')},'flags':{k:v for k,v in json.loads((IMAGE/'staging/settings.json').read_bytes()).items() if k in ('execute','reconcile')},'processes':processes(),'production':production(),'sudo_pam':pam('sudo'),'ssh_pam':pam('sshd'),'local_logging':logging(),'journal':journal()}
if __name__=='__main__': print(json.dumps(collect(),indent=2))
