# Qwen4-35B-A3B FP8 as the resident model, on dw-spark1: 2026-12-09

Decision (David): serve Qwen 4 on dw-spark1 in place of GLM-5.3-Flash 2.5bpw, with Hermes and open-webui on it. It replaces
`qwen38-flash-next-spark1` as the model on dw-spark0:19435.

## Why

Both models ran the same battery on one Spark each, at high effort:

| | Qwen4-35B FP8 | GLM-5.3-Flash 2.5bpw |
|---|---|---|
| reasoning | 298/302 | 297/302 |
| work (as recorded) | 402/438 | 407/438 |
| vision | 75/78 | 75/78 |
| agent tools | 12/12 | 12/12 |
| tok/s at 1/2/4 streams | 82.3 / 80.8 / 115.5 | 33.2 / 48.9 / 64.7 |
| 500K retrieval | found, 107.5 s | found, 397.3 s |
| lowest MemAvailable | 50.26 GiB (512K window, 16 streams) | 5.94 GiB (768K window, 4 streams) |

Full reports: [Qwen 4](qwen4-35b-fp8-20261210T015516Z/REPORT.md), [GLM](glm53-single-2.5bpw-20261210T005311Z/REPORT.md).

- Qwen 4 needs thinking. With it off, the leaderboard run gave 368 work and 234 reasoning, below GLM at low effort (393 / 285).
- Qwen 4 wrote about 2.3 times as many tokens as GLM at high effort, so its suites took slightly longer despite the faster decode.

## Grader fault, not fixed

The `stream_reassembler` sandbox lacks `isinstance`, `str` and `memoryview`. Qwen 4's high-effort answer uses them and was recorded
as 2/24; with those builtins allowed it scores 24/24, which makes its work score 424/438. GLM's 407 does not change. The recorded
files and the grader are as they were.

## 1M window

Served at 1048576 tokens and 16 streams on dw-spark1 ([raw results](qwen4-35b-spark1-1m-20261210T061935Z/1m-check.json),
`evals/diagnostics/qwen4_1m_check.py`):

| check | result |
|---|---|
| four facts in 472K / 708K / 897K prompt tokens | 4/4 each, 98.2 / 175.7 / 236.1 s |
| two prompts of 378K at once | 4/4 each, 167 s |
| one reply of 60,894 tokens (integers 1 to 12000) | all correct |
| lowest dw-spark1 MemAvailable | 54.6 GiB |

The 236K row in the raw file (1.7 s) hit the prompt cache; its first run took 49.0 s. These are retrieval checks, not a test of
reasoning over a long context. One stream can hold the full window; the other 15 share a pool of about 1.46M tokens.

## Serving

`scripts/qwen4-35b-spark1.sh`, `inventory/machines/dw-spark0/models.d/qwen4-35b-spark1.conf`. Recipe:
MiaAI-Lab/Qwen4-35B-FP8-DGX-Spark at 9d5ad0d. Changes from its defaults: 24 GiB reserve instead of 2, no automatic container
restart, an API key, and a bind to the fabric address only. The server also answers to `qwen38-flash-next-spark1` for clients that
still use that name. `qwen38-flash-next-spark1` itself moved to :19444.
