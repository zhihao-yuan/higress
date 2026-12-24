import json
from pathlib import Path

from run_gateway import BODY, DETAIL, FIXTURES, FORMATTED, sha

ROOT = Path(__file__).resolve().parent


def load(name, file):
    return json.loads((ROOT / 'runtime' / name / file).read_text())


def observed(row):
    return {k: v for k, v in row.items() if k not in ('metric_before', 'metric_after')}


def main():
    missing = {c['name'] for c in FIXTURES['cases'] if 'missing_name' in c}
    rounds = []
    stable = None
    for n in (1, 2):
        run_names = [f'{v}-{n}' for v in ('baseline', 'fixed')]
        old, new = [load(name, 'results.json') for name in run_names]
        assert len(old) == len(new) == len(FIXTURES['cases']) * 2 + 8
        for before, after in zip(old, new):
            assert before['id'] == after['id'] and before['request_sha256'] == after['request_sha256']
            if before['route'] == 'bypass' or before['control'] or before['case'] not in missing:
                assert observed(before) == observed(after), (before['id'], before, after)
            else:
                assert before['status'] == 422 and before['upstream'] == '' and before['upstream_count'] == 1
                assert after['upstream_count'] == 0 and after['originating_detail'] == DETAIL
                if after['route'] in FIXTURES['configs'] or after['route'].endswith('-nonmatching'):
                    assert after['status'] == 400 and after['reply_sha256'] == sha(BODY)
        for name in run_names:
            cleanup = load(name, 'cleanup.json')
            assert cleanup['container_absent'] and cleanup['upstream_thread_stopped'] and all(cleanup['ports_closed'])
        before_counter, after_counter = [load(name, 'counter.json') for name in run_names]
        assert before_counter['after']['value'] == 0 and after_counter['after']['value'] == len(missing) + 4
        observation = [{key: row[key] for key in ('route', 'status', 'response_code_detail', 'reply_sha256', 'upstream_count', 'control')}
                       for row in new if row['route'].endswith(('-matching', '-nonmatching'))]
        for row in observation:
            if row['control']:
                if row['route'].endswith('-matching'):
                    assert row['status'] == 409 and row['reply_sha256'] == sha(FORMATTED), row
                else:
                    assert row['status'] == 400 and row['reply_sha256'] == sha(BODY), row
        comparable = [[observed(row) for row in variant] for variant in (old, new)]
        if stable is not None:
            assert comparable == stable
        stable = comparable
        rounds.append(dict(round=n, requests=len(old) + len(new), standalone_missing=len(missing),
                           fixed_counter_delta=after_counter['after']['value'], formatter=observation))

    (ROOT / 'summary.json').write_text(json.dumps(rounds, indent=2) + '\n')
    table = ['| Filter order / rule | Unknown template | Response detail | Router control | Upstream requests |',
             '| --- | ---: | --- | ---: | ---: |']
    observations = rounds[0]['formatter']
    for i in range(0, len(observations), 2):
        unknown, control = observations[i:i + 2]
        assert not unknown['control'] and control['control'] and unknown['route'] == control['route']
        table.append(f'| {unknown["route"]} | {unknown["status"]} | `{unknown["response_code_detail"]}` | {control["status"]} | {unknown["upstream_count"]} |')
    (ROOT / 'formatter-table.md').write_text('\n'.join(table) + '\n')
    print(sum(r['requests'] for r in rounds), 'requests checked over four fresh instances')
    print(len(missing), 'standalone missing-key fixtures and 4 composed cases per fixed run')
    print('\n'.join(table))


if __name__ == '__main__':
    main()
