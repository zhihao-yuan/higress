import hashlib,json,re,collections
from pathlib import Path
R=Path(__file__).resolve().parent;m=json.loads((R/'manifest.json').read_text());total=broken=explicit=bypass=0;groups=[]
for label in ['discovery-1','discovery-2']:
 p=R/'runtime'/label;rows=json.loads((p/'results.json').read_text());events=json.loads((p/'fixture-events.json').read_text());identity=json.loads((p/'identity.json').read_text());clean=json.loads((p/'cleanup.json').read_text());assert len(rows)==len(events)==27;assert {x['id'] for x in rows}=={x['id'] for x in events};assert identity['wasm_sha256']==m['wasm_sha256'] and identity['source']==m['source_revision'];counts=collections.Counter((x['case'],x['mode']) for x in rows);assert len(counts)==9 and set(counts.values())=={3}
 b=e=n=0
 for row in rows:
  assert row['status']==200;actual=row['upstream'];assert actual==next(v for v in events if v['id']==row['id']);assert row['request']['messages']==actual['body']['messages']
  if row['mode']=='bypass':assert actual['provider'] is None and actual['body']==row['request'];n+=1
  elif row['case']=='explicit':assert actual['provider']=='acme' and actual['body']['model']==('acme/basic' if row['mode']=='keep' else 'basic');e+=1
  else:assert actual['provider'] is None and actual['body']['model']==('acme/coder' if row['case']=='auto-rule' else 'acme/basic');b+=1
 metrics={}
 for line in (p/'stats.txt').read_text().splitlines():
  if re.search(r'\.(crash|crash_total|rebuild_.*total|worker_fail_open_skip_total):',line):k,v=line.rsplit(':',1);metrics[k]=int(v)
 assert len(metrics)>=6 and not any(metrics.values());assert clean['container_absent'] and clean['thread_stopped'] and all(clean['ports_closed']);assert (b,e,n)==(12,6,9)
 total+=27;broken+=b;explicit+=e;bypass+=n;groups.append({'label':label,'requests':27,'auto_missing_provider':b,'explicit_controls':e,'bypass':n,'metrics':metrics,'cleanup':clean})
d={'requests':total,'auto_missing_provider':broken,'explicit_controls':explicit,'bypass_controls':bypass,'groups':groups,'all_discovery_assertions_passed':True,'scope':'fixed HTTP echo, no real model/provider service, no production fix'};(R/'summary.json').write_text(json.dumps(d,indent=2)+'\n');print('PASS',total,'requests;',broken,'automatic header omissions;',explicit,'explicit controls;',bypass,'bypass; hashes/counters/cleanup correct')
