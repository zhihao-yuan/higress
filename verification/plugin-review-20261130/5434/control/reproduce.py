"""Standalone stdout control: no Higress or Envoy runs. Requires Docker."""
import json, subprocess, uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parent
IMAGE='higress-registry.cn-hangzhou.cr.aliyuncs.com/higress/gateway@sha256:a82de493902012ce6b555ecb2244156f3c73824474d67549144a7efa334d0299'
name='higress-utf8-control-'+uuid.uuid4().hex[:10]
original=b'a'*16383+'好'.encode()+b'\n'
(ROOT/'input.raw').write_bytes(original)
def run(*args):return subprocess.run(args,check=True,capture_output=True).stdout
try:
    run('docker','run','-d','--name',name,'--log-driver=json-file','-v',str(ROOT)+':/lab:ro','--entrypoint','/bin/sh',IMAGE,'-c','cat /lab/input.raw')
    assert run('docker','wait',name).strip()==b'0'
    captured=run('docker','logs',name)
    (ROOT/'docker.raw').write_bytes(captured)
    driver=json.loads(run('docker','inspect','--format','{{json .HostConfig.LogConfig}}',name))
    result=dict(original_bytes=len(original),docker_bytes=len(captured),equal=original==captured,replacement_count=captured.decode('utf-8',errors='replace').count('\ufffd'),driver=driver)
    (ROOT/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))
finally:
    subprocess.run(['docker','rm','-f',name],capture_output=True)
