"""Run the approved transformer fixtures through the pinned Envoy Wasm host."""
import argparse
import copy
import hashlib
import http.client
import json
import re
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

IMAGE = "higress-registry.cn-hangzhou.cr.aliyuncs.com/higress/gateway@sha256:a82de493902012ce6b555ecb2244156f3c73824474d67549144a7efa334d0299"


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def compact(body):
    # Remove only JSON whitespace outside strings. Preserve all raw tokens.
    return re.sub(rb'"(?:\\.|[^"\\])*"|[ \t\r\n]+', lambda m: m[0] if m[0].startswith(b'"') else b"", body)


def rename_rule(source, target):
    return {"oldKey": source, "newKey": target}


def precision_plan(variant):
    rules = [
        {
            "operate": "rename",
            "body": [rename_rule("old", "renamed"), rename_rule("absent", "missingRename")],
        },
        {
            "operate": "map", "mapSource": "body",
            "body": [{"fromKey": "old", "toKey": "copied"}, {"fromKey": "absent", "toKey": "missingCopy"}],
        },
        {
            "operate": "map", "mapSource": "headers",
            "body": [{"fromKey": "X-Fragment-Control", "toKey": "fromHeader"}],
        },
        {
            "operate": "append",
            "body": [
                {"key": key, "appendValue": "1"} for key in ("arr", "obj", "empty", "nullValue", "new")
            ] + [{"key": "configured", "appendValue": "9007199254740993", "value_type": "number"}],
        },
    ]
    cases = [
        (
            "rename-map-large",
            '{"old":9007199254740993}',
            '"renamed":9007199254740993,"copied":9007199254740993',
            '"renamed":9007199254740992,"copied":9007199254740992',
        ),
        (
            "rename-map-lexical",
            r'{"old":{"z":[-9007199254740993,1.0,1e3,"\u0061"],"a":2}}',
            r'"renamed":{"z":[-9007199254740993,1.0,1e3,"\u0061"],"a":2},"copied":{"z":[-9007199254740993,1.0,1e3,"\u0061"],"a":2}',
            '"renamed":{"a":2,"z":[-9007199254740992,1,1000,"a"]},"copied":{"a":2,"z":[-9007199254740992,1,1000,"a"]}',
        ),
        (
            "append-array",
            r'{"arr":[9007199254740993,1.0,1e3,{"z":1,"a":2},"\u0061"]}',
            r'"arr":[9007199254740993,1.0,1e3,{"z":1,"a":2},"\u0061","1"]',
            '"arr":[9007199254740992,1,1000,{"a":2,"z":1},"a","1"]',
        ),
        (
            "append-string",
            '{"obj":"abc"}',
            '"obj":["abc","1"]',
            '"obj":["abc","1"]',
        ),
        (
            "append-object",
            '{"obj":{"z":9007199254740993,"a":1,"a":2}}',
            '"obj":[{"z":9007199254740993,"a":1,"a":2},"1"]',
            '"obj":[{"a":1,"z":9007199254740992},"1"]',
        ),
        (
            "append-controls",
            '{"empty":[ ],"nullValue":null,"configured":["existing"]}',
            '"empty":["1"],"nullValue":[null,"1"],"configured":["existing",9007199254740992]',
            '"empty":["1"],"nullValue":[null,"1"],"configured":["existing",9007199254740992]',
        ),
    ]
    missing_append_values = {
        "arr": '"1"', "obj": '"1"', "empty": '"1"', "nullValue": '"1"', "new": '"1"',
        "configured": "9007199254740992",
    }

    def output(raw, fields):
        existing = json.loads(raw)
        missing = [f'"{key}":{value}' for key, value in missing_append_values.items() if key not in existing]
        return ("{" + ",".join((fields, '"fromHeader":["from-header"]', *missing)) + "}").encode()

    fixtures = [
        (name, "application/json", raw.encode(),
         output(raw, before if variant == "baseline" else fixed))
        for name, raw, fixed, before in cases
    ]
    if variant == "combined":
        rules.append({"operate": "dedupe", "body": [
            {"key": "values", "strategy": "RETAIN_UNIQUE"},
            {"key": "nulls", "strategy": "RETAIN_UNIQUE"},
        ]})
        raw = '{"old":9007199254740993,"arr":[9007199254740993],"values":[1e1000,2e1000,0,0.0],"nulls":[null,null]}'
        fields = '"arr":[9007199254740993,"1"],"values":[1e1000,2e1000,0],"nulls":null,"renamed":9007199254740993,"copied":9007199254740993'
        fixtures.append(("precision-and-dedupe", "application/json", raw.encode(), output(raw, fields)))
    return {"reroute": False, "reqRules": rules, "respRules": rules}, fixtures


def fixture_plan(kind, variant):
    if kind == "precision":
        return precision_plan(variant)
    fixed = variant != "baseline"
    if kind == "rename":
        body = [rename_rule("label", "label"), rename_rule("absent", "absent"),
                rename_rule("old", "target"), rename_rule("Q", "q")]
        req = {
            "operate": "rename", "body": body,
            "headers": [rename_rule("X-Client-Id", "x-client-id"), rename_rule("X-Old", "X-Target")],
            "querys": [rename_rule("stay", "stay"), rename_rule("Q", "q"), rename_rule("old", "target")],
        }
        resp = {"operate": "rename", "body": body, "headers": [rename_rule("X-Trace-Id", "x-trace-id")]}
        return {"reroute": False, "reqRules": [req], "respRules": [resp]}, [
            ("json", "application/json", b'{"label":{"n":9007199254740993},"old":1,"target":2}',
             b'{"label":{"n":9007199254740993},"target":1}' if fixed else b'{"target":1}'),
            ("form", "application/x-www-form-urlencoded", b"label=stay&old=1&target=keep&Q=case",
             b"label=stay&target=keep&target=1&q=case" if fixed else b"target=keep&target=1&q=case"),
        ]
    vals = [
        ("types", "RETAIN_UNIQUE", '[1,"1",null,""]', '[1,"1",null,""]', '[1,null]'),
        ("equivalent", "RETAIN_UNIQUE", "[1.0,1,1e0,1.50,15e-1]", "[1.0,1.50]", "[1,1.5]"),
        ("adjacent", "RETAIN_UNIQUE", "[9007199254740992,9007199254740993]", "[9007199254740992,9007199254740993]", "[9007199254740992,9007199254740992]"),
        ("exponents", "RETAIN_UNIQUE", "[1e1000,10e999,2e1000]", "[1e1000,2e1000]", "+Inf"),
        ("single-exponent", "RETAIN_UNIQUE", "[1e400]", "1e400", "+Inf"),
        ("zero", "RETAIN_UNIQUE", "[-0,0]", "-0", "[-0,0]"),
        ("objects", "RETAIN_UNIQUE", '[{"z":1,"a":2},{"a":2,"z":1}]', '{"z":1,"a":2}', '[{"a":2,"z":1},{"a":2,"z":1}]'),
        ("nested-duplicates", "RETAIN_UNIQUE", r'[{"outer":[{"a":1,"\u0061":2}]},{"outer":[{"a":1}]}]',
         r'[{"outer":[{"a":1,"\u0061":2}]},{"outer":[{"a":1}]}]', '[{"outer":[{"a":1}]},{"outer":[{"a":1}]}]'),
        ("unique-null", "RETAIN_UNIQUE", "[null,null]", "null", "[null,null]"),
        ("first-null", "RETAIN_FIRST", "[null,1]", "null", "[null,1]"),
        ("last-null", "RETAIN_LAST", "[1,null]", "null", "[1,null]"),
        ("first-raw", "RETAIN_FIRST", '[{"z":1.0,"a":9007199254740993},0]', '{"z":1.0,"a":9007199254740993}', '{"a":9007199254740992,"z":1}'),
        ("last-raw", "RETAIN_LAST", '[0,{"z":1.0,"a":9007199254740993}]', '{"z":1.0,"a":9007199254740993}', '{"a":9007199254740992,"z":1}'),
    ]
    rules = [{"operate": "dedupe", "body": [{"key": "v", "strategy": strategy}]} for strategy in (
        "RETAIN_UNIQUE", "RETAIN_FIRST", "RETAIN_LAST"
    )]
    for rule in rules:
        strategy = rule["body"][0]["strategy"]
        rule["body"] = [{"key": name, "strategy": strategy} for name, wanted, *_ in vals if strategy == wanted]
    if variant == "combined":
        # Exercise rename/map from the existing #5430 head next to #5432.
        rules = [
            {"operate": "rename", "body": [rename_rule("source", "renamed")]},
            {"operate": "map", "mapSource": "body", "body": [{"fromKey": "source", "toKey": "copied"}]},
            *rules,
        ]
    def wrap(key, value, expected):
        extra = ""
        if variant == "combined":
            extra = ',"renamed":9007199254740993,"copied":9007199254740993' if expected else ',"source":9007199254740993'
        return ('{"' + key + '":' + value + extra + "}").encode()
    return {"reroute": False, "reqRules": rules, "respRules": rules}, [
        (name, "application/json", wrap(name, data, False), wrap(name, after if fixed else before, True))
        for name, _, data, after, before in vals
    ]


def run(root, kind, variant, iteration):
    label = f"{variant}-{iteration}"
    out = root / "runtime" / label
    out.mkdir(parents=True)
    config, plan = fixture_plan(kind, variant)
    cases = {case[0]: case for case in plan}
    wasm = root / f"transformer-{variant}.wasm"
    identities = json.loads((root / "identities.json").read_text())
    sha256 = hashlib.sha256(wasm.read_bytes()).hexdigest()
    assert sha256 == identities[variant]["wasm_sha256"]
    requests, results, commands = {}, [], []
    ports = []
    container = f"transformer-{kind}-{label}-{time.time_ns()}"
    created = False

    def docker(*args):
        call = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=60)
        commands.append(dict(argv=["docker", *args], exit=call.returncode, stdout=call.stdout, stderr=call.stderr))
        call.check_returncode()
        return call.stdout.strip()

    class Fixture(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def do_POST(self):
            if self.headers.get("transfer-encoding", "").lower() == "chunked":
                chunks = []
                while size := int(self.rfile.readline().split(b";")[0], 16):
                    chunks.append(self.rfile.read(size))
                    assert self.rfile.read(2) == b"\r\n"
                while self.rfile.readline() not in (b"\r\n", b"\n", b""):
                    pass
                body = b"".join(chunks)
            else:
                body = self.rfile.read(int(self.headers.get("content-length", 0)))
            obs = self.headers["x-observation-id"]
            _, content_type, response, _ = cases[self.headers["x-fixture-case"]]
            requests[obs] = dict(path=self.path, headers=list(self.headers.items()), body=body.decode())
            self.send_response(200)
            self.send_header("content-type", content_type)
            self.send_header("x-trace-id", "trace-123")
            if kind == "precision":
                self.send_header("x-fragment-control", "from-header")
            self.send_header("content-length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)
            self.wfile.flush()

    server = ThreadingHTTPServer(("0.0.0.0", 0), Fixture)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()

    def request(port, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            connection.request(method, path, body, headers or {})
            response = connection.getresponse()
            return response.status, response.getheaders(), response.read()
        finally:
            connection.close()

    def values(headers, name):
        return [v for k, v in headers if k.lower() == name]

    try:
        cfg = json.loads((root / "envoy-template.json").read_text())
        resources = cfg["static_resources"]
        listener = resources["listeners"][0]
        hcm = listener["filter_chains"][0]["filters"][0]["typed_config"]
        wasm_filter = hcm["http_filters"][0]["typed_config"]["config"]
        wasm_filter.update(name="transformer")
        wasm_filter["vm_config"].update(vm_id=container)
        wasm_filter["vm_config"]["code"]["local"]["filename"] = "/module.wasm"
        wasm_filter["configuration"]["value"] = json.dumps(config)
        bypass = copy.deepcopy(listener)
        bypass["name"] = "bypass"
        bypass["address"]["socket_address"]["port_value"] = 10001
        bypass["filter_chains"][0]["filters"][0]["typed_config"]["http_filters"] = hcm["http_filters"][-1:]
        resources["listeners"].append(bypass)
        cluster = resources["clusters"][0]
        cluster["load_assignment"]["endpoints"][0]["lb_endpoints"][0]["endpoint"]["address"]["socket_address"]["port_value"] = server.server_port
        save(out / "envoy.json", cfg)
        save(out / "plugin-config.json", config)
        save(out / "identity.json", dict(identities[variant], image=IMAGE))
        docker(
            "run", "-d", "--name", container, "--cpus", "1", "--memory", "768m",
            "-p", "127.0.0.1::10000", "-p", "127.0.0.1::10001", "-p", "127.0.0.1::15000",
            "-v", f"{out / 'envoy.json'}:/envoy.json:ro", "-v", f"{wasm}:/module.wasm:ro",
            "--entrypoint", "/usr/local/bin/envoy", IMAGE, "-c", "/envoy.json", "--concurrency", "1", "--log-level", "info",
        )
        created = True
        ports = [int(docker("port", container, f"{p}/tcp").rsplit(":", 1)[1]) for p in (10000, 10001, 15000)]
        for _ in range(100):
            try:
                if request(ports[2], "GET", "/ready")[0] == 200:
                    break
            except OSError:
                pass
            time.sleep(0.1)
        else:
            raise RuntimeError("Envoy did not become ready")

        for case, content_type, raw, want in plan:
            for route, port in zip(("plugin", "bypass"), ports):
                for repetition in range(3):
                    obs = f"{case}-{route}-{repetition}"
                    path = "/check?stay=yes&Q=case&old=1&target=keep"
                    sent = {"content-type": content_type, "x-observation-id": obs, "x-fixture-case": case,
                            "x-client-id": "client-123", "x-old": "1", "x-target": "keep"}
                    if kind == "precision":
                        sent["x-fragment-control"] = "from-header"
                    status, returned_headers, returned = request(port, "POST", path, raw, sent)
                    assert status == 200, (obs, status, returned)
                    upstream = requests[obs]
                    seen = upstream["body"].encode()
                    result = dict(case=case, route=route, status=status, path=path, request_headers=sent,
                                  request_body=raw.decode(), upstream=upstream, response_headers=returned_headers,
                                  response_body=returned.decode(), response_sha256=hashlib.sha256(returned).hexdigest())
                    results.append(result)
                    if route == "bypass":
                        assert seen == raw == returned, result
                        assert values(returned_headers, "x-trace-id") == ["trace-123"], result
                    elif kind == "rename":
                        fixed = variant != "baseline"
                        assert values(upstream["headers"], "x-client-id") == (["client-123"] if fixed else []), result
                        assert not values(upstream["headers"], "x-old"), result
                        assert ",".join(values(upstream["headers"], "x-target")).replace(" ", "") == "keep,1", result
                        query = {"q": ["case"], "target": ["keep", "1"]}
                        if fixed:
                            query["stay"] = ["yes"]
                        assert parse_qs(urlsplit(upstream["path"]).query) == query, result
                        assert values(returned_headers, "x-trace-id") == (["trace-123"] if fixed else []), result
                        if case == "json":
                            assert compact(seen) == compact(want) == compact(returned), result
                        else:
                            assert parse_qs(seen.decode()) == parse_qs(want.decode()), result
                            assert returned == raw, result
                    else:
                        assert compact(seen) == compact(want) == compact(returned), result
        stats = request(ports[2], "GET", "/stats?filter=wasm")[2].decode()
        (out / "stats.txt").write_text(stats)
        for suffix in ("crash_total", "rebuild_total", "worker_fail_open_skip_total", "worker_uninitialized"):
            counts = re.findall(r"\." + suffix + r": (\d+)", stats)
            assert counts and all(x == "0" for x in counts), (suffix, counts)
        print(kind, label, len(results), "requests checked", flush=True)
    finally:
        save(out / "results.json", results)
        try:
            if created:
                logs = docker("logs", container)
                (out / "envoy.log").write_text(logs + "\n")
        finally:
            if created:
                docker("rm", "-f", container)
            server.shutdown()
            server.server_close()
            worker.join(5)
            closed = []
            for port in (*ports, server.server_port):
                with socket.create_server(("127.0.0.1", 0)) as probe:
                    closed.append(probe.connect_ex(("127.0.0.1", port)) != 0)
            removed = not docker("ps", "-a", "--filter", f"name=^/{container}$", "--format", "{{.Names}}")
            save(out / "commands.json", commands)
            save(out / "cleanup.json", dict(container_absent=removed, ports_closed=closed, thread_stopped=not worker.is_alive()))
            assert removed and all(closed) and not worker.is_alive()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("kind", choices=("rename", "dedupe", "precision"))
    parser.add_argument("variant", choices=("baseline", "fixed", "combined"))
    parser.add_argument("iteration", type=int)
    args = parser.parse_args()
    run(args.root.resolve(), args.kind, args.variant, args.iteration)
