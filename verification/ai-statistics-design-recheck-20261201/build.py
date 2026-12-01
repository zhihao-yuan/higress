"""Rebuild both source revisions with Go 1.24.4. Requires Git, Go and network."""
import hashlib, json, os, shutil, subprocess, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent
m=json.loads((ROOT/'manifest.json').read_text())
go=os.environ.get('GO_BINARY','go')
assert 'go1.24.4' in subprocess.check_output([go,'version'],text=True,env=dict(os.environ,GOTOOLCHAIN='local',GOWORK='off')), 'Use Go 1.24.4 (or set GO_BINARY).'
for variant in ['baseline','fixed']:
    revision=m[variant+'_revision']
    with tempfile.TemporaryDirectory(prefix='higress-review-build-') as tmp:
        subprocess.run(['git','init','-q',tmp],check=True)
        subprocess.run(['git','-C',tmp,'remote','add','origin','https://github.com/zhihao-yuan/higress.git'],check=True)
        subprocess.run(['git','-C',tmp,'fetch','--depth=1','origin',revision],check=True)
        subprocess.run(['git','-C',tmp,'checkout','--detach','-q','FETCH_HEAD'],check=True)
        module=Path(tmp)/'plugins/wasm-go/extensions'/m['plugin']
        env=dict(os.environ,GOTOOLCHAIN='local',GOWORK='off',GOOS='wasip1',GOARCH='wasm')
        out=ROOT/(('logging' if m['plugin']=='log-request-response' else 'statistics')+'-'+variant+'.wasm')
        subprocess.run([go,'build',*m['build_args'],'-o',str(out),'.'],cwd=module,env=env,check=True)
        got=hashlib.sha256(out.read_bytes()).hexdigest()
        assert got==m['modules'][variant], (variant,got,m['modules'][variant])
        print(variant,revision,got,flush=True)
