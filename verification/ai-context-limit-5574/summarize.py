import json
import statistics
from pathlib import Path

from run_gateway import PROFILES

ROOT = Path(__file__).resolve().parent


def read(out, file):
    return json.loads((out / file).read_text())


def load(name):
    out = ROOT / 'runtime' / name
    assert read(out, 'cleanup.json') == dict(container_absent=True, ports_closed=[True] * 4, upstream_thread_stopped=True)
    stats = read(out, 'stats.json')
    rows = read(out, 'results.json')
    comparable = [{k: v for k, v in row.items() if k not in ('elapsed_ms', 'logs')} for row in rows]
    return stats, rows, comparable


def groups(rows):
    return [[(x['tag'], x['normalized']) for x in row['logs']] for row in rows]


def info_overlap(rows):
    return [[(x['tag'], x['normalized']) for x in row['logs'] if x['tag'] in ('encode_done', 'blocked')] for row in rows]


def summarize():
    entries, controls, reference = [], [], None
    for profile in PROFILES:
        for n in (1, 2):
            label = f'{profile}-{n}'
            old, old_rows, old_response = load('baseline-' + label)
            new, new_rows, new_response = load('fixed-' + label)
            assert len(old_rows) == len(new_rows) == 24 and old_response == new_response, label
            if reference is None:
                reference = old_response
            assert reference == old_response, label
            if profile == 'wasm-debug':
                assert groups(old_rows) == groups(new_rows), label
            elif profile == 'info':
                assert info_overlap(old_rows) == info_overlap(new_rows), label
            entries.append(dict(profile=profile, round=n, baseline=old, fixed=new,
                                baseline_p50_ms=statistics.median(x['elapsed_ms'] for x in old_rows),
                                fixed_p50_ms=statistics.median(x['elapsed_ms'] for x in new_rows)))

    for profile in ('info', 'warning'):
        old, old_rows, old_response = load(f'baseline-encoder-{profile}-1')
        new, new_rows, new_response = load(f'fixed-encoder-{profile}-1')
        assert len(old_rows) == len(new_rows) == 6 and old_response == new_response, profile
        assert old['counts']['encoder_error'] == new['counts']['encoder_error'] == 3
        for variant in (old, new):
            startup = variant['startup_lines']
            assert not startup['stdout'], startup
            if profile == 'info':
                assert startup['stderr'] and all('[info][wasm]' in line for line in startup['stderr']), startup
            else:
                assert not startup['stderr'], startup
        controls.append(dict(profile=profile, baseline=old, fixed=new))

    (ROOT / 'summary.json').write_text(json.dumps(dict(normal=entries, encoder=controls), indent=2) + '\n')
    rows = ['| Profile / round | body_received | extract_done | encode_done | blocked | Multimodal debug | Stage lines | Stage bytes | Matched bytes |',
            '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    for entry in entries:
        old, new = entry['baseline'], entry['fixed']
        column = lambda a, b: f'{a} → {b}'
        cells = [column(old['counts'][key], new['counts'][key])
                 for key in ('body_received', 'extract_done', 'encode_done', 'blocked', 'multimodal')]
        cells += [column(old[key], new[key]) for key in ('stage_lines', 'stage_bytes', 'traffic_bytes')]
        rows.append('| ' + ' | '.join([f'{entry["profile"]} / {entry["round"]}', *cells]) + ' |')
    (ROOT / 'runtime-table.md').write_text('\n'.join(rows) + '\n')
    print('288 normal requests matched responses and upstream bodies. 24 controlled encoder requests passed.')
    print('\n'.join(rows))
    for entry in controls:
        print('Encoder fixture', entry['profile'], {variant: {stream: len(lines) for stream, lines in entry[variant]['startup_lines'].items()}
                                                   for variant in ('baseline', 'fixed')}, flush=True)


if __name__ == '__main__':
    summarize()
