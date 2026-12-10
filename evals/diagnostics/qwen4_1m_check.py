"""Checks of the served 1M window for qwen4-35b-spark1: facts at four depths from 250K to ~1M tokens, two long prompts at once,
a reply past 32K tokens, every reasoning effort a client may send, and the old model name. Usage: qwen4_1m_check.py OUT_DIR"""
import concurrent.futures as cf, json, pathlib, random, re, subprocess, sys, threading, time, urllib.error, urllib.request
BASE = 'http://127.0.0.1:19435/v1'; KEY = pathlib.Path('/home/david/.config/vllm/api-keys').read_text().split()[0]; M = 'qwen4-35b-spark1'
out = pathlib.Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True); res = {}; low = [999.0]
def mem():
    while True:
        try: low[0] = min(low[0], int(subprocess.run(['ssh', '-o', 'BatchMode=yes', '10.100.100.11', "awk '/MemAvailable/{print $2}' /proc/meminfo"], capture_output=True, text=True, timeout=20).stdout) / 1048576)
        except Exception: pass
        time.sleep(5)
threading.Thread(target=mem, daemon=True).start()
def chat(content, model=M, **kw):
    req = urllib.request.Request(BASE + '/chat/completions', json.dumps({'model': model, 'messages': [{'role': 'user', 'content': content}], 'temperature': 0, **kw}).encode(),
                                 {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + KEY})
    t = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=7200) as r: d = json.load(r)
    except urllib.error.HTTPError as e: return {'error': e.code, 'body': e.read().decode()[:300]}
    c = d['choices'][0]; return {'s': round(time.monotonic() - t, 1), 'text': c['message'].get('content') or '', 'thought': bool(c['message'].get('reasoning_content')), 'finish': c['finish_reason'], 'usage': d['usage']}
def put(k, v):
    res[k] = v; (out / '1m-check.json').write_text(json.dumps({'lowest_spark1_available_gib': round(low[0], 1), **res}, indent=1)); print(k, json.dumps(v)[:420], flush=True)
def depth(tokens, seed):
    rng = random.Random(seed); words = 'rotor stator flange gasket bearing shim torque spline collar bushing valve piston'.split()
    n = tokens // 18; lines = [' '.join(rng.choice(words) for _ in range(12)) + '.' for _ in range(n)]  # ~18 tokens a line on the earlier Qwen
    want = {}
    for name, f in (('AMBER', .03), ('COBALT', .35), ('SIENNA', .65), ('VIOLET', .97)):
        want[name] = str(rng.randrange(10**7, 10**8)); lines[int(n * f)] += f' The {name} access code is {want[name]}.'
    r = chat('Maintenance log:\n' + ' '.join(lines) + '\n\nFour access codes (AMBER, COBALT, SIENNA, VIOLET) appear in the log. List each name with its code, nothing else.', max_tokens=8192)
    if 'error' in r: return r
    return {'prompt_tokens': r['usage']['prompt_tokens'], 's': r['s'], 'found': sum(v in r['text'] for v in want.values()), 'of': 4, 'finish': r['finish'], 'missed': [k for k, v in want.items() if v not in r['text']]}
for e in ('low', 'medium', 'high', 'xhigh', 'none'):
    r = chat('What is 17*23? Number only.', reasoning_effort=e, max_tokens=4096); put('effort-' + e, {k: r.get(k) for k in ('error', 'body', 'text', 'thought') if r.get(k) is not None})
r = chat('What is 17*23? Number only.', model='qwen38-flash-next-spark1', max_tokens=4096); put('old-name', {k: r.get(k) for k in ('error', 'text')})
for n in (250000, 500000, 750000, 950000): put(f'depth-{n}', depth(n, n))
with cf.ThreadPoolExecutor(2) as p:
    for i, r in enumerate(p.map(lambda s: depth(400000, s), (1, 2))): put(f'two-at-once-{i}', r)
r = chat('Write the integers from 1 to 12000 in order, one per line. No commentary, no ellipsis, do not stop early.', max_tokens=80000, chat_template_kwargs={'enable_thinking': False})
if 'error' in r: put('long-reply', r)
else:
    nums = [int(x) for x in re.findall(r'\d+', r['text'])]; ok = next((i for i, x in enumerate(nums) if x != i + 1), len(nums))
    put('long-reply', {'tokens': r['usage']['completion_tokens'], 's': r['s'], 'finish': r['finish'], 'correct_up_to': ok, 'last': nums[-1:]})
put('after', {'text': chat('Reply with READY.', max_tokens=2048).get('text'), 'lowest_spark1_available_gib': round(low[0], 1)})
