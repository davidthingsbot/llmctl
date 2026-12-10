"""The run_glm53_single_spark.py battery pointed at Qwen4-35B-A3B-FP8 on dw-spark0. Run by ~/ops/qwen4-battery.sh.

Same stages and grading. The leaderboard rows use thinking off, as the other Qwen rows do (GLM's use effort low). Retrieval
stops at what the served window holds (QWEN4_CONTEXT).
"""
import json, os, pathlib, subprocess, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import run_glm53_single_spark as b

b.BASE = 'http://127.0.0.1:18304'; b.CHAT = b.BASE + '/v1/chat/completions'; b.MODEL = 'qwen4-35b-fp8'
b.LOW = b.OFF
ctx = int(os.environ.get('QWEN4_CONTEXT', '524288'))
b.LONG = tuple(n for n in (32000, 100000, 200000, 500000) if n + 4096 < ctx)
# The memory guard exits after it stops the container, so a restart brings it back first.
b.RESTART = ('systemctl --user reset-failed qwen4-memguard 2>/dev/null; systemctl --user is-active --quiet qwen4-memguard || systemd-run --user --quiet --unit=qwen4-memguard '
             '/usr/bin/python3 ~/ops/tensorfold_memguard.py --container qwen4-35b-a3b-fp8 --floor-gib 8; cd ~/work/qwen4-35b-spark && ./start.sh restart')
b.ssh = lambda cmd, timeout=60: subprocess.run(['bash', '-c', cmd], capture_output=True, text=True, timeout=timeout)
b.state.update(model=b.MODEL, endpoint=b.BASE, context=ctx, parallel=os.environ.get('PARALLEL'))

def report():
    s = b.state['stages']; glm = {}
    try: glm = json.loads((pathlib.Path(pathlib.Path('/home/david/ops/state/glm53-single/RUN_DIR').read_text().strip()) / 'status.json').read_text())['stages']
    except Exception: pass
    def cell(st, n):
        v = st.get(n)
        if not v: return 'not run'
        if v['status'] != 'done': return v['status']
        if 'score' in v: return f"{v['score']}/{v['max_score']}"
        if 'passed' in v: return f"{v['passed']}/{v['total']}"
        if 'results' in v: return ' / '.join(str(r['aggregate_tok_s']) for r in v['results'])
        if 'retrieved' in v: return f"{'found' if v['retrieved'] else 'MISSED'}, {v['elapsed_s']} s"
        return 'done'
    mf = b.out / 'memory.jsonl'; mem = [json.loads(l)['spark1_available_gib'] for l in mf.read_text().splitlines()] if mf.exists() else []
    old = {'lb-work': '393/438', 'lb-reasoning': '213/302', 'lb-concurrency': '20 / 33 / 42 / 70 / 116', 'agent': '10/12'}
    tp2 = {'high-reasoning': '287/302', 'high-work': '357/438', 'vision': '74/78'}
    rows = [('lb-work', 'work, leaderboard'), ('lb-reasoning', 'reasoning, leaderboard'), ('lb-concurrency', 'tok/s at 1/2/4/8/16'), ('agent', 'agent tools'),
            ('high-reasoning', 'reasoning, high effort'), ('high-work', 'work, high effort'), ('vision', 'vision, high effort'),
            ('concurrency-high', 'tok/s at 1/2/4, thinking high'), ('concurrency-off', 'tok/s at 1/2/4, thinking off')] + [(f'long-{n}', f'retrieval {n}') for n in (32000, 100000, 200000, 500000)]
    L = ['# Qwen4-35B-A3B-FP8 on dw-spark0: battery', '', f"Status: {b.state['status']}. Window {ctx}, {b.state['parallel']} streams. Restarts: {b.state['restarts']}. Lowest spark0 MemAvailable: {min(mem) if mem else '?'} GiB.", '',
         'Leaderboard rows: both Qwens with thinking off, GLM at effort low. Flash-Next high-effort figures are from two Sparks at xhigh (2026-09-17).', '',
         '| test | Qwen4-35B, 1 Spark | GLM-5.3-Flash 2.5bpw, 1 Spark | Qwen3.8 Flash-Next |', '|---|---|---|---|']
    L += [f"| {t} | {cell(s, n)} | {cell(glm, n)} | {old.get(n) or tp2.get(n, 'not run')} |" for n, t in rows]
    L += ['', 'Failed stages: ' + json.dumps({n: v.get('error') for n, v in s.items() if v['status'] != 'done'}),
          'Tasks with request errors: ' + json.dumps({n: v['errors'] for n, v in s.items() if v.get('errors')}), '']
    (b.out / 'REPORT.md').write_text('\n'.join(L))
b.report = report
if __name__ == '__main__': b.main()
