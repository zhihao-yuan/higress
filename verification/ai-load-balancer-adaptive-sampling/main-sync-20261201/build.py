"""Fetch fixed source revisions and rebuild both Wasm modules with Go 1.24.4."""
from pathlib import Path
import hashlib,json,os,subprocess,tempfile
ROOT=Path(__file__).resolve().parent;m=json.loads((ROOT/'provenance.json').read_text());go=os.environ.get('GO_BINARY','go');env=dict(os.environ,GOTOOLCHAIN='local',GOWORK='off')
assert 'go1.24.4' in subprocess.check_output([go,'version'],text=True,env=env),'Use Go1.24.4 or set GO_BINARY'
for variant in ['baseline','candidate']:
 with tempfile.TemporaryDirectory(prefix='adaptive-sync-build-') as tmp:
  subprocess.run(['git','init','-q',tmp],check=True)
  subprocess.run(['git','-C',tmp,'remote','add','origin','https://github.com/zhihao-yuan/higress.git'],check=True)
  subprocess.run(['git','-C',tmp,'fetch','--depth=1','origin',m[variant+'_sha']],check=True)
  subprocess.run(['git','-C',tmp,'checkout','--detach','-q','FETCH_HEAD'],check=True)
  out=ROOT/(variant+'.wasm');module=Path(tmp)/'plugins/wasm-go/extensions/ai-load-balancer'
  subprocess.run([go,'build','-mod=readonly','-buildvcs=false','-trimpath','-buildmode=c-shared','-o',str(out),'.'],cwd=module,env=dict(env,GOOS='wasip1',GOARCH='wasm'),check=True)
  digest=hashlib.sha256(out.read_bytes()).hexdigest();assert digest==m['module_sha256'][variant],(variant,digest,m['module_sha256'][variant]);print(variant,m[variant+'_sha'],digest,flush=True)
