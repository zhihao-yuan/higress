import argparse
import concurrent.futures
import copy
import hashlib
import http.client
import json
import re
import socket
import subprocess
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
IMAGE = 'higress-registry.cn-hangzhou.cr.aliyuncs.com/higress/gateway@sha256:a82de493902012ce6b555ecb2244156f3c73824474d67549144a7efa334d0299'
CONFIG = {'max_context_tokens': 128, 'buffer_ratio': 1}
PROFILES = {'info': ('info', None), 'warning': ('warning', None), 'wasm-debug': ('warning', 'wasm:debug')}
FIXTURES = {
    'short': {'model': 'fixture-chat', 'messages': [{'role': 'user', 'content': 'Summarize status.'}]},
    'over': {'model': 'fixture-chat', 'messages': [{'role': 'user', 'content': 'Summarize this note. ' * 180}]},
    'plain-48': {'model': 'fixture-chat', 'messages': [
        {'role': ('user', 'assistant')[i % 2], 'content': 'Compare the support request and summarize the next steps. ' * 12}
        for i in range(48)]},
    'multimodal': {'messages': [{'role': 'user', 'content': [
        {'type': 'text', 'text': 'PREFIX'}, {'type': 'image_url', 'image_url': {'url': 'https://invalid.test/image'}}]}]},
}
STARTUP = '[ai-context-limit] init encoder failed:'
ERROR = '[aicl] token encoder not initialized, skip token counting'
TAGS = {'body_received': '[aicl] body_received', 'extract_done': '[aicl] extract_done',
        'encode_done': '[aicl] encode_done', 'blocked': 'blocked: estimated',
        'multimodal': '[aicl] multimodal request detected', 'encoder_error': ERROR}


def sha(body):
    return hashlib.sha256(body).hexdigest()


def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')


def request(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=20)
    try:
        conn.request(method, path, body, headers or {})
        response = conn.getresponse()
        selected = {k.lower(): v for k, v in response.getheaders() if k.lower() in ('content-type', 'content-length')}
        return response.status, selected, response.read()
    finally:
        conn.close()


def expected(row, variant, profile, encoder):
    if row['route'] == 'bypass':
        return []
    if encoder:
        if profile == 'info' and variant == 'baseline':
            return [('body_received', 'info'), ('encoder_error', 'error')]
        return [('encoder_error', 'error')]
    if profile == 'warning':
        return []
    stage_level = 'info' if variant == 'baseline' else 'debug'
    tags = []
    if profile == 'wasm-debug' or stage_level == 'info':
        tags.extend([('body_received', stage_level), ('extract_done', stage_level)])
    if row['case'] == 'multimodal':
        if profile == 'wasm-debug':
            tags.append(('multimodal', 'debug'))
    else:
        tags.append(('encode_done', 'info'))
        if row['status'] == 400:
            tags.append(('blocked', 'info'))
    return tags


def check_logs(out, rows, variant, profile, encoder):
    streams = {name: (out / f'envoy-{name}.log').read_text() for name in ('stdout', 'stderr')}
    starts = {key: [line for line in log.splitlines() if STARTUP in line] for key, log in streams.items()}
    if not encoder:
        assert not any(starts.values()), starts
    combined = '\n'.join(streams.values())
    access = re.findall(r'^id=([^ ]+) status=(\d+) duration_ms=\d+$', combined, re.M)
    assert sorted(access) == sorted((row['id'], str(row['status'])) for row in rows), access
    by_id = {row['request_id']: [] for row in rows}
    counts = dict.fromkeys(TAGS, 0)
    stage_bytes = stage_lines = traffic_bytes = 0
    for raw in combined.splitlines():
        if 'wasm log ai-context-limit ' not in raw:
            continue
        for tag, prefix in TAGS.items():
            if prefix not in raw:
                continue
            match = re.search(r'\[(\w+)\]\[wasm\].*\[([0-9a-f-]{36})\] ', raw)
            assert match and match[2] in by_id, (out, raw)
            size = len(raw.encode()) + 1
            counts[tag] += 1
            traffic_bytes += size
            if tag in ('body_received', 'extract_done', 'encode_done'):
                stage_bytes += size
                stage_lines += 1
            message = raw[raw.index(prefix):]
            normalized = re.sub(r' (elapsed|extract|encode|total)_ms=\d+', '', message)
            by_id[match[2]].append(dict(tag=tag, level=match[1], bytes=size, message=message, normalized=normalized))
            break
    for row in rows:
        row['logs'] = by_id[row['request_id']]
        got = [(x['tag'], x['level']) for x in row['logs']]
        want = expected(row, variant, profile, encoder)
        assert got == want, (out, row['id'], got, want)

    result = dict(variant=variant, profile=profile, encoder_fault_injected=encoder, request_count=len(rows),
                  counts=counts, stage_lines=stage_lines, stage_bytes=stage_bytes, traffic_bytes=traffic_bytes,
                  startup_lines=starts)
    if not encoder and profile == 'info':
        assert counts == dict(body_received=12 if variant == 'baseline' else 0,
                              extract_done=12 if variant == 'baseline' else 0, encode_done=9, blocked=6,
                              multimodal=0, encoder_error=0)
    dump(out / 'stats.json', result)
    return result


def run(modules, variant, profile, round_no, encoder=False):
    build = variant + ('-encoder' if encoder else '')
    wasm = modules / f'{build}.wasm'
    out = ROOT / 'runtime' / f'{build}-{profile}-{round_no}'
    out.mkdir(parents=True, exist_ok=False)
    name = 'higress-5574-' + uuid.uuid4().hex[:10]
    commands, rows, received, ports = [], [], {}, []

    def docker(*args):
        cmd = ['docker', *args]
        r = subprocess.run(cmd, text=True, capture_output=True, timeout=100)
        commands.append(dict(argv=cmd, code=r.returncode, stdout=r.stdout, stderr=r.stderr))
        r.check_returncode()
        return r.stdout.strip()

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
                body = bytes(raw)
            else:
                body = self.rfile.read(int(self.headers.get('content-length', '0')))
            received[self.headers['x-observation-id']] = body.decode()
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
        hcm['preserve_external_request_id'] = True
        hcm['access_log'][0]['typed_config']['log_format']['text_format_source']['inline_string'] = (
            'id=%REQ(X-OBSERVATION-ID)% status=%RESPONSE_CODE% duration_ms=%DURATION%\n')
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
        level, component = PROFILES[profile]
        source = (ROOT / ('base-sha.txt' if variant == 'baseline' else 'fixed-sha.txt')).read_text().strip()
        dump(out / 'identity.json', dict(source=source, wasm_sha256=sha(wasm.read_bytes()), image=IMAGE, plugin=CONFIG,
                                         level=level, component=component, encoder_fault_injected=encoder))
        docker('run', '-d', '--name', name, '--cpus', '1', '--memory', '768m',
               '-p', '127.0.0.1::10000', '-p', '127.0.0.1::10001', '-p', '127.0.0.1::15000',
               '-v', f'{out}:/lab:ro', '-v', f'{wasm}:/plugin.wasm:ro', '--entrypoint', '/usr/local/bin/envoy',
               IMAGE, '-c', '/lab/envoy.json', '--concurrency', '1', '--log-level', level,
               '--file-flush-interval-msec', '100', *(['--component-log-level', component] if component else []))
        ports = [int(docker('port', name, f'{p}/tcp').rsplit(':', 1)[1]) for p in (10000, 10001, 15000)]
        for _ in range(1600):
            try:
                if request(ports[2], 'GET', '/ready')[0] == 200:
                    break
            except OSError:
                pass
            time.sleep(.1)
        else:
            raise RuntimeError('Envoy readiness timeout')

        cases = ('short',) if encoder else FIXTURES
        for case in cases:
            body = json.dumps(FIXTURES[case], separators=(',', ':'), sort_keys=True).encode()
            for route, port in zip(('plugin', 'bypass'), ports):
                for rep in range(3):
                    ident = f'{case}-{route}-{rep}'
                    request_id = str(uuid.uuid5(uuid.NAMESPACE_URL, ident))
                    started = time.perf_counter()
                    status, headers, response = request(port, 'POST', '/v1/chat/completions', body,
                                                       {'content-type': 'application/json', 'x-observation-id': ident,
                                                        'x-request-id': request_id})
                    elapsed = (time.perf_counter() - started) * 1000
                    seen = received.get(ident)
                    if not encoder and route == 'plugin' and case in ('over', 'plain-48'):
                        assert status == 400 and seen is None and json.loads(response)['error']['code'] == 'context_length_exceeded', (ident, status)
                    else:
                        assert status == 200 and seen == body.decode(), (ident, status, seen)
                    rows.append(dict(id=ident, request_id=request_id, route=route, case=case, status=status, headers=headers,
                                     request_sha256=sha(body), upstream=seen, upstream_sha256=sha(seen.encode()) if seen else None,
                                     response=response.decode(), response_sha256=sha(response), elapsed_ms=elapsed))
        stats = request(ports[2], 'GET', '/stats?filter=wasm')[2].decode()
        (out / 'wasm-stats.txt').write_text(stats)
        probes = [int(line.rsplit(':', 1)[1]) for line in stats.splitlines()
                  if re.search(r'\.(crash|crash_total|rebuild_.*total|worker_fail_open_skip_total):', line)]
        assert probes and not any(probes), probes
    finally:
        dump(out / 'results.json', rows)
        try:
            if docker('ps', '-a', '--filter', f'name=^/{name}$', '--format', '{{.Names}}'):
                try:
                    time.sleep(.25)
                    docker('logs', name)
                    for stream in ('stdout', 'stderr'):
                        (out / f'envoy-{stream}.log').write_text(commands[-1][stream])
                finally:
                    docker('rm', '-f', name)
            absent = not docker('ps', '-a', '--filter', f'name=^/{name}$', '--format', '{{.Names}}')
        finally:
            upstream.shutdown()
            upstream.server_close()
            worker.join(5)
            dump(out / 'commands.json', [{k: v for k, v in call.items() if k not in ('stdout', 'stderr')}
                                        if call['argv'][1] == 'logs' else call for call in commands])
        closed = []
        for port in ports + [upstream.server_port]:
            with socket.socket() as conn:
                conn.settimeout(.25)
                closed.append(conn.connect_ex(('127.0.0.1', port)) != 0)
        assert absent and all(closed) and not worker.is_alive()
        dump(out / 'cleanup.json', dict(container_absent=absent, ports_closed=closed, upstream_thread_stopped=not worker.is_alive()))
    result = check_logs(out, rows, variant, profile, encoder)
    dump(out / 'results.json', rows)
    print(out.name, result['counts'], 'stage bytes', result['stage_bytes'], flush=True)
    return out


def scheduled(modules, scope):
    normal = [(modules, variant, profile, n) for n in (1, 2) for profile in PROFILES for variant in ('baseline', 'fixed')]
    control = [(modules, variant, profile, 1, True) for profile in ('warning', 'info') for variant in ('baseline', 'fixed')]
    if scope == 'normal':
        return normal
    if scope == 'encoder':
        return control
    return normal + control


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('modules', type=Path)
    parser.add_argument('--scope', choices=('normal', 'encoder', 'all'), default='all')
    parser.add_argument('--jobs', type=int, default=3)
    args = parser.parse_args()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
        jobs = [pool.submit(run, *job) for job in scheduled(args.modules.resolve(), args.scope)]
        failures = []
        for job in concurrent.futures.as_completed(jobs):
            try:
                job.result()
            except Exception as error:
                failures.append(error)
                print(f'{type(error).__name__}: {error}', flush=True)
        if failures:
            raise RuntimeError(f'{len(failures)} gateway instances failed') from failures[0]
