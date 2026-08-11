import json
before = json.load(open('.baseline/deps_before.json', encoding='utf-8'))
after = json.load(open('.baseline/deps_step6.json', encoding='utf-8'))

def outs(d):
    o = d.get('output') or d.get('outputs')
    return json.dumps(o, sort_keys=True)

before_by_out = {outs(d): d for d in before}
after_by_out = {outs(d): d for d in after}

for o in list(before_by_out):
    if 'var-cond' in o or 'var-array-rows' in o:
        b = before_by_out[o]
        a = after_by_out[o]
        print('===', o)
        print('before state ids:', [s['id'] for s in b['state']])
        print('after  state ids:', [s['id'] for s in a['state']])
        b2 = dict(b)
        a2 = dict(a)
        b2['state'] = None
        a2['state'] = None
        print('rest identical:', json.dumps(b2, sort_keys=True) == json.dumps(a2, sort_keys=True))
        print()
