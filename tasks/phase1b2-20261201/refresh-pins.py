from pathlib import Path
import hashlib,ast,json
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
p=Path('qualification/phase1b2/release_admin.py');s=p.read_text();a=s.index('PIN = ');b=s.index('MODES = ',a);pins=ast.literal_eval(s[a+6:b].strip())
for k in pins:
 path=Path('app/agent/codex')/k[7:] if k.startswith('worker/') else p.parent/k
 pins[k]=sha(path)
p.write_text(s[:a]+'PIN = '+json.dumps(pins,sort_keys=True,indent=4)+'\n'+s[b:])
p=Path('scripts/required_tests.json');j=json.loads(p.read_bytes());old=sha(p)
for suite in j['suites'].values():
 for name in suite['sources']:
  if name.startswith('app/agent/codex/'):suite['sources'][name]=sha(Path(name))
p.write_text(json.dumps(j,indent=2)+'\n')
q=Path('scripts/required_test_inventory.py');q.write_text(q.read_text().replace(old,sha(p)))
