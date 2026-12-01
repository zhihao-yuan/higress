"""Build the exact official baseline; requires Go 1.24.4, Git and network."""
import hashlib,json,os,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent
m=json.loads((ROOT/'manifest.json').read_text());go=os.environ.get('GO_BINARY','go');env=dict(os.environ,GOTOOLCHAIN='local',GOWORK='off')
assert 'go1.24.4' in subprocess.check_output([go,'version'],env=env,text=True), 'Use Go 1.24.4 or set GO_BINARY.'
with tempfile.TemporaryDirectory(prefix='rv-underflow-build-') as tmp:
 subprocess.run(['git','init','-q',tmp],check=True)
 subprocess.run(['git','-C',tmp,'remote','add','origin','https://github.com/higress-group/higress.git'],check=True)
 subprocess.run(['git','-C',tmp,'fetch','--depth=1','origin',m['source_revision']],check=True)
 subprocess.run(['git','-C',tmp,'checkout','--detach','-q','FETCH_HEAD'],check=True)
 src=Path(tmp)/m['source_file'];assert hashlib.sha256(src.read_bytes()).hexdigest()==m['source_file_sha256']
 out=ROOT/'request-validation.wasm'
 subprocess.run([go,'build',*m['build_args'],'-o',str(out),'.'],cwd=src.parent,env=dict(env,GOOS='wasip1',GOARCH='wasm'),check=True)
 got=hashlib.sha256(out.read_bytes()).hexdigest();assert got==m['wasm_sha256'],(got,m['wasm_sha256']);print(got)
