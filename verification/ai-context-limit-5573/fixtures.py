import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode()


def fixtures():
    items = json.loads((ROOT / 'review-fixtures.json').read_text())
    image = {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,PLACEHOLDER'}}
    plain = {'messages': [{'role': 'user', 'content': 'PLACEHOLDER'}]}
    early = {'messages': [{'role': 'user', 'content': [image]}]}

    def add(name, body, anthropic=False, multimodal=False, text=None):
        items.append(dict(name=name, body=body, anthropic=anthropic, multimodal=multimodal, text=text))

    def sized(template, size, pattern):
        count = size - len(compact(template)) + len('PLACEHOLDER')
        data = (pattern * (count // len(pattern) + 1))[:count]
        body = compact(template).replace(b'PLACEHOLDER', data.encode(), 1)
        assert len(body) == size
        return json.loads(body)

    for size in (35 * 1024, 128 * 1024, 512 * 1024, 1024 * 1024, 8 * 1024 * 1024 - 128):
        add(f'large-text-{size}', sized(plain, size, ' summarize the next steps'))
        add(f'early-image-{size}', sized(early, size, 'AAAA'), multimodal=True, text='')

    add('late-image', {'messages': [{'role': 'user', 'content': 'context ' * 2048},
                                  {'role': 'user', 'content': [image]}]}, multimodal=True, text='')
    add('openai-large-schema', sized({'messages': [{'content': 'hello'}],
        'response_format': {'json_schema': {'schema': {'description': 'PLACEHOLDER'}}}}, 512 * 1024, ' schema data'))
    anthropic = dict(system='SYS', messages=[{'role': 'user', 'content': 'hello'}],
                     tools=[{'name': 'lookup', 'input_schema': {'type': 'object'}}])
    add('anthropic-tool-first', anthropic, anthropic=True)
    add('anthropic-ignores-large-schema', sized(dict(anthropic,
        response_format={'json_schema': {'schema': {'description': 'PLACEHOLDER'}}}),
        512 * 1024, ' schema data'), anthropic=True)
    add('missing-both', {}, text='')
    add('null-fields', {'messages': None, 'tools': None}, text='')
    add('short-allowed', {'messages': [{'role': 'user', 'content': 'hello'}]})
    add('over-limit', {'messages': [{'role': 'user', 'content': ' compare the results' * 130}]})
    return items


if __name__ == '__main__':
    import sys
    Path(sys.argv[1]).write_bytes(compact(fixtures()))
