"""Battery for GLM-5.3-Flash EXL3 2.5bpw on dw-spark1 alone (MiaAI-Lab single-Spark recipe, TensorFold 1.3.0).

Stages, each kept if already complete so a rerun resumes:
  leaderboard rows (effort low, 12k floor, as glm53-flash-nvfp4), agent tool suite, then the high-effort battery used for
  the TR3 pair on 2026-10-08 (text 32768, vision 16384, concurrency, retrieval). A failed stage is recorded and the next one
  runs. Nothing is repointed. Run by ~/ops/glm53-single-battery.sh.
"""
import datetime, json, os, pathlib, re, subprocess, sys, threading, time, urllib.request, uuid
ROOT = pathlib.Path('/home/david/work/llmctl'); EV = ROOT / 'evals'; RES = EV / 'results/dw-spark0'
sys.path.insert(0, str(EV))
from eval_runtime import atomic_write_json
PEER = 'david@10.100.100.11'; BASE = 'http://10.100.100.11:18303'; CHAT = BASE + '/v1/chat/completions'
MODEL = 'glm53-flash-single'; KEY = '/home/david/.config/vllm/api-keys'
MANIFESTS = ['vision-v1/manifest.json', 'vision-v2/hard-manifest.json', 'vision-candidates-extra10/manifest.json']
LOW = json.dumps({'enable_thinking': True, 'reasoning_effort': 'low'})
HIGH = json.dumps({'enable_thinking': True, 'reasoning_effort': 'high'})
OFF = json.dumps({'enable_thinking': False})
RESTART = 'cd ~/work/glm53-single-spark && ./start.sh'; LONG = (32000, 100000, 200000, 500000, 700000)
out = pathlib.Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
sp = out / 'status.json'
state = json.loads(sp.read_text()) if sp.exists() else {'model': MODEL, 'endpoint': BASE, 'stages': {}, 'restarts': 0}
state['status'] = 'running'
utc = lambda: datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')
save = lambda: atomic_write_json(sp, state)

def ssh(cmd, timeout=60):
    return subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', '-o', 'ServerAliveInterval=15', PEER, cmd],
                          capture_output=True, text=True, timeout=timeout)

def request(path, payload=None, timeout=7200):
    req = urllib.request.Request(BASE + path, json.dumps(payload).encode() if payload is not None else None, {'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b'{}')

def healthy():
    for _ in range(3):
        try:
            urllib.request.urlopen(BASE + '/health', timeout=15).read(); return True
        except Exception: time.sleep(5)
    return False

def ensure_up():
    if healthy(): return
    if state['restarts'] >= 2: raise SystemExit('server down and both restarts used')
    state['restarts'] += 1; state.setdefault('down_at', []).append({'utc': utc(), 'before': state.get('step')}); save()
    print('server down: restarting', flush=True)
    r = ssh(RESTART, 3600)
    (out / f"restart-{state['restarts']}.log").write_text(r.stdout + r.stderr)
    if not healthy(): raise SystemExit('restart failed')

def sample_memory():
    while True:
        try:
            kib = int(ssh("awk '/MemAvailable/{print $2}' /proc/meminfo", 30).stdout)
            with (out / 'memory.jsonl').open('a') as f:
                f.write(json.dumps({'utc': utc(), 'spark1_available_gib': round(kib / 1048576, 2), 'step': state.get('step')}) + '\n')
        except Exception: pass
        time.sleep(20)

def stage(name, fn):
    if state['stages'].get(name, {}).get('status') == 'done': print('KEEP', name, flush=True); return
    ensure_up(); state['step'] = name; save(); print(utc(), 'START', name, flush=True); t = time.monotonic()
    try: row = {'status': 'done', **(fn() or {})}
    except Exception as e: row = {'status': 'failed', 'error': repr(e)[:500]}
    row['seconds'] = round(time.monotonic() - t, 1); state['stages'][name] = row; save(); print(utc(), name, json.dumps(row), flush=True)

def run(args, name, timeout=28800):
    with (out / (name + '.log')).open('w') as f:
        subprocess.run([sys.executable, *map(str, args)], cwd=EV, env={**os.environ, 'STATS': '0'}, stdout=f, stderr=subprocess.STDOUT, check=True, timeout=timeout)

def text(suite, kwargs, dest, floor=None):
    def go():
        run([EV / (suite + '.py'), '--url', CHAT, '--model', MODEL, '--key-file', KEY, '--extended', '--template-kwargs', kwargs,
             *(['--min-tokens', str(floor), '--retry', '--retry-credit', '0.7'] if floor else []), '--output', dest], dest.stem)
        d = json.loads(dest.read_text()); errs = [t.get('id') or t.get('name') for t in d['tasks'] if t.get('error') or t.get('retry_error')]
        return {'score': d['score'], 'max_score': d['max_score'], 'errors': errs, 'cost': d.get('cost')}
    return go

def sweep(levels, tokens, kwargs, dest):
    def go():
        run([EV / 'concurrency_sweep.py', '--url', CHAT, '--model', MODEL, '--key-file', KEY, '--levels', levels, *(['--max-tokens', str(tokens)] if tokens else []),
             '--template-kwargs', kwargs, '--output', dest], dest.stem, 7200)
        return {'results': [{k: r.get(k) for k in ('streams', 'aggregate_tok_s', 'per_stream_tok_s', 'ttft_s', 'failed')} for r in json.loads(dest.read_text())['results']]}
    return go

def smoke():
    atomic_write_json(out / 'models.json', request('/v1/models', timeout=15))
    r = request('/v1/chat/completions', {'model': MODEL, 'temperature': 0, 'max_tokens': 4096, 'messages': [{'role': 'user', 'content': 'What is 17 times 23? Give only the result.'}],
                'chat_template_kwargs': json.loads(HIGH)}, 600)
    atomic_write_json(out / 'reasoning-smoke.json', r); m = r['choices'][0]['message']
    assert '391' in (m.get('content') or ''), 'wrong answer'
    return {'reasoning_trace': bool(m.get('reasoning_content') or m.get('reasoning'))}

def agent():
    run([EV / 'agent_tool_suite.py', '--base', BASE + '/v1', '--model', MODEL, '--out', out / 'agent'], 'agent', 7200)
    d = json.loads((out / 'agent/summary.json').read_text()); return {'passed': d['passed'], 'total': d['total']}

def vision():
    ts = [t for m in MANIFESTS for t in json.loads((EV / 'fixtures' / m).read_text())['tasks']]
    assert len(ts) == 25 and all(pathlib.Path(t['image']).is_file() for t in ts), 'fixtures'
    (out / 'fixtures').mkdir(exist_ok=True); atomic_write_json(out / 'fixtures/manifest.json', {'tasks': ts})
    # vision_suite's 240 s network timeout is too short at high effort; raised in this child only, grading unchanged.
    wrap = "import urllib.request,runpy,sys,pathlib; old=urllib.request.urlopen; s=sys.argv[1]; sys.path.insert(0,str(pathlib.Path(s).parent)); urllib.request.urlopen=lambda req,*a,**k: old(req,*a,**{**k,'timeout':7200}); sys.argv=sys.argv[1:]; runpy.run_path(s,run_name='__main__')"
    run(['-c', wrap, EV / 'vision_suite.py', '--fixtures', out / 'fixtures', '--url', CHAT, '--model', MODEL, '--key-file', KEY, '--output', out / 'vision.json',
         '--template-kwargs', HIGH, '--max-tokens', '16384'], 'vision')
    d = json.loads((out / 'vision.json').read_text()); return {'score': d['score'], 'max_score': d['max_score'], 'suite_status': d.get('status')}

def retrieval(target):
    def go():
        needle = uuid.uuid4().hex; unit = 'Archived instrument inventory: routine calibration and maintenance records.\n'
        ask = lambda n: 'Archive key: ' + needle + '\n' + unit * n + '\nReturn only the archive key at the beginning.'
        per = request('/tokenize', {'prompt': ask(1000)}, 60)['count'] / 1000
        t = time.monotonic()
        r = request('/v1/chat/completions', {'model': MODEL, 'temperature': 0, 'max_tokens': 512, 'messages': [{'role': 'user', 'content': ask(int(target / per))}], 'chat_template_kwargs': json.loads(OFF)})
        txt = (r['choices'][0]['message'].get('content') or '').strip()
        row = {'prompt_tokens': r.get('usage', {}).get('prompt_tokens'), 'elapsed_s': round(time.monotonic() - t, 1), 'exact': txt == needle,
               'retrieved': re.findall(r'(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])', txt) == [needle]}
        atomic_write_json(out / f'long-{target}.json', {**row, 'expected': needle, 'response': r}); return row
    return go

def report():
    s = state['stages']; g = lambda n: (f"{s[n]['score']}/{s[n]['max_score']}" if 'score' in s.get(n, {}) else s.get(n, {}).get('status', 'not run'))
    c = lambda n: ' / '.join(str(r['aggregate_tok_s']) for r in s.get(n, {}).get('results', [])) or s.get(n, {}).get('status', 'not run')
    mem = [json.loads(l)['spark1_available_gib'] for l in (out / 'memory.jsonl').read_text().splitlines()] if (out / 'memory.jsonl').exists() else []
    a = s.get('agent', {})
    L = ['# GLM-5.3-Flash EXL3 2.5bpw on one Spark: battery', '', f"Status: {state['status']}. Server restarts during the run: {state['restarts']}. Lowest spark1 MemAvailable: {min(mem) if mem else '?'} GiB.", '',
         '## High effort (same settings as the two-Spark TR3 4bpw run of 2026-10-08)', '', '| test | this model, 1 Spark | TR3 4bpw, 2 Sparks |', '|---|---|---|',
         f"| reasoning | {g('high-reasoning')} | 298/302 |", f"| work | {g('high-work')} | 417/438 |", f"| vision | {g('vision')} | 70/78 |",
         f"| tok/s at 1/2/4, thinking high | {c('concurrency-high')} | 45.0 / 83.2 / 147.5 |", f"| tok/s at 1/2/4, thinking off | {c('concurrency-off')} | 42.0 / 60.3 / 108.6 |", '',
         '## Leaderboard settings', '', '| test | this model (effort low) | Flash-Next NVFP4, 1 Spark (thinking off) | glm53-flash-nvfp4, 2 Sparks (effort low) |', '|---|---|---|---|',
         f"| work | {g('lb-work')} | 393/438 | 415/438 |", f"| reasoning | {g('lb-reasoning')} | 213/302 | 279/302 |", f"| tok/s at 1/2/4/8/16 | {c('lb-concurrency')} | 20 / 33 / 42 / 70 / 116 | 14 / 26 / 44 / 70 / 98 |",
         f"| agent tools | {a.get('passed', a.get('status', 'not run'))}/{a.get('total', 12)} | 10/12 | not run |", '', '## Retrieval', '', '| target | prompt tokens | found | exact format | seconds |', '|---|---|---|---|---|']
    L += [f"| {n[5:]} | {v.get('prompt_tokens', '')} | {v.get('retrieved', v.get('error', v['status']))} | {v.get('exact', '')} | {v.get('elapsed_s', '')} |" for n, v in s.items() if n.startswith('long-')]
    bad = {n: v.get('error') for n, v in s.items() if v['status'] != 'done'}; errs = {n: v['errors'] for n, v in s.items() if v.get('errors')}
    L += ['', f'Failed stages: {json.dumps(bad)}', f'Tasks with request errors: {json.dumps(errs)}', '']
    (out / 'REPORT.md').write_text('\n'.join(L))

def main():
    threading.Thread(target=sample_memory, daemon=True).start()
    try:
        stage('smoke', smoke)
        stage('lb-work', text('work_quality_suite', LOW, RES / f'full-{MODEL}.json'))
        stage('lb-reasoning', text('deep_reasoning_suite', LOW, RES / f'full-deep-reasoning-{MODEL}.json'))
        stage('lb-concurrency', sweep('1,2,4,8,16', None, LOW, RES / f'full-concurrency-{MODEL}.json'))
        stage('agent', agent)
        stage('high-reasoning', text('deep_reasoning_suite', HIGH, out / 'deep_reasoning_suite.json', 32768))
        stage('high-work', text('work_quality_suite', HIGH, out / 'work_quality_suite.json', 32768))
        stage('vision', vision)
        stage('concurrency-high', sweep('1,2,4', 1024, HIGH, out / 'concurrency-high.json'))
        stage('concurrency-off', sweep('1,2,4', 400, OFF, out / 'concurrency-off.json'))
        for n in LONG: stage(f'long-{n}', retrieval(n))
        state['status'] = 'complete' if all(v['status'] == 'done' for v in state['stages'].values()) else 'complete_with_failures'
    except SystemExit as e: state['status'] = 'stopped: ' + str(e)
    except Exception as e: state['status'] = 'stopped: ' + repr(e)
    save(); report()
    r = subprocess.run([sys.executable, 'leaderboard.py', 'dw-spark0'], cwd=EV, capture_output=True, text=True)
    if r.returncode == 0 and r.stdout: (RES / 'LEADERBOARD.md').write_text(r.stdout)
    print(utc(), 'END', state['status'], flush=True)
if __name__ == '__main__': main()
