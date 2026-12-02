import copy,hashlib,http.client,json,re,shutil,socket,subprocess,threading,time,uuid,sys
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
R=Path(__file__).resolve().parent
IMAGE='higress-registry.cn-hangzhou.cr.aliyuncs.com/higress/gateway@sha256:a82de493902012ce6b555ecb2244156f3c73824474d67549144a7efa334d0299'
def run(label):
 d=R/'runtime'/label;d.mkdir(parents=True,exist_ok=False);events=[];commands=[];rows=[];ports=[];created=False;name='higress-auto-provider-'+uuid.uuid4().hex[:12]
 def cmd(*args):
  p=subprocess.run(['docker',*args],capture_output=True,text=True,timeout=60);commands.append({'args':['docker',*args],'exit':p.returncode,'stdout':p.stdout,'stderr':p.stderr});p.check_returncode();return p.stdout.strip()
 class Handler(BaseHTTPRequestHandler):
  protocol_version='HTTP/1.1'
  def log_message(self,*args):pass
  def do_POST(self):
   if self.headers.get('Transfer-Encoding','').lower()=='chunked':
    chunks=[]
    while True:
     n=int(self.rfile.readline().split(b';')[0],16)
     if not n:
      while self.rfile.readline() not in (b'\r\n',b'\n',b''):pass
      break
     chunks.append(self.rfile.read(n));assert self.rfile.read(2)==b'\r\n'
    body=b''.join(chunks)
   else:body=self.rfile.read(int(self.headers.get('Content-Length','0')))
   event={'id':self.headers['x-observation-id'],'body':json.loads(body),'provider':self.headers.get('x-test-provider'),'model_header':self.headers.get('x-test-model')};events.append(event);raw=json.dumps(event).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
 server=ThreadingHTTPServer(('0.0.0.0',0),Handler);server.daemon_threads=True;t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
 def get(port,path):
  c=http.client.HTTPConnection('127.0.0.1',port,timeout=5);c.request('GET',path);resp=c.getresponse();raw=resp.read();c.close();return resp.status,raw
 try:
  cfg=json.loads((R/'envoy-template.json').read_text());base=cfg['static_resources']['listeners'][0];listeners=[]
  for i,mode in enumerate(['strip','keep','bypass']):
   listener=copy.deepcopy(base);listener['name']=mode;listener['address']['socket_address']['port_value']=10000+i;h=listener['filter_chains'][0]['filters'][0]['typed_config'];h['stat_prefix']=mode
   if mode=='bypass':h['http_filters']=h['http_filters'][-1:]
   else:
    config={'addProviderHeader':'x-test-provider','modelToHeader':'x-test-model','keepOriginalModelName':mode=='keep','autoRouting':{'enable':True,'defaultModel':'acme/basic','rules':[{'pattern':'code','model':'acme/coder'}]}}
    p=h['http_filters'][0]['typed_config']['config'];p['name']='model-router';p['vm_config']['vm_id']='router-'+mode;p['configuration']['value']=json.dumps(config);(d/(mode+'-config.json')).write_text(json.dumps(config,indent=2)+'\n')
   listeners.append(listener)
  cfg['static_resources']['listeners']=listeners;cfg['static_resources']['clusters'][0]['load_assignment']['endpoints'][0]['lb_endpoints'][0]['endpoint']['address']['socket_address']['port_value']=server.server_port
  (d/'envoy.json').write_text(json.dumps(cfg,indent=2)+'\n');shutil.copyfile(R/'model-router.wasm',d/'plugin.wasm')
  cmd('run','-d','--name',name,'--cpus','1','--memory','768m',*[x for p in [10000,10001,10002,15000] for x in ['-p','127.0.0.1::'+str(p)]],'-v',str(d)+':/lab:ro','--entrypoint','/usr/local/bin/envoy',IMAGE,'-c','/lab/envoy.json','--concurrency','1','--file-flush-interval-msec','100');created=True
  ports=[int(cmd('port',name,str(p)+'/tcp').rsplit(':',1)[1]) for p in [10000,10001,10002,15000]]
  for _ in range(100):
   try:
    if get(ports[3],'/ready')[0]==200:break
   except OSError:pass
   time.sleep(.1)
  else:raise RuntimeError('not ready')
  for case,model,question in [('explicit','acme/basic','hello'),('auto-rule','higress/auto','code please'),('auto-default','higress/auto','hello')]:
   for mode,port in zip(['strip','keep','bypass'],ports):
    for n in range(3):
     obs=f'{label}-{case}-{mode}-{n}';body={'model':model,'messages':[{'role':'user','content':question}]};raw=json.dumps(body).encode();conn=http.client.HTTPConnection('127.0.0.1',port,timeout=15);conn.request('POST','/v1/chat/completions',raw,{'content-type':'application/json','x-observation-id':obs});resp=conn.getresponse();out=resp.read();status=resp.status;conn.close();assert status==200,(status,out);actual=json.loads(out)
     if mode=='bypass':assert actual['body']==body and actual['provider'] is None
     elif case=='explicit':assert actual['provider']=='acme' and actual['body']['model']==('acme/basic' if mode=='keep' else 'basic') and actual['model_header']=='acme/basic'
     else:assert actual['provider'] is None and actual['body']['model']==('acme/coder' if case=='auto-rule' else 'acme/basic') and actual['model_header']==actual['body']['model']
     assert actual['body']['messages']==body['messages'];row={'id':obs,'case':case,'mode':mode,'status':status,'request':body,'upstream':actual};rows.append(row);(d/(case+'-'+mode+'-request.body')).write_bytes(raw);(d/(case+'-'+mode+'-response.body')).write_bytes(out)
  assert len(events)==len(rows)==27 and {x['id'] for x in events}=={x['id'] for x in rows};stats=get(ports[3],'/stats?filter=wasm')[1].decode();(d/'stats.txt').write_text(stats);metrics=[int(l.rsplit(':',1)[1]) for l in stats.splitlines() if re.search(r'\.(crash|crash_total|rebuild_.*total|worker_fail_open_skip_total):',l)];assert len(metrics)>=6 and not any(metrics)
  (d/'results.json').write_text(json.dumps(rows,indent=2)+'\n');(d/'identity.json').write_text(json.dumps({'image':IMAGE,'source':'1fda0ef603d4180d9cb91d02215a1adcfadcdaa6','go':'go1.24.7','wasm_sha256':hashlib.sha256((R/'model-router.wasm').read_bytes()).hexdigest()},indent=2)+'\n');print(label,'PASS:27 requests; 12 automatic missing-provider cases; 6 explicit controls; 9 bypass',flush=True)
 finally:
  (d/'fixture-events.json').write_text(json.dumps(events,indent=2)+'\n')
  if created:
   p=subprocess.run(['docker','logs',name],capture_output=True,text=True,timeout=15);(d/'envoy.log').write_text(p.stdout+p.stderr);cmd('rm','-f',name)
  server.shutdown();server.server_close();t.join(5);absent=not cmd('ps','-a','--filter','name=^/'+name+'$','--format','{{.Names}}');closed=[]
  for p in ports+[server.server_port]:
   with socket.socket() as s:s.settimeout(1);closed.append(s.connect_ex(('127.0.0.1',p))!=0)
  cleanup={'container_absent':absent,'thread_stopped':not t.is_alive(),'ports_closed':closed};(d/'cleanup.json').write_text(json.dumps(cleanup,indent=2)+'\n');(d/'commands.json').write_text(json.dumps(commands,indent=2)+'\n');assert absent and not t.is_alive() and all(closed)
if __name__=='__main__':run(sys.argv[1])
