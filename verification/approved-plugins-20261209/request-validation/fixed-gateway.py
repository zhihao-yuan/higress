import copy, hashlib, http.client, json, re, shutil, socket, statistics, subprocess, threading, time, uuid
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
ROOT=Path(__file__).resolve().parent
IMAGE='higress-registry.cn-hangzhou.cr.aliyuncs.com/higress/gateway@sha256:a82de493902012ce6b555ecb2244156f3c73824474d67549144a7efa334d0299'
DOCKER='/usr/local/bin/docker'
SOURCE='fb29bf5e478dbfab41ae1cb81af0aa338b2dcc51' # modified working tree
CASES={'zero':'0','underflow-400':'1e-400','underflow-100000':'1e-100000','underflow-1000000':'1e-1000000','negative-underflow':'-1e-400','subnormal':'5e-324','integer':'9007199254740993','precise':'1.234567890123456789','reject-exponent':'1e-1000001','reject-negative':'-1'}
def sha(b):return hashlib.sha256(b).hexdigest()
def run(label):
 folder=ROOT/'runtime'/label;folder.mkdir(parents=True,exist_ok=False)
 events=[];commands=[];name='higress-rv-underflow-'+uuid.uuid4().hex[:10];created=False;results=[]
 def cmd(*args):
  p=subprocess.run([DOCKER,*args],capture_output=True,text=True,timeout=45);commands.append(dict(args=[DOCKER,*args],exit=p.returncode,stdout=p.stdout,stderr=p.stderr));p.check_returncode();return p.stdout.strip()
 class Handler(BaseHTTPRequestHandler):
  protocol_version='HTTP/1.1'
  def log_message(self,*args):pass
  def do_POST(self):
   if self.headers.get('Transfer-Encoding','').lower()=='chunked':
    parts=[]
    while True:
     n=int(self.rfile.readline().split(b';')[0],16)
     if not n:
      while self.rfile.readline() not in (b'\r\n',b'\n',b''):pass
      break
     parts.append(self.rfile.read(n));assert self.rfile.read(2)==b'\r\n'
    body=b''.join(parts)
   else:body=self.rfile.read(int(self.headers.get('Content-Length','0')))
   events.append(dict(id=self.headers['x-observation-id'],body=body.decode(),sha256=sha(body)))
   self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
 server=ThreadingHTTPServer(('0.0.0.0',0),Handler);server.daemon_threads=True
 thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();ports=[]
 def get(port,path):
  c=http.client.HTTPConnection('127.0.0.1',port,timeout=5);c.request('GET',path);r=c.getresponse();b=r.read();c.close();return r.status,b
 try:
  cfg=json.loads((ROOT/'envoy-template.json').read_text());listener=cfg['static_resources']['listeners'][0];hcm=listener['filter_chains'][0]['filters'][0]['typed_config']
  config={'body_schema':{'type':'object','properties':{'value':{'type':'number','minimum':0}},'required':['value']},'rejected_code':422,'rejected_msg':'schema rejected'}
  p=hcm['http_filters'][0]['typed_config']['config'];p['name']='request-validation';p['configuration']['value']=json.dumps(config);p['vm_config']['vm_id']='rv-underflow-'+label
  hcm['access_log'][0]['typed_config']['log_format']['text_format_source']['inline_string']='{"id":"%REQ(X-OBSERVATION-ID)%","status":%RESPONSE_CODE%,"duration_ms":%DURATION%,"detail":"%RESPONSE_CODE_DETAILS%"}\n'
  bypass=copy.deepcopy(listener);bypass['name']='bypass';bypass['address']['socket_address']['port_value']=10001;bhcm=bypass['filter_chains'][0]['filters'][0]['typed_config'];bhcm['stat_prefix']='bypass';bhcm['http_filters']=bhcm['http_filters'][1:];cfg['static_resources']['listeners'].append(bypass)
  cfg['static_resources']['clusters'][0]['load_assignment']['endpoints'][0]['lb_endpoints'][0]['endpoint']['address']['socket_address']['port_value']=server.server_port
  (folder/'envoy.json').write_text(json.dumps(cfg,indent=2)+'\n');(folder/'plugin-config.json').write_text(json.dumps(config,indent=2)+'\n');shutil.copyfile(ROOT/'request-validation.wasm',folder/'plugin.wasm')
  cmd('run','-d','--name',name,'--cpus','1','--memory','768m','-p','127.0.0.1::10000','-p','127.0.0.1::10001','-p','127.0.0.1::15000','-v',str(folder)+':/lab:ro','--entrypoint','/usr/local/bin/envoy',IMAGE,'-c','/lab/envoy.json','--concurrency','1','--log-level','info','--file-flush-interval-msec','100');created=True
  for port in [10000,10001,15000]:ports.append(int(cmd('port',name,str(port)+'/tcp').split(':')[-1]))
  for _ in range(40):
   try:
    if get(ports[2],'/ready')[0]==200:break
   except Exception:pass
   time.sleep(.25)
  else:raise RuntimeError('Gateway not ready')
  seq=[('warmup','zero',route,0) for route in ['bypass','plugin']]
  for i in range(5):
   for case in CASES:
    if case.startswith('reject-') and i:continue
    for route in (['bypass','plugin'] if i%2==0 else ['plugin','bypass']):seq.append(('formal',case,route,i))
  for phase,case,route,i in seq:
   body=('{"value":'+CASES[case]+'}').encode();observation=f'{label}-{phase}-{case}-{route}-{i}';c=http.client.HTTPConnection('127.0.0.1',ports[route=='bypass'],timeout=12)
   start=time.perf_counter_ns();c.request('POST','/validate',body,{'content-type':'application/json','x-observation-id':observation});r=c.getresponse();out=r.read();elapsed=time.perf_counter_ns()-start;headers=r.getheaders();status=r.status;c.close()
   expected=422 if route=='plugin' and case.startswith('reject-') else 200
   assert status==expected,(observation,status,out)
   if status==200:assert out==body,(observation,out,body)
   else:assert out==b'schema rejected'
   (folder/(case+'-request.body')).write_bytes(body);(folder/(case+'-'+route+'-response.body')).write_bytes(out)
   results.append(dict(id=observation,phase=phase,case=case,route=route,status=status,bytes=len(body),sha256=sha(out),elapsed_ns=elapsed,headers=headers))
  status,stats=get(ports[2],'/stats?filter=wasm');assert status==200;(folder/'stats.txt').write_bytes(stats)
  time.sleep(.3);logs=cmd('logs',name);(folder/'envoy.log').write_text(logs)
  access={}
  for line in logs.splitlines():
   if line.startswith('{"id":'):
    event=json.loads(line);access[event['id']]=event
  for row in results:assert row['id'] in access,row['id'];row['envoy']=access[row['id']]
  eventmap={x['id']:x for x in events}
  for row in results:
   if row['status']==200:assert eventmap[row['id']]['sha256']==row['sha256']
   else:assert row['id'] not in eventmap
  counters=[int(line.rsplit(':',1)[1]) for line in stats.decode().splitlines() if any(k in line for k in ['.crash:', '.crash_total:', '.rebuild_', '.worker_fail_open_skip_total:'])];assert counters and not any(counters)
  assert not re.search(r'panic:|wasm trap|Function: proxy_on_request_body failed',logs,re.I)
  (folder/'results.json').write_text(json.dumps(results,indent=2)+'\n');(folder/'identity.json').write_text(json.dumps(dict(source=SOURCE,image=IMAGE,go='go1.24.4',wasm_sha256=sha((folder/'plugin.wasm').read_bytes())),indent=2)+'\n')
  summary=[]
  for case in CASES:
   for route in ['bypass','plugin']:
    rows=[r for r in results if r['phase']=='formal' and r['case']==case and r['route']==route];summary.append(dict(case=case,route=route,count=len(rows),status=rows[0]['status'],body_bytes=rows[0]['bytes'],median_client_ms=statistics.median(r['elapsed_ns']/1e6 for r in rows),median_envoy_ms=statistics.median(r['envoy']['duration_ms'] for r in rows)))
  (folder/'summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps({'label':label,'requests':len(results),'summary':summary}),flush=True)
 finally:
  (folder/'fixture-events.json').write_text(json.dumps(events,indent=2)+'\n')
  if created:
   p=subprocess.run([DOCKER,'logs',name],capture_output=True,text=True,timeout=15);(folder/'envoy.log').write_text(p.stdout+p.stderr);cmd('rm','-f',name)
  server.shutdown();server.server_close();thread.join(5)
  absent=not cmd('ps','-a','--filter','name=^/'+name+'$','--format','{{.Names}}');closed=[]
  for p in ports+[server.server_port]:
   with socket.socket() as s:s.settimeout(1);closed.append(s.connect_ex(('127.0.0.1',p))!=0)
  cleanup=dict(container_absent=absent,ports_closed=closed,thread_stopped=not thread.is_alive());(folder/'cleanup.json').write_text(json.dumps(cleanup,indent=2)+'\n');(folder/'commands.json').write_text(json.dumps(commands,indent=2)+'\n');assert absent and all(closed) and not thread.is_alive(),cleanup
if __name__=='__main__':
 import sys
 run(sys.argv[1])
