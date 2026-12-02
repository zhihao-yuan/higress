import hashlib,json,os,subprocess,tempfile
from pathlib import Path
R=Path(__file__).resolve().parent;m=json.loads((R/'manifest.json').read_text());go=os.environ.get('GO_BINARY','go');env=dict(os.environ,GOTOOLCHAIN='local',GOWORK='off')
assert 'go1.24.7' in subprocess.check_output([go,'version'],env=env,text=True)
with tempfile.TemporaryDirectory() as tmp:
 subprocess.run(['git','init','-q',tmp],check=True)
 subprocess.run(['git','-C',tmp,'fetch','--depth=1','https://github.com/higress-group/higress.git',m['source_revision']],check=True)
 subprocess.run(['git','-C',tmp,'checkout','--detach','-q','FETCH_HEAD'],check=True)
 subprocess.run([go,'build',*m['build_args'],'-o',str(R/'model-router.wasm'),'.'],cwd=Path(tmp)/'plugins/wasm-go/extensions/model-router',env=dict(env,GOOS='wasip1',GOARCH='wasm'),check=True)
 h=hashlib.sha256((R/'model-router.wasm').read_bytes()).hexdigest();assert h==m['wasm_sha256'];print(m['source_revision'],h)
