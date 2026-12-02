import hashlib,json,re
from pathlib import Path
R=Path(__file__).resolve().parent;m=json.loads((R/'manifest.json').read_text());total=broken=controls=0;groups=[]
for label in ['discovery-1','discovery-2']:
 p=R/'runtime'/label;rows=json.loads((p/'results.json').read_text());events=json.loads((p/'fixture-events.json').read_text());identity=json.loads((p/'identity.json').read_text());clean=json.loads((p/'cleanup.json').read_text());assert len(rows)==len(events)==42
 assert {x['id'] for x in rows}=={x['id'] for x in events};assert identity['wasm_sha256']==m['wasm_sha256']
 b=c=0
 for row in rows:
  expected=(p/(row['case']+'-upstream.body')).read_bytes();assert row['status']==200 and row['sha256']==hashlib.sha256(expected).hexdigest();assert (p/(row['case']+'-'+row['route']+'.body')).read_bytes()==expected
  if row['route']=='bypass':assert row['log']['value'] is None;continue
  calls=row['log']['value']['tool_calls'];assert len(calls)==1 and calls[0]['id']=='tool-1' and calls[0]['function']['name']=='weather';args=calls[0]['function']['arguments']
  if row['case'].startswith('empty-'):
   assert args=='{}{"city":"Beijing"}'
   try:json.loads(args)
   except json.JSONDecodeError:pass
   else:raise AssertionError('expected malformed logged arguments')
   b+=1
  else:assert json.loads(args)==({} if row['case'].startswith('noop-') else {'city':'Beijing'});c+=1
 metrics={}
 for line in (p/'stats.txt').read_text().splitlines():
  if re.search(r'\.(crash|crash_total|rebuild_.*total|worker_fail_open_skip_total):',line):k,v=line.rsplit(':',1);metrics[k]=int(v.strip())
 assert len(metrics)>=6 and not any(metrics.values());assert clean['container_absent'] and clean['thread_stopped'] and all(clean['ports_closed']);assert b==9 and c==12
 total+=42;broken+=b;controls+=c;groups.append({'label':label,'requests':42,'broken_logged_arguments':b,'correct_plugin_controls':c,'metrics':metrics,'cleanup':clean})
d={'requests':total,'broken_logged_arguments':broken,'correct_plugin_controls':controls,'bypass_requests':42,'groups':groups,'all_discovery_assertions_passed':True,'scope':'unmodified upstream, fixed HTTP SSE fixture; no real model, no fix/acceptance claim'};(R/'summary.json').write_text(json.dumps(d,indent=2)+'\n');print('PASS',total,'requests;',broken,'malformed arguments;',controls,'correct plugin controls; all response bytes and cleanup correct')
