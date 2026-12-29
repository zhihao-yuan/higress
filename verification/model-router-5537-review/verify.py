import copy,hashlib,http.client,json,re,shutil,socket,subprocess,threading,time,uuid,sys
from pathlib import Path
from email import policy
from email.parser import BytesParser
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
   content_type=self.headers['content-type']
   if content_type.startswith('multipart/form-data'):
    envelope=b'Content-Type: '+content_type.encode()+b'\r\n\r\n'+body
    parts=BytesParser(policy=policy.default).parsebytes(envelope).iter_parts()
    document={p.get_param('name',header='content-disposition'):p.get_payload(decode=True).decode() for p in parts}
   else:document=json.loads(body)
   event={'id':self.headers['x-observation-id'],'body':document,'provider':self.headers.get('x-test-provider'),'model_header':self.headers.get('x-test-model'),'default_header':self.headers.get('x-higress-llm-model')};events.append(event);raw=json.dumps(event).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
 server=ThreadingHTTPServer(('0.0.0.0',0),Handler);server.daemon_threads=True;t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
 def get(port,path):
  c=http.client.HTTPConnection('127.0.0.1',port,timeout=5);c.request('GET',path);resp=c.getresponse();raw=resp.read();c.close();return resp.status,raw
 try:
  cfg=json.loads((R/'envoy-template.json').read_text());base=cfg['static_resources']['listeners'][0];listeners=[]
  for i,mode in enumerate(['strip', 'keep', 'no-target', 'plain', 'slashes', 'same-header', 'no-provider', 'default-header', 'disabled', 'bypass']):
   listener=copy.deepcopy(base);listener['name']=mode;listener['address']['socket_address']['port_value']=10000+i;h=listener['filter_chains'][0]['filters'][0]['typed_config'];h['stat_prefix']=mode
   if mode=='bypass':h['http_filters']=h['http_filters'][-1:]
   else:
    config={'addProviderHeader':'x-test-provider','modelToHeader':'x-test-model','keepOriginalModelName':mode=='keep','autoRouting':{'enable':True,'defaultModel':'acme/basic','rules':[{'pattern':'code','model':'acme/coder'}]}}
    if mode=='no-target':config['autoRouting'].update(defaultModel='',rules=[])
    if mode=='plain':config['autoRouting'].update(defaultModel='basic',rules=[dict(pattern='code',model='coder')])
    if mode=='slashes':config['autoRouting'].update(defaultModel='acme/team/basic',rules=[dict(pattern='code',model='acme/team/coder')])
    if mode=='same-header':config['addProviderHeader']='x-test-model'
    if mode=='no-provider':config.pop('addProviderHeader')
    if mode=='default-header':config.pop('modelToHeader')
    if mode=='disabled':config['autoRouting']['enable']=False
    p=h['http_filters'][0]['typed_config']['config'];p['name']='model-router';p['vm_config']['vm_id']='router-'+mode;p['configuration']['value']=json.dumps(config);(d/(mode+'-config.json')).write_text(json.dumps(config,indent=2)+'\n')
   listeners.append(listener)
  cfg['static_resources']['listeners']=listeners;cfg['static_resources']['clusters'][0]['load_assignment']['endpoints'][0]['lb_endpoints'][0]['endpoint']['address']['socket_address']['port_value']=server.server_port
  (d/'envoy.json').write_text(json.dumps(cfg,indent=2)+'\n');shutil.copyfile(R/'model-router.wasm',d/'plugin.wasm')
  cmd('run','-d','--name',name,'--cpus','1','--memory','768m',*[x for p in [10000, 10001, 10002, 10003, 10004, 10005, 10006, 10007, 10008, 10009, 15000] for x in ['-p','127.0.0.1::'+str(p)]],'-v',str(d)+':/lab:ro','--entrypoint','/usr/local/bin/envoy',IMAGE,'-c','/lab/envoy.json','--concurrency','1','--file-flush-interval-msec','100');created=True
  ports=[int(cmd('port',name,str(p)+'/tcp').rsplit(':',1)[1]) for p in [10000, 10001, 10002, 10003, 10004, 10005, 10006, 10007, 10008, 10009, 15000]]
  for _ in range(1600):
   try:
    if get(ports[-1],'/ready')[0]==200:break
   except OSError:pass
   time.sleep(.1)
  else:raise RuntimeError('not ready')
  for case,model,question in [('explicit','acme/basic','hello'),('auto-rule','higress/auto','code please'),('auto-default','higress/auto','hello')]:
   for mode,port in zip(['strip', 'keep', 'no-target', 'plain', 'slashes', 'same-header', 'no-provider', 'default-header', 'disabled', 'bypass'],ports):
    for n in range(3):
     obs=f'{label}-{case}-{mode}-{n}';body={'model':model,'messages':[{'role':'user','content':question}]};raw=json.dumps(body).encode();conn=http.client.HTTPConnection('127.0.0.1',port,timeout=15);conn.request('POST','/v1/chat/completions',raw,{'content-type':'application/json','x-observation-id':obs,'x-test-provider':'existing-provider','x-test-model':'existing-model'});resp=conn.getresponse();out=resp.read();status=resp.status;conn.close();assert status==200,(status,out);actual=json.loads(out)
     if mode=='bypass':
      assert actual['body']==body and actual['provider']=='existing-provider' and actual['model_header']=='existing-model'
     else:
      selected=model
      automatic=case!='explicit' and mode!='disabled'
      if automatic and mode!='no-target':
       selected=('coder' if case=='auto-rule' else 'basic') if mode=='plain' else ('acme/team/' if mode=='slashes' else 'acme/')+('coder' if case=='auto-rule' else 'basic')
      mh='existing-model';provider='existing-provider';bodymodel=model;default=None
      if automatic and mode=='no-target':pass
      elif automatic:
       mh=selected
       bodymodel=selected
       if mode=='default-header':default=selected;mh='existing-model'
       if mode!='no-provider' and '/' in selected:
        pref,short=selected.split('/',1)
        if mode=='same-header':mh=pref
        else:provider=pref
        if mode!='keep':bodymodel=short
      else:
       mh=selected if mode!='default-header' else 'existing-model'
       bodymodel=selected
       if mode!='no-provider' and '/' in selected:
        pref,short=selected.split('/',1)
        if mode=='same-header':mh=pref
        else:provider=pref
        if mode!='keep':bodymodel=short
      assert actual['body']['model']==bodymodel and actual['provider']==provider and actual['model_header']==mh and actual['default_header']==default,(mode,case,actual,bodymodel,provider,mh,default)
     assert actual['body']['messages']==body['messages'];row={'id':obs,'case':case,'mode':mode,'status':status,'request':body,'upstream':actual};rows.append(row);(d/(case+'-'+mode+'-request.body')).write_bytes(raw);(d/(case+'-'+mode+'-response.body')).write_bytes(out)
  for form in ('json','multipart'):
   for full in ('plain','acme/team/coder','/coder','acme/'):
    obs=f'{label}-{form}-{full}'
    provider, sep, short=full.partition('/')
    expected_model=short if sep else full
    expected_provider=provider if sep else 'existing-provider'
    if form=='json':
     payload=dict(model=full,control='preserved')
     raw=json.dumps(payload).encode()
     content_type='application/json'
    else:
     content_type='multipart/form-data; boundary=router-fixture'
     raw=(f'--router-fixture\r\nContent-Disposition: form-data; name="model"\r\n\r\n{full}\r\n'
          '--router-fixture\r\nContent-Disposition: form-data; name="control"\r\n\r\npreserved\r\n'
          '--router-fixture--\r\n').encode()
    conn=http.client.HTTPConnection('127.0.0.1',ports[0],timeout=15)
    try:
     conn.request('POST','/v1/chat/completions',raw,{'content-type':content_type,'x-observation-id':obs,'x-test-provider':'existing-provider','x-test-model':'existing-model'})
     response=conn.getresponse()
     received=json.loads(response.read())
     assert response.status==200 and received['body']==dict(model=expected_model,control='preserved'),(obs,received)
     assert received['model_header']==full and received['provider']==expected_provider,(obs,received)
     rows.append(dict(id=obs,case='cut-'+form,mode='strip',status=response.status,request_body=raw.decode(),content_type=content_type,upstream=received))
    finally:
     conn.close()
  assert len(events)==len(rows)==98 and {x['id'] for x in events}=={x['id'] for x in rows};stats=get(ports[-1],'/stats?filter=wasm')[1].decode();(d/'stats.txt').write_text(stats);metrics=[int(l.rsplit(':',1)[1]) for l in stats.splitlines() if re.search(r'\.(crash|crash_total|rebuild_.*total|worker_fail_open_skip_total):',l)];assert len(metrics)>=6 and not any(metrics)
  (d/'results.json').write_text(json.dumps(rows,indent=2)+'\n');(d/'identity.json').write_text(json.dumps({'image':IMAGE,'source':(R/'source-sha.txt').read_text().strip(),'go':'go1.24.7','wasm_sha256':hashlib.sha256((R/'model-router.wasm').read_bytes()).hexdigest()},indent=2)+'\n');print(label,'PASS:98 requests; automatic routing, explicit JSON and multipart',flush=True)
 finally:
  (d/'fixture-events.json').write_text(json.dumps(events,indent=2)+'\n')
  if created:
   p=subprocess.run(['docker','logs',name],capture_output=True,text=True,timeout=15);(d/'envoy.log').write_text(p.stdout+p.stderr);cmd('rm','-f',name)
  server.shutdown();server.server_close();t.join(5);absent=not cmd('ps','-a','--filter','name=^/'+name+'$','--format','{{.Names}}');closed=[]
  for p in ports+[server.server_port]:
   with socket.socket() as s:s.settimeout(1);closed.append(s.connect_ex(('127.0.0.1',p))!=0)
  cleanup={'container_absent':absent,'thread_stopped':not t.is_alive(),'ports_closed':closed};(d/'cleanup.json').write_text(json.dumps(cleanup,indent=2)+'\n');(d/'commands.json').write_text(json.dumps(commands,indent=2)+'\n');assert absent and not t.is_alive() and all(closed)
if __name__=='__main__':run(sys.argv[1])
