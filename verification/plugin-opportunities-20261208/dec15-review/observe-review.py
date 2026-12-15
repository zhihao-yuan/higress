import argparse
from datetime import datetime, timezone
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
IMAGE = "higress-registry.cn-hangzhou.cr.aliyuncs.com/higress/gateway@sha256:a82de493902012ce6b555ecb2244156f3c73824474d67549144a7efa334d0299"
SOURCE = "fb29bf5e478dbfab41ae1cb81af0aa338b2dcc51"

def save(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")

def request(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request(method, path, body, headers or {})
        response = conn.getresponse()
        return response.status, response.read()
    finally:
        conn.close()

def run(plugin, label, level="info", component=None):
    out = ROOT / "runtime" / plugin / label
    out.mkdir(parents=True)
    wasm = ROOT.parent / "artifacts" / (plugin + ".wasm")
    config = {"max_context_tokens": 128, "buffer_ratio": 1} if plugin == "ai-context-limit" else {
        "templates": [{"name":"summary", "template":{"model":"fixture-chat", "messages":[{"role":"user","content":"Summarize {{topic}}."}]}}],
    }
    if plugin == "ai-context-limit":
        fixtures = [
            ("short", {"model":"fixture-chat","messages":[{"role":"user","content":"Summarize status."}]}, {}),
            ("over", {"model":"fixture-chat","messages":[{"role":"user","content":"Summarize this note. " * 180}]}, {}),
        ]
    else:
        fixtures = [
            ("known", {"template":"summary","properties":{"topic":"the plan"}}, {}),
            ("missing", {"template":"retired-summary","properties":{"topic":"the plan"}}, {}),
            ("disabled", {"template":"retired-summary","properties":{"topic":"the plan"}}, {"template-enable":"false"}),
            ("direct", {"model":"fixture-chat","messages":[{"role":"user","content":"Summarize status."}]}, {}),
        ]
    if plugin == "ai-context-limit":
        fixtures.extend([
            ("plain-48", {"model":"fixture-chat","messages":[{"role":["user","assistant"][i%2],"content":"Compare the support request and summarize the next steps. "*12} for i in range(48)]}, {}),
            ("multimodal", {"messages":[{"role":"user","content":[{"type":"text","text":"PREFIX"},{"type":"image_url","image_url":{"url":"https://invalid.test/image"}}]}]}, {}),
        ])
    else:
        fixtures.extend([
            ("missing-no-properties", {"template":"retired-summary"}, {}),
            ("empty-no-properties", {"template":""}, {}),
            ("null-no-properties", {"template":None}, {}),
            ("empty-with-properties", {"template":"","properties":{}}, {}),
            ("null-with-properties", {"template":None,"properties":{}}, {}),
            ("missing-null-properties", {"template":"retired-summary","properties":None}, {}),
            ("properties-without-template", {"properties":{}}, {}),
        ])
    traffic_start = None
    calls, received, rows, ports = [], {}, [], []
    created = False
    container = "higress-plugin-observe-" + uuid.uuid4().hex[:12]

    def docker(*args):
        call = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=45)
        calls.append(dict(argv=["docker", *args], code=call.returncode, stdout=call.stdout, stderr=call.stderr))
        call.check_returncode()
        return call.stdout.strip()

    class Echo(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            if self.headers.get("transfer-encoding", "").lower() == "chunked":
                data = bytearray()
                while True:
                    size = int(self.rfile.readline().split(b";")[0], 16)
                    if size == 0:
                        while self.rfile.readline() not in (b"\r\n", b"\n", b""):
                            pass
                        break
                    data.extend(self.rfile.read(size))
                    assert self.rfile.read(2) == b"\r\n"
                raw = bytes(data)
            else:
                raw = self.rfile.read(int(self.headers.get("content-length", "0")))
            received[self.headers["x-observation-id"]] = raw.decode()
            reply = b'{"upstream":"body-required"}' if not raw else b'{"upstream":"received"}'
            self.send_response(422 if not raw else 200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(reply)))
            self.end_headers()
            self.wfile.write(reply)

    upstream = ThreadingHTTPServer(("0.0.0.0", 0), Echo)
    worker = threading.Thread(target=upstream.serve_forever, daemon=True)
    worker.start()
    try:
        envoy = json.loads((ROOT.parent / "envoy-template.json").read_text())
        active = envoy["static_resources"]["listeners"][0]
        hcm = active["filter_chains"][0]["filters"][0]["typed_config"]
        wasm_config = hcm["http_filters"][0]["typed_config"]["config"]
        wasm_config["name"] = plugin
        wasm_config["vm_config"]["vm_id"] = container
        wasm_config["vm_config"]["code"]["local"]["filename"] = "/plugin.wasm"
        wasm_config["configuration"]["value"] = json.dumps(config)
        bypass = copy.deepcopy(active)
        bypass["name"] = "bypass"
        bypass["address"]["socket_address"]["port_value"] = 10001
        bypass["filter_chains"][0]["filters"][0]["typed_config"]["http_filters"] = hcm["http_filters"][-1:]
        envoy["static_resources"]["listeners"].append(bypass)
        envoy["static_resources"]["clusters"][0]["load_assignment"]["endpoints"][0]["lb_endpoints"][0]["endpoint"]["address"]["socket_address"]["port_value"] = upstream.server_port
        save(out / "envoy.json", envoy)
        save(out / "plugin-config.json", config)
        save(out / "identity.json", {"source": SOURCE, "module_sha256": hashlib.sha256(wasm.read_bytes()).hexdigest(), "image": IMAGE, "go": "go1.24.4"})
        docker("run","-d","--name",container,"--cpus","1","--memory","768m",
               "-p","127.0.0.1::10000","-p","127.0.0.1::10001","-p","127.0.0.1::15000",
               "-v",f"{out}:/lab:ro","-v",f"{wasm}:/plugin.wasm:ro","--entrypoint","/usr/local/bin/envoy",
               IMAGE,"-c","/lab/envoy.json","--concurrency","1","--log-level",level,"--file-flush-interval-msec","100", *(["--component-log-level",component] if component else []))
        created = True
        ports = [int(docker("port",container,f"{p}/tcp").rsplit(":",1)[1]) for p in (10000,10001,15000)]
        for _ in range(900):
            try:
                if request(ports[2], "GET", "/ready")[0] == 200:
                    break
            except OSError:
                pass
            time.sleep(.1)
        else:
            raise RuntimeError("gateway failed readiness")
        traffic_start = datetime.now(timezone.utc).isoformat().replace("+00:00","Z")
        for case, obj, extra_headers in fixtures:
            body = json.dumps(obj, separators=(",", ":"),sort_keys=True)
            for route, port in zip(("plugin", "bypass"), ports):
                for repetition in range(3):
                    ident = f"{case}-{route}-{repetition}"
                    started = time.perf_counter()
                    status, reply = request(port, "POST", "/v1/chat/completions", body.encode(),
                                            {"content-type":"application/json","x-observation-id":ident,**extra_headers})
                    seen = received.get(ident)
                    rows.append(dict(case=case, route=route, status=status, sent=body, upstream=seen, reply=reply.decode(), elapsed_ms=(time.perf_counter()-started)*1000))
                    if plugin == "ai-context-limit" and route == "plugin" and case in ("over", "plain-48"):
                        assert status == 400 and seen is None and json.loads(reply)["error"]["code"] == "context_length_exceeded", rows[-1]
                    elif plugin == "ai-prompt-template" and route == "plugin" and case == "known":
                        expected = {"model":"fixture-chat","messages":[{"role":"user","content":"Summarize the plan."}]}
                        assert status == 200 and json.loads(seen) == expected, rows[-1]
                    elif plugin == "ai-prompt-template" and route == "plugin" and case in ("missing", "empty-with-properties", "null-with-properties", "missing-null-properties"):
                        assert status == 422 and seen == "", rows[-1]
                    else:
                        assert status == 200 and seen == body, rows[-1]
        stats = request(ports[2],"GET","/stats?filter=wasm")[1].decode()
        (out / "stats.txt").write_text(stats)
        counters = [int(line.rsplit(":",1)[1]) for line in stats.splitlines()
                    if re.search(r"\.(crash|crash_total|rebuild_.*total|worker_fail_open_skip_total):",line)]
        assert counters and not any(counters), counters
    finally:
        save(out / "results.json", rows)
        if created:
            time.sleep(.2)
            if traffic_start:
                docker("logs","--since",traffic_start,container)
                (out / "traffic.log").write_text(calls[-1]["stdout"] + calls[-1]["stderr"])
            docker("logs",container)
            logs = calls[-1]["stdout"] + calls[-1]["stderr"]
            (out / "envoy.log").write_text(logs)
        existing = docker("ps","-a","--filter",f"name=^/{container}$","--format","{{.Names}}")
        if existing == container:
            docker("rm","-f",container)
        upstream.shutdown()
        upstream.server_close()
        worker.join(5)
        absent = not docker("ps","-a","--filter",f"name=^/{container}$","--format","{{.Names}}")
        closed = []
        for port in ports+[upstream.server_port]:
            with socket.socket() as conn:
                closed.append(conn.connect_ex(("127.0.0.1",port)) != 0)
        save(out / "cleanup.json",dict(container_absent=absent,ports_closed=closed,thread_stopped=not worker.is_alive()))
        save(out / "commands.json",calls)
        assert absent and all(closed) and not worker.is_alive()
    traffic = (out / "traffic.log").read_text().splitlines()
    phases = ("body_received", "extract_done", "encode_done")
    phase_counts = {phase:sum("[aicl] "+phase in row for row in traffic) for phase in phases}
    save(out/"phase-logs.json", {"phase_counts":phase_counts,"all_traffic_lines":len(traffic),"aicl_lines":sum("[aicl]" in x for x in traffic),"blocked_lines":sum("blocked: estimated" in x for x in traffic),"stage_lines":sum(phase_counts.values()),"aicl_utf8_bytes_including_newlines":sum(len(x.encode())+1 for x in traffic if "[aicl]" in x),"log_level":level,"component":component})
    print(f"{plugin} {label}: {len(rows)} requests checked", flush=True)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("plugin", choices=("ai-context-limit","ai-prompt-template"))
    parser.add_argument("label")
    parser.add_argument("--level",default="info")
    parser.add_argument("--component")
    args = parser.parse_args()
    run(args.plugin,args.label,args.level,args.component)
