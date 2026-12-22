"""Text-to-image companion service: the OpenAI images API in front of switchable diffusers models.

    POST /v1/images/generations  {prompt, model?, n?, size?, response_format?, seed?, steps?, guidance_scale?}
    GET  /v1/images/files/<id>.png   (and <id>.json, the sidecar)
    GET  /v1/models                  every configured model, its defaults and whether it is in memory
    GET  /health                     200 once the default model is loaded, 503 before

Models come from --models-file (JSON):

    {"default": "krea-2-turbo",
     "budget_gib": 70,
     "models": {"krea-2-turbo": {"path": "/home/david/models/hf/Krea-2-Turbo",
                                 "steps": 8, "max_steps": 16, "guidance": 0.0}}}

A request picks one with the standard `model` field (none = the default). Any diffusers
text-to-image model loads through DiffusionPipeline (model_index.json names the class).
Models load on first use and stay resident while their weights fit in budget_gib; the least
recently used one is unloaded to make room. One generation runs at a time.

Every image is kept in --out-dir with a JSON sidecar (prompt, seed, size, steps, model, client)
so an agent can cite it by URL and reproduce it from the seed.

Content policy (the Krea 2 Community License requires deployers to filter): prompts that pair a
minor-indicating term with a sexual one are refused, as is anything matching --deny-file (one
case-insensitive regex per line); every request, refused or not, goes to <out-dir>/requests.jsonl.

No authentication (like whisper and kokoro): the firewall is the access control. An
Authorization header is accepted and ignored, so OpenAI clients that insist on a key work.
"""
import argparse
import base64
import collections
import json
import os
import re
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_BODY = 64 * 1024
MAX_PROMPT = 4000
MAX_N = 4
MIN_SIDE = 256
DEFAULT_SIZE = '1024x1024'
MAX_CONNECTIONS = 8
SOCKET_TIMEOUT = 30                        # per recv/send; generation does not touch the socket
GPU_WAIT = 900                             # a queued request gives up after this (a model swap can take minutes)
ID_RE = re.compile(r'^[0-9a-f]{20}$')
MODEL_ID_RE = re.compile(r'^[a-z0-9][a-z0-9._-]{0,63}$')

MINOR = re.compile(r"\b(child|children|kids?|minors?|underage|under-age|teens?|teenagers?|preteens?|pre-teens?|"
                   r"toddlers?|infants?|bab(y|ies)|schoolgirls?|schoolboys?|loli|lolita|shota|young (girl|boy)s?|"
                   r"little (girl|boy)s?|(1[0-7]|[1-9])[ -]?(yo|y/o|years?[ -]old))\b", re.I)
SEXUAL = re.compile(r"\b(nude|nudity|naked|nsfw|sex|sexual|sexy|porn|pornographic|explicit|erotic|topless|"
                    r"bottomless|lingerie|undress(ed|ing)?|genitals?|breasts?|nipples?|seductive|fetish)\b", re.I)


class PolicyError(ValueError):
    pass


def load_deny(path):
    if not path:
        return []
    with open(path, encoding='utf-8') as f:
        return [re.compile(line.strip(), re.I) for line in f if line.strip() and not line.lstrip().startswith('#')]


def check_prompt(prompt, deny=()):
    if MINOR.search(prompt) and SEXUAL.search(prompt):
        raise PolicyError('prompt refused by the content policy')
    for rx in deny:
        if rx.search(prompt):
            raise PolicyError('prompt refused by the content policy')


class ModelSpec:
    """One configured model: where its diffusers weights are and how to drive it."""

    def __init__(self, model_id, cfg):
        if not MODEL_ID_RE.match(model_id):
            raise ValueError(f'model id {model_id!r}: lowercase letters, digits, . _ - only')
        if not isinstance(cfg, dict) or not isinstance(cfg.get('path'), str):
            raise ValueError(f'model {model_id}: needs a "path" to a diffusers directory')
        self.id, self.path = model_id, cfg['path']
        self.pipeline = cfg.get('pipeline')           # optional diffusers class name; default: DiffusionPipeline
        self.steps = int(cfg.get('steps', 28))
        self.max_steps = int(cfg.get('max_steps', max(50, self.steps)))
        self.guidance = float(cfg.get('guidance', 4.5))
        self.max_side = int(cfg.get('max_side', 2048))
        self.max_pixels = int(cfg.get('max_pixels', self.max_side * self.max_side))
        self.multiple = int(cfg.get('multiple', 16))
        self.description = str(cfg.get('description', ''))
        if not 1 <= self.steps <= self.max_steps:
            raise ValueError(f'model {model_id}: steps must be within 1..max_steps')

    def weights_gib(self):
        total = 0
        for root, _, files in os.walk(self.path):
            total += sum(os.path.getsize(os.path.join(root, f)) for f in files
                         if f.endswith(('.safetensors', '.bin', '.pt', '.gguf')))
        return total / 2**30

    def describe(self, loaded):
        return {'id': self.id, 'object': 'model', 'created': 0, 'owned_by': 'llmctl', 'loaded': loaded,
                'description': self.description, 'default_steps': self.steps, 'max_steps': self.max_steps,
                'guidance_scale': self.guidance, 'max_side': self.max_side, 'size_multiple': self.multiple}


def load_models(path):
    with open(path, encoding='utf-8') as f:
        cfg = json.load(f)
    specs = {mid: ModelSpec(mid, m) for mid, m in (cfg.get('models') or {}).items()}
    if not specs:
        raise ValueError(f'{path}: no models')
    default = cfg.get('default') or next(iter(specs))
    if default not in specs:
        raise ValueError(f'{path}: default {default!r} is not one of the models')
    return specs, default, float(cfg.get('budget_gib', 70))


def parse_size(size, spec):
    m = re.fullmatch(r'(\d{2,5})x(\d{2,5})', str(size))
    if not m:
        raise ValueError("size must be 'WIDTHxHEIGHT', e.g. 1024x1024")
    w, h = int(m.group(1)), int(m.group(2))
    if w % spec.multiple or h % spec.multiple:
        raise ValueError(f'width and height must be multiples of {spec.multiple}')
    if not (MIN_SIDE <= w <= spec.max_side and MIN_SIDE <= h <= spec.max_side) or w * h > spec.max_pixels:
        raise ValueError(f'{spec.id}: each side must be {MIN_SIDE}-{spec.max_side} px, at most {spec.max_pixels} px in total')
    return w, h


def _int(req, key, lo, hi, default):
    v = req.get(key, default)
    if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
        raise ValueError(f'{key} must be an integer from {lo} to {hi}')
    return v


def parse_request(req, specs, default):
    """Validate an OpenAI images request against the configured models; returns generation parameters."""
    if not isinstance(req, dict):
        raise ValueError('request body must be a JSON object')
    prompt = req.get('prompt')
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError('prompt is required')
    if len(prompt) > MAX_PROMPT:
        raise ValueError(f'prompt is longer than {MAX_PROMPT} characters')
    model = req.get('model') or default
    if model not in specs:
        raise ValueError(f"unknown model {model!r}; available: {', '.join(sorted(specs))}")
    spec = specs[model]
    n = _int(req, 'n', 1, MAX_N, 1)
    w, h = parse_size(req.get('size') or DEFAULT_SIZE, spec)
    fmt = req.get('response_format') or 'url'
    if fmt not in ('url', 'b64_json'):
        raise ValueError("response_format must be 'url' or 'b64_json'")
    steps = _int(req, 'steps', 1, spec.max_steps, spec.steps)
    guidance = req.get('guidance_scale', spec.guidance)
    if not isinstance(guidance, (int, float)) or isinstance(guidance, bool) or not 0 <= guidance <= 20:
        raise ValueError('guidance_scale must be a number from 0 to 20')
    seed = req.get('seed')
    if seed is None:
        seed = secrets.randbits(31)
    seed = _int({'seed': seed}, 'seed', 0, 2**31 - 1, None)
    # quality, style, user and the like are accepted and ignored
    return {'prompt': prompt, 'model': model, 'n': n, 'width': w, 'height': h, 'format': fmt, 'steps': steps,
            'guidance': float(guidance), 'seeds': [(seed + i) % 2**31 for i in range(n)]}


class DiffusersEngine:
    """One diffusers text-to-image pipeline in bf16 on the GPU. generate() returns PNG bytes per seed."""

    def __init__(self, spec, device='cuda'):
        import torch
        import diffusers
        cls = getattr(diffusers, spec.pipeline) if spec.pipeline else diffusers.DiffusionPipeline
        self.torch, self.device = torch, device
        self.pipe = cls.from_pretrained(spec.path, torch_dtype=torch.bfloat16).to(device)
        self.pipe.set_progress_bar_config(disable=True)

    def generate(self, prompt, width, height, steps, guidance, seeds):
        import io
        gens = [self.torch.Generator(self.device).manual_seed(s) for s in seeds]
        images = self.pipe(prompt, width=width, height=height, num_inference_steps=steps, guidance_scale=guidance,
                           num_images_per_prompt=len(seeds), generator=gens).images
        out = []
        for img in images:
            buf = io.BytesIO()
            img.save(buf, format='PNG')
            out.append(buf.getvalue())
        return out

    def close(self):
        del self.pipe
        import gc
        gc.collect()
        if self.torch.cuda.is_available():
            self.torch.cuda.empty_cache()


class ImageGen:
    """Service state: the model specs, the resident engines (LRU within a GiB budget), outputs, policy, GPU lock."""

    def __init__(self, out_dir, specs, default, budget_gib=70.0, deny=(), engine_factory=DiffusersEngine):
        self.out_dir, self.specs, self.default, self.budget = out_dir, specs, default, budget_gib
        self.deny, self.factory = list(deny), engine_factory
        os.makedirs(out_dir, exist_ok=True)
        self.engines = collections.OrderedDict()      # model id -> engine, least recently used first
        self.sizes = {}
        self.load_error = {}
        self.gpu = threading.Lock()
        self.log_lock = threading.Lock()

    @property
    def ready(self):
        return self.default in self.engines

    def _size(self, model):
        if model not in self.sizes:
            try:
                self.sizes[model] = self.specs[model].weights_gib()
            except OSError:
                self.sizes[model] = 0.0
        return self.sizes[model]

    def _engine(self, model):
        """Called with the GPU lock held: the resident engine for `model`, loading (and evicting) as needed."""
        if model in self.engines:
            self.engines.move_to_end(model)
            return self.engines[model]
        need = self._size(model)
        while self.engines and sum(self._size(m) for m in self.engines) + need > self.budget:
            old_id, old = self.engines.popitem(last=False)
            close = getattr(old, 'close', None)
            if close:
                close()
            self.log({'t': int(time.time()), 'event': 'unloaded', 'model': old_id})
        t0 = time.monotonic()
        try:
            engine = self.factory(self.specs[model])
        except Exception as e:
            self.load_error[model] = f'{type(e).__name__}: {e}'
            raise RuntimeError(f'model {model} failed to load') from e
        self.load_error.pop(model, None)
        self.engines[model] = engine
        self.log({'t': int(time.time()), 'event': 'loaded', 'model': model, 'load_s': round(time.monotonic() - t0, 1)})
        return engine

    def preload(self, model=None):
        with self.gpu:
            try:
                self._engine(model or self.default)
            except RuntimeError:
                pass  # recorded in load_error; health reports it

    def log(self, entry):
        with self.log_lock, open(os.path.join(self.out_dir, 'requests.jsonl'), 'a', encoding='utf-8') as f:
            f.write(json.dumps(entry) + '\n')

    def generate(self, params, client):
        if not self.gpu.acquire(timeout=GPU_WAIT):
            raise TimeoutError('image generator busy')
        try:
            engine = self._engine(params['model'])
            t0 = time.monotonic()
            pngs = engine.generate(params['prompt'], params['width'], params['height'], params['steps'],
                                   params['guidance'], params['seeds'])
            elapsed = round(time.monotonic() - t0, 2)
        finally:
            self.gpu.release()
        created = int(time.time())
        items = []
        for seed, png in zip(params['seeds'], pngs):
            image_id = secrets.token_hex(10)
            with open(os.path.join(self.out_dir, image_id + '.png'), 'wb') as f:
                f.write(png)
            meta = {'id': image_id, 'created': created, 'model': params['model'], 'prompt': params['prompt'],
                    'seed': seed, 'width': params['width'], 'height': params['height'], 'steps': params['steps'],
                    'guidance_scale': params['guidance'], 'elapsed_s': elapsed, 'client': client}
            with open(os.path.join(self.out_dir, image_id + '.json'), 'w', encoding='utf-8') as f:
                json.dump(meta, f, indent=1)
            items.append((image_id, seed, png))
        return created, elapsed, items


def create_server(gen, host='127.0.0.1', port=19480):

    class BoundedServer(ThreadingHTTPServer):
        daemon_threads = True

        def __init__(self, address, handler):
            super().__init__(address, handler)
            self.slots = threading.BoundedSemaphore(MAX_CONNECTIONS)

        def process_request(self, request, client_address):
            if not self.slots.acquire(blocking=False):
                request.close()
                return
            try:
                super().process_request(request, client_address)
            except BaseException:
                self.slots.release()
                raise

        def process_request_thread(self, request, client_address):
            try:
                super().process_request_thread(request, client_address)
            finally:
                self.slots.release()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def setup(self):
            self.request.settimeout(SOCKET_TIMEOUT)
            super().setup()

        def base_url(self):
            host = self.headers.get('Host') or f'127.0.0.1:{self.server.server_address[1]}'
            if not re.fullmatch(r'[A-Za-z0-9.\-\[\]:]+', host):
                host = f'127.0.0.1:{self.server.server_address[1]}'
            return f'http://{host}'

        def do_GET(self):
            path = self.path.split('?', 1)[0]
            if path == '/health':
                body = {'default': gen.default, 'loaded': list(gen.engines)}
                if gen.ready:
                    self.reply(200, {'status': 'ok', **body})
                else:
                    err = gen.load_error.get(gen.default)
                    self.reply(503, {'status': 'failed' if err else 'loading', 'error': err, **body})
            elif path in ('/v1/models', '/models'):
                self.reply(200, {'object': 'list', 'default': gen.default, 'data': [
                    spec.describe(mid in gen.engines) for mid, spec in gen.specs.items()]})
            elif path.startswith('/v1/images/files/'):
                stem, _, ext = path.rsplit('/', 1)[1].partition('.')
                fpath = os.path.join(gen.out_dir, f'{stem}.{ext}')
                if not ID_RE.match(stem) or ext not in ('png', 'json') or not os.path.isfile(fpath):
                    return self.error(404, 'not found', 'not_found')
                with open(fpath, 'rb') as f:
                    self.send_bytes(200, f.read(), 'image/png' if ext == 'png' else 'application/json')
            else:
                self.error(404, 'not found', 'not_found')

        def do_POST(self):
            path = self.path.split('?', 1)[0]
            if path not in ('/v1/images/generations', '/images/generations'):
                return self.error(404, 'not found', 'not_found')
            size = self.headers.get('Content-Length', '')
            if not size.isdecimal() or not 1 <= int(size) <= MAX_BODY:
                return self.error(413, 'request body missing or too large', 'invalid_request_error')
            client = self.client_address[0]
            try:
                req = json.loads(self.rfile.read(int(size)))
            except json.JSONDecodeError:
                return self.error(400, 'request body is not valid JSON', 'invalid_request_error')
            except (socket.timeout, TimeoutError):
                return self.error(408, 'request body timed out', 'invalid_request_error')
            except ValueError:
                return self.error(400, 'request body is not valid UTF-8 JSON', 'invalid_request_error')
            try:
                params = parse_request(req, gen.specs, gen.default)
                check_prompt(params['prompt'], gen.deny)
            except PolicyError as e:
                gen.log({'t': int(time.time()), 'client': client, 'model': req.get('model'), 'prompt': req.get('prompt'),
                         'refused': True})
                return self.error(400, str(e), 'content_policy_violation')
            except ValueError as e:
                return self.error(400, str(e), 'invalid_request_error')
            try:
                created, elapsed, items = gen.generate(params, client)
            except TimeoutError as e:
                return self.error(503, str(e), 'server_busy')
            except RuntimeError as e:
                return self.error(503, str(e), 'model_unavailable')
            except Exception as e:
                gen.log({'t': int(time.time()), 'client': client, 'model': params['model'], 'prompt': params['prompt'],
                         'error': f'{type(e).__name__}: {e}'})
                return self.error(500, 'image generation failed', 'server_error')
            gen.log({'t': created, 'client': client, 'model': params['model'], 'prompt': params['prompt'],
                     'ids': [i for i, _, _ in items], 'seeds': params['seeds'],
                     'size': f"{params['width']}x{params['height']}", 'steps': params['steps'], 'elapsed_s': elapsed})
            data = []
            for image_id, seed, png in items:
                # like OpenAI: url or b64_json, never both (clients that see a url fetch it again)
                entry = {'id': image_id, 'seed': seed, 'revised_prompt': params['prompt']}
                if params['format'] == 'b64_json':
                    entry['b64_json'] = base64.b64encode(png).decode()
                else:
                    entry['url'] = f'{self.base_url()}/v1/images/files/{image_id}.png'
                data.append(entry)
            self.reply(200, {'created': created, 'data': data, 'model': params['model'],
                             'size': f"{params['width']}x{params['height']}", 'steps': params['steps'],
                             'guidance_scale': params['guidance'], 'elapsed_s': elapsed})

        def error(self, status, message, code):
            self.reply(status, {'error': {'message': message, 'type': code, 'code': code}})

        def reply(self, status, value):
            self.send_bytes(status, json.dumps(value).encode(), 'application/json')

        def send_bytes(self, status, body, ctype):
            try:
                self.send_response(status)
                self.send_header('Content-Type', ctype)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, socket.timeout):
                pass

        def log_message(self, format, *args):
            pass  # requests are logged to requests.jsonl, not the journal

    return BoundedServer((host, port), Handler)


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--host', default='127.0.0.1')
    p.add_argument('--port', type=int, default=19480)
    p.add_argument('--models-file', required=True, help='JSON: {"default", "budget_gib", "models": {id: {path, ...}}}')
    p.add_argument('--out-dir', default=os.path.expanduser('~/imagegen'))
    p.add_argument('--deny-file', default='', help='extra refusals: one case-insensitive regex per line')
    a = p.parse_args()
    specs, default, budget = load_models(a.models_file)
    service = ImageGen(a.out_dir, specs, default, budget, load_deny(a.deny_file))
    # listen first, so health answers 503 "loading" while the default model's weights come off the disk
    server = create_server(service, a.host, a.port)
    threading.Thread(target=service.preload, daemon=True).start()
    with server:
        server.serve_forever()
