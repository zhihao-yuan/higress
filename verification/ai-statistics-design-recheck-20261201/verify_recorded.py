import collections, hashlib, json, re, statistics
from pathlib import Path
R=Path(__file__).resolve().parent
# Runtime records can live next to this script or in runtime-check while collecting.
RT=R if (R/'runtime').exists() else R/'runtime-check'
manifest=json.loads((RT/'manifest.json').read_text()); groups=[]
for variant in ['baseline','fixed']:
 p=RT/'runtime'/('approved-recheck-'+variant);rows=json.loads((p/'results.json').read_text());events=json.loads((p/'fixture-events.json').read_text());identity=json.loads((p/'identity.json').read_text());cleanup=json.loads((p/'cleanup.json').read_text())
 assert len(rows)==len(events)==36
 assert len({x['id'] for x in rows})==36 and {x['id'] for x in rows}=={x['id'] for x in events}
 assert identity['source_sha']==manifest[variant+'_revision'] and identity['wasm_sha256']==manifest['modules'][variant]
 counts=collections.Counter((x['case'],x['route']) for x in rows); assert len(counts)==12 and set(counts.values())=={3}
 for row in rows:
  assert row['status']==200 and row['log']['status']==200
  case=row['case']; expected=(p/(case+'-upstream.body')).read_bytes();sample=(p/(case+'-'+row['route']+'.body')).read_bytes()
  assert expected==sample and row['sha256']==hashlib.sha256(expected).hexdigest()
  if row['route']=='bypass': assert row['log']['value'] is None
  else:
   calls=row['log']['value']['tool_calls'];want=sorted(int(i) for i in case.split('-')[1:]);assert [x.get('index',0) for x in calls]==want
   for i,x in zip(want,calls): assert x['id']=='call-'+str(i) and x['type']=='function' and x['function']=={'name':'weather','arguments':'{"city":"Beijing"}'}
 for event in events: assert event['response_sha256']==next(x['sha256'] for x in rows if x['id']==event['id'])
 metrics={}
 for line in (p/'stats.txt').read_text().splitlines():
  if re.search(r'\.(?:crash|crash_total|rebuild_.*total|worker_fail_open_skip_total):',line):
   key,value=line.rsplit(':',1);metrics[key]=int(value.strip())
 assert len(metrics)>=6 and not any(metrics.values()),metrics
 assert cleanup['container_absent'] and cleanup['thread_stopped'] and all(cleanup['ports_closed'])
 groups.append(dict(variant=variant,requests=len(rows),route_requests=dict(collections.Counter(x['route'] for x in rows)),source=identity['source_sha'],wasm_sha256=identity['wasm_sha256'],body_and_full_tool_metadata=True,wasm_error_counters=metrics,cleanup=cleanup))
bench={}
for variant in ['baseline','candidate']:
 values=collections.defaultdict(list)
 for line in (R/(variant+'-benchmark.log')).read_text().splitlines():
  m=re.match(r'(BenchmarkToolCallOrder/\S+)\s+(\d+)\s+([\d.]+) ns/op\s+(\d+) B/op\s+(\d+) allocs/op',line)
  if m: name,n,ns,b,a=m.groups();values[name].append(dict(ns_per_op=float(ns),bytes_per_op=int(b),allocs_per_op=int(a)))
 assert len(values)==5 and all(len(v)==5 for v in values.values())
 bench[variant]={k:{'samples':v,'median_ns_per_op':statistics.median(x['ns_per_op'] for x in v),'bytes_per_op':sorted({x['bytes_per_op'] for x in v}),'allocs_per_op':sorted({x['allocs_per_op'] for x in v})} for k,v in values.items()}
coverage=next(l for l in (R/'candidate-cover-func.log').read_text().splitlines() if 'getToolCallsFromBuffer' in l);assert coverage.rstrip().endswith('100.0%')
summary=dict(total_requests=72,groups=groups,helper_statement_coverage='100.0%',benchmark=bench,go='go1.24.4',scope='fixed SSE HTTP upstream; no real model, Redis, same-worker concurrency or production performance claim',all_assertions_passed=True)
(R/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n');print('Verified 72 requests, full tool metadata, hashes, cleanup, 5x benchmarks and 100% helper coverage')
