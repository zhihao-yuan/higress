import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = sys.argv[1]
BASELINE = (ROOT / 'base-sha.txt').read_text().strip()
FIXED = (ROOT / 'fixed-sha.txt').read_text().strip()
PLUGIN = 'plugins/wasm-go/extensions/ai-context-limit/'


def git(*args):
    return subprocess.check_output(['git', '-C', REPO, *args], text=True)


def content(sha, file):
    return git('show', f'{sha}:{PLUGIN}{file}')


allowed = {'main.go', 'VERSION', 'README.md', 'README_EN.md'}
assert set(git('diff', '--name-only', BASELINE, FIXED).splitlines()) == {PLUGIN + file for file in allowed}
old, new = content(BASELINE, 'main.go'), content(FIXED, 'main.go')
edits = (
    ('// 各阶段统一 info 级耗时日志（[aicl]）方便 grep 与基准对照。', '// 收包和抽取耗时写 debug，token 统计和判定依据保留在 info。'),
    ('log.Infof("[aicl] body_received', 'log.Debugf("[aicl] body_received'),
    ('log.Infof("[aicl] extract_done', 'log.Debugf("[aicl] extract_done'),
)
for before, after in edits:
    assert old.count(before) == 1
    old = old.replace(before, after)
assert old == new

major, minor, patch = map(int, content(BASELINE, 'VERSION').strip().split('.'))
assert content(FIXED, 'VERSION').strip() == f'{major}.{minor}.{patch + 1}'

shared = ('--component-log-level wasm:debug', 'global.proxy.componentLogLevel="wasm:debug"',
          'encode_done', 'grep -F \'[aicl]\'', 'blocked:', '[ai-context-limit] init encoder failed:', 'stdout')
specific = {
    'README.md': ('所有 Wasm 插件', '恢复原来的日志级别', '没有该前缀', '多模态', '在 info 下没有阶段日志',
                  '默认 warning', '只适用于启用了 info 的部署', '日志格式化仍会执行', '进入 Wasm 的 info 日志', '的 error 日志'),
    'README_EN.md': ('all Wasm plugins', 'Restore the previous log level', 'has no such prefix', 'Multimodal',
                     'no stage logs at info', 'default warning', 'applies to deployments using info',
                     'still formatted', 'as a Wasm info log', 'token encoder not initialized'),
}
for file, phrases in specific.items():
    doc = content(FIXED, file)
    assert doc.startswith(content(BASELINE, file).rstrip('\n') + '\n\n')
    for phrase in (*shared, *phrases):
        assert phrase in doc, (file, phrase)
print('Diff scope, two log levels and comment, patch version, and both troubleshooting sections match Design #5574.')
