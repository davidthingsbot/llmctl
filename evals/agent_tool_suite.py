#!/usr/bin/env python3
"""Agent tool-use suite for an OpenAI-compatible chat endpoint.

The leaderboard suites measure answers; this measures the agent loop a client
like Kina or OpenClaw runs: tool calls with schema-valid arguments, a final
answer after tool results WITHOUT another tool call (the OpenClaw failure:
Qwen3.6 on vLLM attached a call to every final reply, 113 rounds in one turn),
multi-step chains, parallel calls, tool_choice "none", and a long-context
needle that must drive a call. Each case runs with thinking off and on.

  python3 evals/agent_tool_suite.py --base http://127.0.0.1:8002/v1 \
      --model qwen3.8-flash-next --out evals/results/dw-spark0/<run-dir>

Stdlib only. Writes summary.json plus one JSONL line per request.
"""
import argparse
import json
import os
import random
import time
import urllib.request

TOOLS = [
    {"type": "function", "function": {
        "name": "get_weather", "description": "Current weather for one city.",
        "parameters": {"type": "object", "properties": {
            "city": {"type": "string"},
            "unit": {"type": "string", "enum": ["celsius", "fahrenheit"]}},
            "required": ["city", "unit"], "additionalProperties": False}}},
    {"type": "function", "function": {
        "name": "lookup_order", "description": "Look up an order by its id; returns items and unit prices.",
        "parameters": {"type": "object", "properties": {"order_id": {"type": "string"}},
                       "required": ["order_id"], "additionalProperties": False}}},
    {"type": "function", "function": {
        "name": "calculate", "description": "Evaluate an arithmetic expression exactly.",
        "parameters": {"type": "object", "properties": {"expression": {"type": "string"}},
                       "required": ["expression"], "additionalProperties": False}}},
]
WEATHER = {"oslo": "-3 C, snow", "lisbon": "17 C, clear", "tokyo": "9 C, cloudy", "lima": "21 C, overcast"}
ORDERS = {"A-1042": {"items": [{"sku": "bolt", "qty": 120, "unit_price": 0.35}, {"sku": "nut", "qty": 120, "unit_price": 0.12}]}}


def run_tool(name, args):
    if name == "get_weather":
        return {"city": args.get("city"), "weather": WEATHER.get(str(args.get("city", "")).lower(), "unknown city")}
    if name == "lookup_order":
        return ORDERS.get(args.get("order_id"), {"error": "no such order"})
    if name == "calculate":
        expr = str(args.get("expression", ""))
        if not set(expr) <= set("0123456789.+-*/() "):
            return {"error": "unsupported expression"}
        return {"result": round(eval(expr, {"__builtins__": {}}), 6)}  # charset-checked above
    return {"error": "unknown tool"}


def valid_args(name, args):
    schema = next(t["function"]["parameters"] for t in TOOLS if t["function"]["name"] == name)
    if not isinstance(args, dict) or set(args) - set(schema["properties"]) or not set(schema["required"]) <= set(args):
        return False
    return all("enum" not in spec or args.get(key) in spec["enum"] for key, spec in schema["properties"].items())


class Client:
    def __init__(self, base, model, key, log, thinking):
        self.base, self.model, self.key, self.log, self.thinking = base.rstrip("/"), model, key, log, thinking

    def chat(self, messages, **extra):
        body = {"model": self.model, "messages": messages, "tools": TOOLS, "temperature": 0.2, "max_tokens": 2048,
                "chat_template_kwargs": {"enable_thinking": self.thinking}, **extra}
        req = urllib.request.Request(self.base + "/chat/completions", json.dumps(body).encode(),
                                     {"Content-Type": "application/json", **({"Authorization": "Bearer " + self.key} if self.key else {})})
        t0 = time.time()
        with urllib.request.urlopen(req, timeout=600) as r:
            out = json.load(r)
        dt = time.time() - t0
        self.log.write(json.dumps({"thinking": self.thinking, "seconds": round(dt, 3), "request": body, "response": out}) + "\n")
        self.log.flush()
        return out["choices"][0]["message"], out.get("usage", {}), dt


def calls_of(msg):
    out = []
    for c in msg.get("tool_calls") or []:
        try: args = json.loads(c["function"]["arguments"] or "{}")
        except (ValueError, TypeError): args = None
        out.append((c.get("id"), c["function"]["name"], args))
    return out


def loop(client, messages, max_rounds=6):
    """Run the agent loop; returns (final_text, rounds, calls, schema_ok, final_had_call)."""
    calls, schema_ok = [], True
    for rounds in range(1, max_rounds + 1):
        msg, _, _ = client.chat(messages)
        cs = calls_of(msg)
        if not cs:
            return msg.get("content") or "", rounds, calls, schema_ok, False
        messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": msg["tool_calls"]})
        for cid, name, args in cs:
            calls.append(name)
            schema_ok &= args is not None and valid_args(name, args)
            messages.append({"role": "tool", "tool_call_id": cid, "content": json.dumps(run_tool(name, args or {}))})
    return "", max_rounds, calls, schema_ok, True


SYSTEM = {"role": "system", "content": "You are an assistant with tools. Use a tool when it is needed; when you have what you need, answer in plain text without calling tools again."}


def case_single(c):
    msg, _, dt = c.chat([SYSTEM, {"role": "user", "content": "What's the weather in Oslo, in celsius?"}])
    cs = calls_of(msg)
    ok = len(cs) == 1 and cs[0][1] == "get_weather" and valid_args("get_weather", cs[0][2]) and str(cs[0][2].get("city", "")).lower() == "oslo"
    return {"pass": ok, "seconds": round(dt, 2), "calls": [x[1:] for x in cs]}


def case_roundtrip(c, trials=8):
    fails = 0
    for i in range(trials):
        city = random.Random(i).choice(list(WEATHER))
        final, rounds, calls, schema_ok, final_had_call = loop(c, [SYSTEM, {"role": "user", "content": f"Is it warmer than 10 C in {city.title()} right now? Use celsius."}])
        good = (not final_had_call) and rounds <= 3 and schema_ok and calls.count("get_weather") >= 1 and WEATHER[city].split()[0].lstrip("-") in final.replace("−", "-")
        fails += not good
    return {"pass": fails == 0, "trials": trials, "failures": fails}


def case_chain(c):
    final, rounds, calls, schema_ok, final_had_call = loop(c, [SYSTEM, {"role": "user", "content": "What is the total cost of order A-1042? Use the calculate tool for the arithmetic, then tell me the total in dollars."}])
    ok = (not final_had_call) and schema_ok and "lookup_order" in calls and "calculate" in calls and "56.4" in final.replace(",", "")
    return {"pass": ok, "rounds": rounds, "calls": calls, "final": final[:200]}


def case_parallel(c):
    msg, _, dt = c.chat([SYSTEM, {"role": "user", "content": "Get the current weather in Oslo, Lisbon and Tokyo (celsius)."}], parallel_tool_calls=True)
    cs = calls_of(msg)
    cities = {str((a or {}).get("city", "")).lower() for _, n, a in cs if n == "get_weather"}
    return {"pass": cities >= {"oslo", "lisbon", "tokyo"}, "calls_in_one_message": len(cs), "seconds": round(dt, 2)}


def case_none(c):
    msg, _, _ = c.chat([SYSTEM, {"role": "user", "content": "What's the weather in Lima?"}], tool_choice="none")
    return {"pass": not calls_of(msg) and bool((msg.get("content") or "").strip())}


def case_long_context(c, approx_tokens):
    rng = random.Random(7)
    words = "rotor stator flange gasket bearing shim torque spline collar bushing".split()
    filler = []
    # A 12-word sentence of these words is ~18 tokens (69,433 prompt tokens for 3,900 sentences, measured).
    while len(filler) * 18 < approx_tokens:
        filler.append(" ".join(rng.choice(words) for _ in range(12)) + ".")
    needle = "The order the customer is asking about has id A-1042."
    filler.insert(len(filler) * 2 // 3, needle)
    t0 = time.time()
    final, rounds, calls, schema_ok, final_had_call = loop(c, [SYSTEM, {"role": "user", "content": "Maintenance log follows.\n\n" + " ".join(filler) + "\n\nUsing the order id mentioned somewhere in the log, look up that order and tell me how many bolts it contains."}])
    return {"pass": "lookup_order" in calls and schema_ok and not final_had_call and "120" in final, "approx_tokens": approx_tokens,
            "rounds": rounds, "seconds": round(time.time() - t0, 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True); ap.add_argument("--model", required=True)
    ap.add_argument("--key", default=os.environ.get("OPENAI_API_KEY", ""))
    ap.add_argument("--out", required=True); ap.add_argument("--long-tokens", type=int, default=60000)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    summary = {"base": a.base, "model": a.model, "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "modes": {}}
    with open(os.path.join(a.out, "requests.jsonl"), "w") as log:
        for thinking in (False, True):
            c = Client(a.base, a.model, a.key, log, thinking)
            res = {}
            for name, fn in [("single_call", case_single), ("roundtrip_no_trailing_call", case_roundtrip), ("multi_step_chain", case_chain),
                             ("parallel_calls", case_parallel), ("tool_choice_none", case_none),
                             ("long_context_needle", lambda cl: case_long_context(cl, a.long_tokens))]:
                try: res[name] = fn(c)
                except Exception as e: res[name] = {"pass": False, "error": repr(e)[:300]}
                print(("thinking " if thinking else "no-think ") + f"{name}: {'PASS' if res[name].get('pass') else 'FAIL'} {json.dumps({k: v for k, v in res[name].items() if k != 'pass'})[:160]}", flush=True)
            summary["modes"]["thinking" if thinking else "no_thinking"] = res
    summary["finished"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    summary["passed"] = sum(r.get("pass", False) for m in summary["modes"].values() for r in m.values())
    summary["total"] = sum(len(m) for m in summary["modes"].values())
    with open(os.path.join(a.out, "summary.json"), "w") as f: json.dump(summary, f, indent=2)
    print(f"{summary['passed']}/{summary['total']} passed -> {a.out}/summary.json")


if __name__ == "__main__":
    main()
