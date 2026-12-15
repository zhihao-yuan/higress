"""Generate isolated, test-only alternatives; do not change the plugin source."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
src = (ROOT / 'probe/extract.go').read_text()
functions = src[src.index('func extractPromptText'):]
names = re.findall(r'^func (\w+)\(', functions, re.M)
out = ['package main\nimport ("strings"; "github.com/tidwall/gjson")\n',
       'type reviewFields struct { body []byte; messages, tools gjson.Result }\n']
for label, reuse, grow in [('reuse', True, False), ('grow', False, True), ('combined', True, True)]:
    s = functions
    if reuse:
        s = s.replace('if hasAnthropicSpecificFields(body)', 'p := reviewFields{body:body, messages:gjson.GetBytes(body,"messages"), tools:gjson.GetBytes(body,"tools")}\n\tif hasAnthropicSpecificFields(p)')
        s = s.replace('return extractAnthropicText(body)', 'return extractAnthropicText(p)').replace('return extractOpenAIText(body)', 'return extractOpenAIText(p)')
        for fn in ['hasAnthropicSpecificFields', 'extractOpenAIText', 'extractAnthropicText']:
            s = s.replace(f'func {fn}(body []byte)', f'func {fn}(p reviewFields)')
        for fn in ['extractOpenAIText', 'extractAnthropicText']:
            s = s.replace(f'func {fn}(p reviewFields) extractResult {{', f'func {fn}(p reviewFields) extractResult {{\n body := p.body')
        s = s.replace('tools := gjson.GetBytes(body, "tools").Array()', 'tools := p.tools.Array()')
        s = s.replace('messages := gjson.GetBytes(body, "messages").Array()', 'messages := p.messages.Array()')
    if grow:
        s = s.replace('var sb strings.Builder', 'var sb strings.Builder\n sb.Grow(len(body)+512)')
    for name in sorted(names, key=len, reverse=True):
        s = re.sub(r'\b'+name+r'\b', label+name, s)
    out.append(s)
(ROOT/'probe/review_variants_test.go').write_text('\n'.join(out))

fixtures = []
def add(name, body, text=None, multimodal=False, anthropic=False):
    fixtures.append(dict(name=name, body=body, text=text, multimodal=multimodal, anthropic=anthropic))
add('empty', {}, '')
for n in [2,16,48]:
    msgs = [dict(role=['user','assistant'][i%2], content='Compare the support request and summarize the next steps. '*12) for i in range(n)]
    add(f'plain-{n}', dict(model='fixture-chat',messages=msgs), ''.join(x['role']+'\n'+x['content']+'\n' for x in msgs))
add('openai-system-last', dict(system='SYS',messages=[dict(role='user',content='TEXT')]), 'user\nTEXT\nSYS\n')
add('anthropic-system-first', dict(system='SYS',messages=[dict(role='user',content=[dict(type='tool_use',name='run',input={})])]), 'SYS\nuser\nrun\n{}\n', anthropic=True)
add('openai-tools-schema', dict(system=[dict(type='text',text='SYS')],messages=[dict(role='assistant',name='NAME',content=[dict(type='text',text='中文\n"\\')],tool_calls=[dict(function=dict(name='run',arguments='{"n":9007199254740993}'))])],tools=[dict(type='function',function=dict(name='run',description='DESC',parameters={'type':'object'}))],response_format=dict(json_schema=dict(name='SCHEMA',description='FORMAT',schema={'type':'string'}))))
blocks = [dict(type='text',text='TEXT'),dict(type='tool_use',name='run',input={'n':9007199254740993}),dict(type='tool_result',content=[dict(type='text',text='RESULT')]),dict(type='thinking',thinking='THINK'),dict(type='redacted_thinking',data='DATA'),dict(type='document',title='DOC',source=dict(type='text',data='DOCUMENT')),dict(type='search_result',title='TITLE',source='SOURCE',content=[dict(type='text',text='SEARCH')])]
add('anthropic-all-blocks', dict(system=[dict(type='text',text='SYS')],messages=[dict(role='assistant',content=blocks)],tools=[dict(name='run',description='DESC',input_schema={'type':'object'})]), anthropic=True)
add('anthropic-tool-result-string', dict(messages=[dict(role='user',content=[dict(type='tool_result',content='RESULT')])]), 'user\nRESULT\n', anthropic=True)
for name, content, anth in [('openai-image', [dict(type='text',text='PREFIX'),dict(type='image_url',image_url={'url':'https://invalid.test/image'})],False),('anthropic-document-binary',[dict(type='document',source=dict(type='base64',data='AA=='))],True),('anthropic-nested-image',[dict(type='tool_result',content=[dict(type='image',source={'type':'base64','data':'AA=='})])],True)]:
    add(name, dict(system='SYSTEM-MUST-NOT-LEAK',messages=[dict(role='user',content=content)],tools=[dict(function=dict(name='TOOLS-MUST-NOT-LEAK'))] if not anth else [dict(name='TOOLS-MUST-NOT-LEAK',input_schema={})],response_format={'json_schema':{'name':'SCHEMA-MUST-NOT-LEAK'}}), '', True, anth)
add('image-then-later-anthropic-tool', dict(system='SYS',messages=[dict(role='user',content=[dict(type='image_url',image_url={'url':'https://invalid.test/image'})]),dict(role='assistant',content=[dict(type='tool_use',name='run',input={})])]), '', True, True)
add('anthropic-server-tool', dict(messages=[dict(role='user',content='TEXT')],tools=[dict(name='SERVER',type='web_search')]), 'user\nTEXT\nweb_search\nSERVER\n', anthropic=True)
(ROOT/'probe/review-fixtures.json').write_text(json.dumps(fixtures,ensure_ascii=False,indent=2,sort_keys=True)+'\n')
