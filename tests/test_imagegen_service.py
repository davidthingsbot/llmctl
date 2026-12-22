import base64
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from imagegen_service import (ImageGen, ModelSpec, PolicyError, check_prompt, create_server, load_deny, load_models,
                              parse_request, parse_size)

PNG = b'\x89PNG\r\n\x1a\nfake'


class FakeEngine:
    def __init__(self, spec=None, delay=0.0):
        self.spec, self.calls, self.delay, self.closed = spec, [], delay, False

    def generate(self, prompt, width, height, steps, guidance, seeds):
        self.calls.append((prompt, width, height, steps, guidance, list(seeds)))
        time.sleep(self.delay)
        return [PNG + str(s).encode() for s in seeds]

    def close(self):
        self.closed = True


def make_specs():
    return {'krea-2-turbo': ModelSpec('krea-2-turbo', {'path': '/nonexistent/a', 'steps': 8, 'max_steps': 16, 'guidance': 0.0}),
            'other': ModelSpec('other', {'path': '/nonexistent/b', 'steps': 28, 'guidance': 4.0, 'max_side': 1024})}


class ModelsFileTests(unittest.TestCase):
    def write(self, cfg):
        f = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False)
        json.dump(cfg, f)
        f.close()
        self.addCleanup(os.unlink, f.name)
        return f.name

    def test_load(self):
        specs, default, budget = load_models(self.write(
            {'default': 'b', 'budget_gib': 40, 'models': {'a': {'path': '/x'}, 'b': {'path': '/y', 'steps': 4, 'guidance': 0}}}))
        self.assertEqual((sorted(specs), default, budget), (['a', 'b'], 'b', 40.0))
        self.assertEqual((specs['b'].steps, specs['b'].guidance, specs['a'].steps), (4, 0.0, 28))

    def test_default_is_first_when_unset(self):
        self.assertEqual(load_models(self.write({'models': {'a': {'path': '/x'}}}))[1], 'a')

    def test_rejects_bad_files(self):
        for cfg in ({'models': {}}, {'default': 'zz', 'models': {'a': {'path': '/x'}}}, {'models': {'Bad Id': {'path': '/x'}}},
                    {'models': {'a': {}}}, {'models': {'a': {'path': '/x', 'steps': 99, 'max_steps': 16}}}):
            with self.assertRaises(ValueError, msg=cfg):
                load_models(self.write(cfg))

    def test_weights_size_counts_weight_files_only(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, 'transformer'))
            with open(os.path.join(d, 'transformer', 'm.safetensors'), 'wb') as f:
                f.write(b'\0' * 2**20)
            with open(os.path.join(d, 'model_index.json'), 'w') as f:
                f.write('{}' * 1000)
            self.assertAlmostEqual(ModelSpec('m', {'path': d}).weights_gib(), 1 / 1024)


class ParseTests(unittest.TestCase):
    def setUp(self):
        self.specs = make_specs()

    def parse(self, req):
        return parse_request(req, self.specs, 'krea-2-turbo')

    def test_defaults_follow_openai_and_the_model(self):
        p = self.parse({'prompt': 'a fox'})
        self.assertEqual((p['model'], p['n'], p['width'], p['height'], p['format'], p['steps'], p['guidance']),
                         ('krea-2-turbo', 1, 1024, 1024, 'url', 8, 0.0))
        p = self.parse({'prompt': 'a fox', 'model': 'other'})
        self.assertEqual((p['model'], p['steps'], p['guidance']), ('other', 28, 4.0))

    def test_unknown_model_lists_the_available_ones(self):
        with self.assertRaisesRegex(ValueError, 'available: krea-2-turbo, other'):
            self.parse({'prompt': 'x', 'model': 'dall-e-3'})

    def test_seed_makes_consecutive_seeds(self):
        self.assertEqual(self.parse({'prompt': 'x', 'n': 3, 'seed': 7})['seeds'], [7, 8, 9])

    def test_limits_are_per_model(self):
        self.parse({'prompt': 'x', 'size': '2048x2048'})
        with self.assertRaises(ValueError):
            self.parse({'prompt': 'x', 'model': 'other', 'size': '2048x2048'})
        with self.assertRaises(ValueError):
            self.parse({'prompt': 'x', 'steps': 17})
        self.assertEqual(self.parse({'prompt': 'x', 'model': 'other', 'steps': 40})['steps'], 40)

    def test_rejects_bad_input(self):
        for bad in ({}, {'prompt': ''}, {'prompt': 'x' * 4001}, {'prompt': 'x', 'n': 0}, {'prompt': 'x', 'n': 5},
                    {'prompt': 'x', 'n': True}, {'prompt': 'x', 'response_format': 'png'}, {'prompt': 'x', 'seed': -1},
                    {'prompt': 'x', 'size': '1000x1000'}, {'prompt': 'x', 'size': '4096x4096'}, {'prompt': 'x', 'size': 'big'},
                    {'prompt': 'x', 'guidance_scale': 'high'}, {'prompt': 'x', 'guidance_scale': 50}, [1, 2]):
            with self.assertRaises(ValueError, msg=bad):
                self.parse(bad)

    def test_openai_extras_are_ignored(self):
        self.assertEqual(self.parse({'prompt': 'x', 'quality': 'hd', 'style': 'vivid', 'user': 'u'})['prompt'], 'x')

    def test_parse_size(self):
        self.assertEqual(parse_size('1536x1024', self.specs['krea-2-turbo']), (1536, 1024))
        with self.assertRaises(ValueError):
            parse_size('2048x2064', self.specs['krea-2-turbo'])


class PolicyTests(unittest.TestCase):
    def test_minor_plus_sexual_is_refused(self):
        for prompt in ('naked child on a beach', 'sexy schoolgirl', 'nsfw 15 year old', 'erotic teen'):
            with self.assertRaises(PolicyError, msg=prompt):
                check_prompt(prompt)

    def test_either_alone_passes(self):
        for prompt in ('a child flying a kite', 'a nude marble statue in a museum', 'teenagers skateboarding'):
            check_prompt(prompt)

    def test_deny_file(self):
        with tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False) as f:
            f.write('# comment\n\nfoo\\s*bar\n')
        try:
            deny = load_deny(f.name)
        finally:
            os.unlink(f.name)
        with self.assertRaises(PolicyError):
            check_prompt('a FOO  BAR sign', deny)
        check_prompt('a foo sign', deny)


class SwitchingTests(unittest.TestCase):
    """LRU residency within the GiB budget; no HTTP."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.made = []

        def factory(spec):
            e = FakeEngine(spec)
            self.made.append(e)
            return e
        self.gen = ImageGen(self.tmp.name, make_specs(), 'krea-2-turbo', budget_gib=50, engine_factory=factory)

    def run_one(self, model):
        return self.gen.generate(parse_request({'prompt': 'x', 'model': model, 'seed': 1}, self.gen.specs, 'krea-2-turbo'), 'c')

    def test_both_stay_resident_within_budget(self):
        self.gen.sizes = {'krea-2-turbo': 20, 'other': 20}
        self.run_one('krea-2-turbo'); self.run_one('other'); self.run_one('krea-2-turbo')
        self.assertEqual(len(self.made), 2)
        self.assertEqual(list(self.gen.engines), ['other', 'krea-2-turbo'])

    def test_least_recently_used_is_unloaded_over_budget(self):
        self.gen.sizes = {'krea-2-turbo': 30, 'other': 30}
        self.run_one('krea-2-turbo'); self.run_one('other')
        self.assertEqual(list(self.gen.engines), ['other'])
        self.assertTrue(self.made[0].closed)
        self.run_one('krea-2-turbo')
        self.assertEqual((list(self.gen.engines), len(self.made)), (['krea-2-turbo'], 3))
        events = [(e['event'], e['model']) for e in map(json.loads, open(os.path.join(self.tmp.name, 'requests.jsonl')))
                  if 'event' in e]
        self.assertEqual(events, [('loaded', 'krea-2-turbo'), ('unloaded', 'krea-2-turbo'), ('loaded', 'other'),
                                  ('unloaded', 'other'), ('loaded', 'krea-2-turbo')])

    def test_load_failure_is_a_runtime_error_and_recorded(self):
        def boom(spec):
            raise OSError('no weights')
        self.gen.factory = boom
        with self.assertRaisesRegex(RuntimeError, 'failed to load'):
            self.run_one('other')
        self.assertIn('no weights', self.gen.load_error['other'])


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.gen = ImageGen(self.tmp.name, make_specs(), 'krea-2-turbo', engine_factory=FakeEngine)
        self.gen.sizes = {'krea-2-turbo': 1, 'other': 1}
        self.server = create_server(self.gen, '127.0.0.1', 0)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def call(self, method, path, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        h = {'Content-Type': 'application/json'} if data else {}
        h.update(headers or {})
        req = Request(f'http://127.0.0.1:{self.port}{path}', data=data, method=method, headers=h)
        try:
            with urlopen(req, timeout=10) as r:
                return r.status, r.read(), r.headers.get('Content-Type')
        except HTTPError as e:
            return e.code, e.read(), e.headers.get('Content-Type')

    def test_health_is_503_until_the_default_loads(self):
        self.assertEqual(self.call('GET', '/health')[0], 503)
        self.gen.preload()
        status, body, _ = self.call('GET', '/health')
        self.assertEqual((status, json.loads(body)['loaded']), (200, ['krea-2-turbo']))

    def test_failed_default_is_reported(self):
        def boom(spec):
            raise OSError('no weights')
        self.gen.factory = boom
        self.gen.preload()
        status, body, _ = self.call('GET', '/health')
        self.assertEqual((status, json.loads(body)['status']), (503, 'failed'))
        self.assertIn('no weights', json.loads(body)['error'])
        self.assertEqual(self.call('POST', '/v1/images/generations', {'prompt': 'x'})[0], 503)

    def test_models_lists_every_model_and_residency(self):
        self.gen.preload()
        out = json.loads(self.call('GET', '/v1/models')[1])
        self.assertEqual(out['default'], 'krea-2-turbo')
        rows = {m['id']: m for m in out['data']}
        self.assertEqual((rows['krea-2-turbo']['loaded'], rows['other']['loaded']), (True, False))
        self.assertEqual((rows['other']['default_steps'], rows['other']['max_side']), (28, 1024))

    def test_generate_url_then_fetch_file_and_sidecar(self):
        status, body, _ = self.call('POST', '/v1/images/generations', {'prompt': 'a fox', 'n': 2, 'seed': 5, 'size': '512x768'},
                                    headers={'Authorization': 'Bearer anything'})
        self.assertEqual(status, 200, body)
        out = json.loads(body)
        self.assertEqual(([d['seed'] for d in out['data']], out['model']), ([5, 6], 'krea-2-turbo'))
        self.assertNotIn('b64_json', out['data'][0])
        self.assertEqual(self.gen.engines['krea-2-turbo'].calls, [('a fox', 512, 768, 8, 0.0, [5, 6])])
        path = out['data'][0]['url'].split(str(self.port), 1)[1]
        self.assertTrue(path.startswith('/v1/images/files/'), path)
        self.assertEqual(self.call('GET', path)[::2], (200, 'image/png'))
        self.assertEqual(self.call('GET', path)[1], PNG + b'5')
        meta = json.loads(self.call('GET', path.replace('.png', '.json'))[1])
        self.assertEqual((meta['prompt'], meta['seed'], meta['width'], meta['model']), ('a fox', 5, 512, 'krea-2-turbo'))

    def test_switch_model_per_request(self):
        status, body, _ = self.call('POST', '/v1/images/generations', {'prompt': 'x', 'model': 'other', 'seed': 1})
        self.assertEqual((status, json.loads(body)['model'], json.loads(body)['steps']), (200, 'other', 28))
        self.assertEqual(self.gen.engines['other'].calls[0][3:5], (28, 4.0))

    def test_b64_json_has_no_url(self):
        status, body, _ = self.call('POST', '/v1/images/generations', {'prompt': 'x', 'seed': 1, 'response_format': 'b64_json'})
        item = json.loads(body)['data'][0]
        self.assertEqual(base64.b64decode(item['b64_json']), PNG + b'1')
        self.assertNotIn('url', item)
        self.assertTrue(item['id'])

    def test_refusal_is_openai_shaped_and_logged(self):
        status, body, _ = self.call('POST', '/v1/images/generations', {'prompt': 'naked child'})
        self.assertEqual((status, json.loads(body)['error']['code']), (400, 'content_policy_violation'))
        self.assertEqual(self.gen.engines, {})
        log = [json.loads(l) for l in open(os.path.join(self.tmp.name, 'requests.jsonl'))]
        self.assertTrue(log[-1]['refused'])

    def test_bad_requests(self):
        status, body, _ = self.call('POST', '/v1/images/generations', {'prompt': 'x', 'model': 'dall-e-3'})
        self.assertEqual((status, json.loads(body)['error']['code']), (400, 'invalid_request_error'))
        self.assertEqual(self.call('POST', '/v1/images/generations', {'prompt': 'x', 'size': '1000x1000'})[0], 400)
        req = Request(f'http://127.0.0.1:{self.port}/v1/images/generations', data=b'{not json', method='POST')
        with self.assertRaises(HTTPError) as cm:
            urlopen(req, timeout=10)
        self.assertEqual(cm.exception.code, 400)
        self.assertEqual(self.call('POST', '/v1/other', {'prompt': 'x'})[0], 404)

    def test_file_paths_cannot_escape(self):
        for path in ('/v1/images/files/../../etc/passwd', '/v1/images/files/%2e%2e%2fetc.png',
                     '/v1/images/files/requests.jsonl', '/v1/images/files/0123456789abcdef0123.txt'):
            self.assertEqual(self.call('GET', path)[0], 404, path)

    def test_requests_are_serialized_on_the_gpu(self):
        active, peak, lock = [0], [0], threading.Lock()

        class Tracked(FakeEngine):
            def generate(inner, *a):
                with lock:
                    active[0] += 1
                    peak[0] = max(peak[0], active[0])
                try:
                    time.sleep(0.2)
                    return super().generate(*a)
                finally:
                    with lock:
                        active[0] -= 1
        self.gen.factory = Tracked
        threads = [threading.Thread(target=self.call, args=('POST', '/v1/images/generations', {'prompt': 'x'})) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual((len(self.gen.engines['krea-2-turbo'].calls), peak[0]), (3, 1))


if __name__ == '__main__':
    unittest.main()
