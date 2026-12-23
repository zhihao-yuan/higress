import json
import math
import re
import statistics
from collections import defaultdict
from pathlib import Path

from run_gateway import compare

ROOT = Path(__file__).resolve().parent


def allocations():
    pairs = defaultdict(lambda: defaultdict(list))
    pattern = r'BenchmarkExtract/(\S+)/(baseline|fixed)-\d+\s+\d+\s+[.0-9]+ ns/op\s+(\d+) B/op\s+(\d+) allocs/op'
    for line in (ROOT / 'benchmark.log').read_text().splitlines():
        m = re.match(pattern, line)
        if m:
            pairs[m[1]][m[2]].append((int(m[3]), int(m[4])))
    assert len(pairs) == 32
    lines = ['| Fixture | Baseline B/op | Fixed B/op | Baseline allocs/op | Fixed allocs/op |',
             '| --- | ---: | ---: | ---: | ---: |']
    for case, pair in pairs.items():
        old, new = pair['baseline'], pair['fixed']
        assert len(old) == len(new) == 5
        assert all(max(x[i] for x in new) <= min(x[i] for x in old) for i in (0, 1)), (case, old, new)
        vals = [statistics.median([x[i] for x in data]) for i in (0, 1) for data in (old, new)]
        lines.append('| ' + ' | '.join([case, *map(str, vals)]) + ' |')
    (ROOT / 'allocation-table.md').write_text('\n'.join(lines) + '\n')


def runtime():
    compare()
    lines = ['| Run | Requests (incl. warmups) | 400s | Warm current MiB | End current MiB | Peak MiB |',
             '| --- | ---: | ---: | ---: | ---: | ---: |']
    latency = []
    for n in (1, 2):
        for variant in ('baseline', 'fixed'):
            run = f'{variant}-{n}'
            out = ROOT / 'runtime' / run
            rows = json.loads((out / 'results.json').read_text())
            memory = json.loads((out / 'memory.json').read_text())
            assert json.loads((out / 'cleanup.json').read_text()) == dict(container_absent=True, ports_closed=[True] * 4, upstream_thread_stopped=True)
            mib = 1024 * 1024
            lines.append(f'| {run} | {len(rows)} | {sum(row["status"] == 400 for row in rows)} | '
                         f'{memory[1]["current_bytes"] / mib:.2f} | {memory[-1]["current_bytes"] / mib:.2f} | '
                         f'{max(x["peak_bytes"] for x in memory) / mib:.2f} |')
            cases = defaultdict(list)
            for row in rows:
                if row['case'] != 'warmup':
                    cases[(row['case'], row['route'])].append(row['elapsed_ms'])
            for (case, route), values in cases.items():
                latency.append(dict(run=run, case=case, route=route, samples=len(values),
                                    p50_ms=statistics.median(values), p95_ms=sorted(values)[math.ceil(.95 * len(values)) - 1]))
    (ROOT / 'runtime-table.md').write_text('\n'.join(lines) + '\n')
    (ROOT / 'latency.json').write_text(json.dumps(latency, indent=2) + '\n')


if __name__ == '__main__':
    allocations()
    runtime()
