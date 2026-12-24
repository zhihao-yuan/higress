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
BODY = b'{"error":{"message":"The gateway could not find the requested prompt template.","type":"invalid_request_error","code":"unknown_template"}}'
DETAIL = 'ai-prompt-template.unknown_template'
METRIC = 'ai_prompt_template_unknown_template_total'
FORMATTED = b'{"formatted":"fixture"}'
FIXTURES = json.loads((ROOT / 'template_lookup.json').read_text())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':'))


def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')


def request(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=25)
    try:
        conn.request(method, path, body, headers or {})
        response = conn.getresponse()
        selected = {k.lower(): v for k, v in response.getheaders() if k.lower() in ('content-type', 'content-length')}
        return response.status, selected, response.read()
    finally:
        conn.close()


def make_envoy(upstream_port):
    envoy = json.loads((ROOT / 'envoy-template.json').read_text())
    listener = envoy['static_resources']['listeners'][0]
    proto_hcm = listener['filter_chains'][0]['filters'][0]['typed_config']
    wasm_filter, router = proto_hcm['http_filters']
    layout = {name: ([('template', name)], None) for name in FIXTURES['configs']}
    layout['bypass'] = ([], None)
    for order in ('formatter-first', 'template-first'):
        for rule in ('matching', 'nonmatching'):
            chain = [('formatter', rule), ('template', 'default')]
            if order == 'template-first':
                chain.reverse()
            layout[f'{order}-{rule}'] = (chain, rule)

    def filter_config(plugin, group):
        obj = copy.deepcopy(wasm_filter)
        cfg = obj['typed_config']['config']
        if plugin == 'template':
            value = FIXTURES['configs'][group]
        else:
            value = {'rules': [{'match': {'statuscode': '400' if group == 'matching' else '418', 'responsebody': BODY.decode()},
                                'replace': {'statuscode': '409', 'responsebody': FORMATTED.decode()}}],
                     'set_header': [{'content-type': 'application/json'}]}
        cfg['name'] = cfg['root_id'] = f'{plugin}-{group}'
        cfg['vm_config']['vm_id'] = plugin
        cfg['vm_config']['code']['local']['filename'] = f'/{plugin}.wasm'
        cfg['configuration']['value'] = compact(value)
        return obj

    listeners = []
    for i, (key, (chain, rule)) in enumerate(layout.items()):
        item = copy.deepcopy(listener)
        item['name'] = key
        item['address']['socket_address']['port_value'] = 10000 + i
        hcm = item['filter_chains'][0]['filters'][0]['typed_config']
        hcm['stat_prefix'] = key
        hcm['preserve_external_request_id'] = True
        hcm['http_filters'] = [filter_config(*x) for x in chain] + [router]
        hcm['access_log'][0]['typed_config']['log_format']['text_format_source']['inline_string'] = (
            'id=%REQ(X-OBSERVATION-ID)% status=%RESPONSE_CODE% detail=%RESPONSE_CODE_DETAILS%\n')
        if rule:
            hcm['route_config']['virtual_hosts'][0]['routes'].insert(0, {
                'match': {'path': '/formatter-control'},
                'direct_response': {'status': 400, 'body': {'inline_string': BODY.decode()}},
            })
        listeners.append(item)
    envoy['static_resources']['listeners'] = listeners
    endpoint = envoy['static_resources']['clusters'][0]['load_assignment']['endpoints'][0]['lb_endpoints'][0]
    endpoint['endpoint']['address']['socket_address']['port_value'] = upstream_port
    return envoy, layout


def run(modules, variant, n):
    out = ROOT / 'runtime' / f'{variant}-{n}'
    out.mkdir(parents=True, exist_ok=False)
    name = 'higress-5564-' + uuid.uuid4().hex[:10]
    commands, rows, received, ports = [], [], {}, []

    def docker(*args):
        cmd = ['docker', *args]
        proc = subprocess.run(cmd, text=True, capture_output=True, timeout=100)
        commands.append(dict(argv=cmd, code=proc.returncode, stdout=proc.stdout, stderr=proc.stderr))
        proc.check_returncode()
        return proc.stdout.strip()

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
            received[self.headers['x-observation-id']] = body
            reply = b'{"upstream":"received"}' if body else b'{"upstream":"body-required"}'
            self.send_response(200 if body else 422)
            self.send_header('content-type', 'application/json')
            self.send_header('content-length', str(len(reply)))
            self.end_headers()
            self.wfile.write(reply)

    upstream = ThreadingHTTPServer(('0.0.0.0', 0), Echo)
    worker = threading.Thread(target=upstream.serve_forever, daemon=True)
    worker.start()
    try:
        envoy, layout = make_envoy(upstream.server_port)
        dump(out / 'envoy.json', envoy)
        dump(out / 'filter-order.json', layout)
        mod = modules / f'{variant}.wasm'
        formatter = modules / 'formatter.wasm'
        source = (ROOT / ('base-sha.txt' if variant == 'baseline' else 'fixed-sha.txt')).read_text().strip()
        dump(out / 'identity.json', dict(source=source, image=IMAGE, wasm_sha256=sha(mod.read_bytes()),
                                         formatter_sha256=sha(formatter.read_bytes())))
        internal_ports = [*range(10000, 10000 + len(layout)), 15000]
        publish = [arg for port in internal_ports for arg in ('-p', f'127.0.0.1::{port}')]
        docker('run', '-d', '--name', name, '--cpus', '1', '--memory', '768m', *publish,
               '-v', f'{out}:/lab:ro', '-v', f'{mod}:/template.wasm:ro', '-v', f'{formatter}:/formatter.wasm:ro',
               '--entrypoint', '/usr/local/bin/envoy', IMAGE, '-c', '/lab/envoy.json', '--concurrency', '1',
               '--log-level', 'info', '--file-flush-interval-msec', '100')
        ports = [int(docker('port', name, f'{port}/tcp').rsplit(':', 1)[1]) for port in internal_ports]
        by_route = dict(zip(layout, ports))
        admin = ports[-1]
        for _ in range(1600):
            try:
                if request(admin, 'GET', '/ready')[0] == 200:
                    break
            except OSError:
                pass
            time.sleep(.1)
        else:
            raise RuntimeError('Envoy readiness timeout')

        def metric():
            _, _, data = request(admin, 'GET', f'/stats?filter={METRIC}')
            lines = data.decode().splitlines()
            for line in lines:
                assert line.rsplit(':', 1)[0].endswith(METRIC), line
            return dict(value=sum(int(line.rsplit(':', 1)[1]) for line in lines), raw=lines)

        initial = metric()
        assert initial['value'] == 0
        if variant == 'fixed':
            assert initial['raw'], initial

        def send(case, route, control=False):
            ident = f'{route}-{case["name"]}'
            request_id = str(uuid.uuid5(uuid.NAMESPACE_URL, ident))
            raw = case['body'].encode()
            headers = {'content-type': 'application/json', 'x-observation-id': ident, 'x-request-id': request_id}
            if 'enable' in case:
                headers['template-enable'] = case['enable']
            before = metric()
            path = '/formatter-control' if control else '/v1/chat/completions'
            status, selected, body = request(by_route[route], 'POST', path, raw, headers)
            seen = received.get(ident)
            after = metric()
            local = route != 'bypass' and 'missing_name' in case and variant == 'fixed'
            assert after['value'] - before['value'] == int(local), (ident, before, after)
            if control:
                assert seen is None and (status, body) in ((400, BODY), (409, FORMATTED)), (ident, status, body, seen)
            elif local:
                assert seen is None and selected.get('content-type') == 'application/json', (ident, seen, selected)
                assert (status, body) in ((400, BODY), (409, FORMATTED)), (ident, status, body)
                if not route.endswith('-matching'):
                    assert (status, body) == (400, BODY), (ident, status, body)
            else:
                want = raw if route == 'bypass' else case.get('forward', '').encode()
                want_status = 200 if want else 422
                assert seen == want and status == want_status, (ident, status, seen, want)
            rows.append(dict(id=ident, request_id=request_id, case=case['name'], route=route, status=status,
                             request=raw.decode(), request_sha256=sha(raw), request_headers=headers,
                             headers=selected, reply=body.decode(), reply_sha256=sha(body),
                             upstream=None if seen is None else seen.decode(), upstream_count=int(seen is not None),
                             upstream_sha256=None if seen is None else sha(seen), metric_before=before,
                             metric_after=after, rejected_by_template=local, control=control))

        for case in FIXTURES['cases']:
            send(case, case['config'])
            send(case, 'bypass')
        for route, (_, rule) in layout.items():
            if not rule:
                continue
            send(dict(name='unknown', body='{"template":"retired","properties":{}}', missing_name='retired'), route)
            send(dict(name='positive-control', body='{"model":"fixture-chat"}'), route, control=True)
        stats = request(admin, 'GET', '/stats?filter=wasm')[2].decode()
        (out / 'wasm-stats.txt').write_text(stats)
        probes = [int(line.rsplit(':', 1)[1]) for line in stats.splitlines()
                  if re.search(r'\.(crash|crash_total|rebuild_.*total|worker_fail_open_skip_total):', line)]
        assert probes and not any(probes), probes
        dump(out / 'counter.json', {'before': initial, 'after': metric()})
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
        dump(out / 'cleanup.json', dict(container_absent=absent, ports_closed=closed, upstream_thread_stopped=not worker.is_alive()))
        assert absent and all(closed) and not worker.is_alive()

    logs = '\n'.join((out / f'envoy-{stream}.log').read_text() for stream in ('stdout', 'stderr'))
    access = {ident: (int(status), detail) for ident, status, detail in
              re.findall(r'^id=([^ ]+) status=(\d+) detail=([^\n]+)$', logs, re.M)}
    assert len(access) == len(rows)
    warn = [line for line in logs.splitlines() if '[warning][wasm]' in line and 'unknown prompt template ' in line]
    expected_warns = sum(row['rejected_by_template'] for row in rows)
    assert len(warn) == expected_warns, (out, warn, expected_warns)
    for row in rows:
        status, detail = access[row['id']]
        assert status == row['status']
        row['response_code_detail'] = detail
        if row['rejected_by_template']:
            group = row['route'] if row['route'] in FIXTURES['configs'] else 'default'
            assert detail == f'via_wasm::template-{group}::{DETAIL}', (out, row)
            row['originating_detail'] = DETAIL
            log = next(line for line in warn if row['request_id'] in line)
            case = next(c for c in FIXTURES['cases'] if c['name'] == row['case'])
            expected_name = json.dumps(case['missing_name'], ensure_ascii=False)
            assert log.endswith(f'unknown prompt template {expected_name}'), log
    dump(out / 'results.json', rows)
    print(out.name, len(rows), 'requests, rejections', expected_warns, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('modules', type=Path)
    parser.add_argument('--jobs', type=int, default=2)
    args = parser.parse_args()
    assert len(BODY) == 138 and sha(BODY) == '7246169ab4f15504f6630f6443e108bc3ef91648a700d3e6a843886595b80891'
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
        jobs = [pool.submit(run, args.modules.resolve(), variant, n) for n in (1, 2) for variant in ('baseline', 'fixed')]
        for job in concurrent.futures.as_completed(jobs):
            job.result()
