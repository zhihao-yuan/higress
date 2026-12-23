import copy
import hashlib
import http.client
import json
import re
import socket
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from fixtures import compact, fixtures

ROOT = Path(__file__).resolve().parent
IMAGE = 'higress-registry.cn-hangzhou.cr.aliyuncs.com/higress/gateway@sha256:a82de493902012ce6b555ecb2244156f3c73824474d67549144a7efa334d0299'
BASELINE = 'fb29bf5e478dbfab41ae1cb81af0aa338b2dcc51'
TARGET = '/v1/chat/completions'
CONFIG = {'max_context_tokens': 128, 'buffer_ratio': 1}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def request(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=100)
    try:
        conn.request(method, path, body, headers or {})
        response = conn.getresponse()
        selected = {k.lower(): v for k, v in response.getheaders() if k.lower() in ('content-type', 'content-length')}
        return response.status, selected, response.read()
    finally:
        conn.close()


def run(wasm, source, variant, round_number, inputs):
    out = ROOT / 'runtime' / f'{variant}-{round_number}'
    out.mkdir(parents=True, exist_ok=False)
    name = 'higress-5573-' + uuid.uuid4().hex[:10]
    commands, measurements, rows, received, ports = [], [], [], {}, []

    def docker(*args):
        cmd = ['docker', *args]
        result = subprocess.run(cmd, text=True, capture_output=True, timeout=100)
        commands.append(dict(argv=cmd, code=result.returncode, stdout=result.stdout, stderr=result.stderr))
        result.check_returncode()
        return result.stdout.strip()

    class Echo(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def log_message(self, *_):
            pass

        def do_POST(self):
            if self.headers.get('transfer-encoding', '').lower() == 'chunked':
                raw = bytearray()
                while True:
                    size = int(self.rfile.readline().split(b';', 1)[0], 16)
                    if not size:
                        while self.rfile.readline() not in (b'\r\n', b'\n', b''):
                            pass
                        break
                    raw.extend(self.rfile.read(size))
                    assert self.rfile.read(2) == b'\r\n'
            else:
                raw = self.rfile.read(int(self.headers.get('content-length', '0')))
            ident = self.headers['x-observation-id']
            received[ident] = (len(raw), sha(raw))
            reply = b'{"upstream":"received"}'
            self.send_response(200)
            self.send_header('content-type', 'application/json')
            self.send_header('content-length', str(len(reply)))
            self.end_headers()
            self.wfile.write(reply)

    upstream = ThreadingHTTPServer(('0.0.0.0', 0), Echo)
    worker = threading.Thread(target=upstream.serve_forever, daemon=True)
    worker.start()
    try:
        envoy = json.loads((ROOT / 'envoy-template.json').read_text())
        active = envoy['static_resources']['listeners'][0]
        hcm = active['filter_chains'][0]['filters'][0]['typed_config']
        hcm['access_log'][0]['typed_config']['log_format']['text_format_source']['inline_string'] = (
            'id=%REQ(X-OBSERVATION-ID)% status=%RESPONSE_CODE% detail=%RESPONSE_CODE_DETAILS% duration_ms=%DURATION%\n')
        config = hcm['http_filters'][0]['typed_config']['config']
        config['name'] = config['vm_config']['vm_id'] = 'ai-context-limit'
        config['vm_config']['code']['local']['filename'] = '/plugin.wasm'
        config['configuration']['value'] = json.dumps(CONFIG)
        bypass = copy.deepcopy(active)
        bypass['name'] = 'bypass'
        bypass['address']['socket_address']['port_value'] = 10001
        bypass['filter_chains'][0]['filters'][0]['typed_config']['http_filters'] = hcm['http_filters'][-1:]
        envoy['static_resources']['listeners'].append(bypass)
        endpoint = envoy['static_resources']['clusters'][0]['load_assignment']['endpoints'][0]['lb_endpoints'][0]
        endpoint['endpoint']['address']['socket_address']['port_value'] = upstream.server_port
        dump(out / 'envoy.json', envoy)
        dump(out / 'identity.json', dict(source=source, wasm_sha256=sha(wasm.read_bytes()), image=IMAGE, plugin=CONFIG))
        docker('run', '-d', '--name', name, '--cpus', '1', '--memory', '768m',
               '-p', '127.0.0.1::10000', '-p', '127.0.0.1::10001', '-p', '127.0.0.1::15000',
               '-v', f'{out}:/lab:ro', '-v', f'{wasm}:/plugin.wasm:ro', '--entrypoint', '/usr/local/bin/envoy',
               IMAGE, '-c', '/lab/envoy.json', '--concurrency', '1', '--log-level', 'info', '--file-flush-interval-msec', '100')
        ports = [int(docker('port', name, f'{p}/tcp').rsplit(':', 1)[1]) for p in (10000, 10001, 15000)]
        for _ in range(900):
            try:
                if request(ports[2], 'GET', '/ready')[0] == 200:
                    break
            except OSError:
                pass
            time.sleep(.1)
        else:
            raise RuntimeError('Envoy readiness timeout')

        def sample(stage):
            values = docker('exec', name, 'cat', '/sys/fs/cgroup/memory.current', '/sys/fs/cgroup/memory.peak').splitlines()
            current, peak = map(int, values)
            measurements.append(dict(stage=stage, elapsed_s=time.monotonic() - started, current_bytes=current, peak_bytes=peak))

        def send(case, body, route, repetition, port):
            ident = f'{case}-{route}-{repetition}'
            began = time.perf_counter()
            status, headers, reply = request(port, 'POST', TARGET, body, {'content-type': 'application/json', 'x-observation-id': ident})
            elapsed = (time.perf_counter() - began) * 1000
            seen = received.get(ident)
            if route == 'bypass' or status == 200:
                assert status == 200 and seen == (len(body), sha(body)), (ident, status, seen)
            else:
                assert status == 400 and seen is None and json.loads(reply)['error']['code'] == 'context_length_exceeded', (ident, status, reply)
            rows.append(dict(id=ident, case=case, route=route, status=status, headers=headers,
                body_bytes=len(body), body_sha256=sha(body), upstream=seen, reply=reply.decode(), reply_sha256=sha(reply), elapsed_ms=elapsed))

        started = time.monotonic()
        sample('ready')
        for n in range(3):
            send('warmup', compact({'messages': [{'content': 'warmup'}]}), 'plugin', n, ports[0])
        sample('warmed')
        for case in inputs:
            body = compact(case['body'])
            for route, port in zip(('plugin', 'bypass'), ports):
                for repetition in range(3):
                    send(case['name'], body, route, repetition, port)
                sample(f'{case["name"]}/{route}')
        stats = request(ports[2], 'GET', '/stats?filter=wasm')[2].decode()
        (out / 'wasm-stats.txt').write_text(stats)
        probes = [int(line.rsplit(':', 1)[1]) for line in stats.splitlines()
                  if re.search(r'\.(crash|crash_total|rebuild_.*total|worker_fail_open_skip_total):', line)]
        assert probes and not any(probes), probes
    finally:
        dump(out / 'results.json', rows)
        dump(out / 'memory.json', measurements)
        try:
            if docker('ps', '-a', '--filter', f'name=^/{name}$', '--format', '{{.Names}}'):
                try:
                    time.sleep(.2)
                    docker('logs', name)
                    log = commands[-1]
                    (out / 'envoy.log').write_text(log['stdout'] + log['stderr'])
                finally:
                    docker('rm', '-f', name)
            absent = not docker('ps', '-a', '--filter', f'name=^/{name}$', '--format', '{{.Names}}')
        finally:
            upstream.shutdown()
            upstream.server_close()
            worker.join(5)
            dump(out / 'commands.json', [{k: v for k, v in cmd.items() if k not in ('stdout', 'stderr')}
                                        if cmd['argv'][1] == 'logs' else cmd for cmd in commands])
        closed = []
        for port in ports + [upstream.server_port]:
            with socket.socket() as conn:
                conn.settimeout(.25)
                closed.append(conn.connect_ex(('127.0.0.1', port)) != 0)
        dump(out / 'cleanup.json', dict(container_absent=absent, ports_closed=closed, upstream_thread_stopped=not worker.is_alive()))
        assert absent and all(closed) and not worker.is_alive()
    print(f'{variant}-{round_number}: {len(rows)} requests checked, memory sampled, container and ports cleared', flush=True)


def compare():
    repeatable = None
    for round_number in (1, 2):
        outputs, stages = [], []
        for variant in ('baseline', 'fixed'):
            out = ROOT / 'runtime' / f'{variant}-{round_number}'
            rows = json.loads((out / 'results.json').read_text())
            outputs.append([{k: v for k, v in row.items() if k != 'elapsed_ms'} for row in rows])
            logs = (out / 'envoy.log').read_text()
            ids = re.findall(r'\bid=([^ ]+) status=', logs)
            assert sorted(ids) == sorted(row['id'] for row in rows)
            stages.append([re.sub(r' (?:elapsed|extract|encode|total)_ms=\d+', '', line.split('[aicl] ', 1)[1])
                           for line in logs.splitlines() if '[aicl] ' in line and re.search(r'\[aicl\] (body_received|extract_done|encode_done)', line)])
            assert stages[-1] and any('multimodal=true' in row for row in stages[-1])
            assert any(row['status'] == 400 for row in rows)
        assert outputs[0] == outputs[1], 'request or response changed'
        assert stages[0] == stages[1], 'extraction or token diagnostics changed'
        if repeatable is not None:
            assert outputs[0] == repeatable, 'response changed between repeats'
        repeatable = outputs[0]
    print('Both rounds: baseline and fixed match on response, upstream request, and extraction/token diagnostics')


if __name__ == '__main__':
    baseline, fixed = (Path(x).resolve() for x in sys.argv[1:3])
    source = (ROOT / 'fixed-sha.txt').read_text().strip()
    # Native checks cover the largest pure-text tokenizer input. Keep the
    # boundary-size early image on the real gateway to exercise bypass.
    inputs = [case for case in fixtures() if case['name'] != 'large-text-8388480']
    for n in (1, 2):
        run(baseline, BASELINE, 'baseline', n, inputs)
        run(fixed, source, 'fixed', n, inputs)
    compare()
