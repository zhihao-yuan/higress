"""Extend the unchanged baseline runner with review-specific inputs and logging."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
s = (ROOT/'observe-base.py').read_text()
s = s.replace('import argparse', 'import argparse\nfrom datetime import datetime, timezone')
s = s.replace('def run(plugin, label):', 'def run(plugin, label, level="info", component=None):')
s = s.replace('ROOT / "artifacts"', 'ROOT.parent / "artifacts"')
s = s.replace('ROOT / "envoy-template.json"', 'ROOT.parent / "envoy-template.json"')
start = s.index('    calls, received, rows, ports')
s = s[:start] + '''    if plugin == "ai-context-limit":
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
''' + s[start:]
s = s.replace('"--log-level","info","--file-flush-interval-msec","100")', '"--log-level",level,"--file-flush-interval-msec","100", *(["--component-log-level",component] if component else []))')
s = s.replace('        for case, obj, extra_headers in fixtures:', '        traffic_start = datetime.now(timezone.utc).isoformat().replace("+00:00","Z")\n        for case, obj, extra_headers in fixtures:')
s = s.replace('json.dumps(obj, separators=(",", ":"))', 'json.dumps(obj, separators=(",", ":"),sort_keys=True)')
s = s.replace('                    status, reply = request(', '                    started = time.perf_counter()\n                    status, reply = request(')
s = s.replace('rows.append(dict(case=case, route=route, status=status, sent=body, upstream=seen, reply=reply.decode()))', 'rows.append(dict(case=case, route=route, status=status, sent=body, upstream=seen, reply=reply.decode(), elapsed_ms=(time.perf_counter()-started)*1000))')
s = s.replace('case == "over":', 'case in ("over", "plain-48"):')
s = s.replace('case == "missing":', 'case in ("missing", "empty-with-properties", "null-with-properties", "missing-null-properties"):')
s = s.replace('        if created:\n            docker("logs",container)', '        if created:\n            time.sleep(.2)\n            if traffic_start:\n                docker("logs","--since",traffic_start,container)\n                (out / "traffic.log").write_text(calls[-1]["stdout"] + calls[-1]["stderr"])\n            docker("logs",container)')
start=s.index('    if plugin == "ai-context-limit":\n        lines =')
end=s.index('    print(f"{plugin}',start)
s=s[:start]+'''    traffic = (out / "traffic.log").read_text().splitlines()
    phases = ("body_received", "extract_done", "encode_done")
    phase_counts = {phase:sum("[aicl] "+phase in row for row in traffic) for phase in phases}
    save(out/"phase-logs.json", {"phase_counts":phase_counts,"all_traffic_lines":len(traffic),"aicl_lines":sum("[aicl]" in x for x in traffic),"blocked_lines":sum("blocked: estimated" in x for x in traffic),"stage_lines":sum(phase_counts.values()),"aicl_utf8_bytes_including_newlines":sum(len(x.encode())+1 for x in traffic if "[aicl]" in x),"log_level":level,"component":component})
''' + s[end:]
s = s.replace('    args = parser.parse_args()', '    parser.add_argument("--level",default="info")\n    parser.add_argument("--component")\n    args = parser.parse_args()')
s = s.replace('run(args.plugin,args.label)', 'run(args.plugin,args.label,args.level,args.component)')
(ROOT/'observe-review.py').write_text(s)
