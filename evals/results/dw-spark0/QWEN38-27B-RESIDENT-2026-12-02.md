# Qwen3.8-27B NVFP4 as dw-spark0's resident model — 2026-12-02

Decision (David): replace the two-Spark GLM-5.3 TensorFold with a single-Spark model that leaves the GB10's
unified memory for GPU speech and other work. Flash-Next NVFP4 was tried first and rejected on memory.

## Why not Flash-Next NVFP4

`flashnext-nvfp4-single.sh` defaults to `GPU_UTIL=0.80`: with it resident, MemAvailable was ~12 GiB, and
`llmctl service up whisper` died at start with `CUDA error: out of memory` (ggml_cuda_init). Its agent results
were good (`qwen38-flash-next-nvfp4-agent-20261203T003430Z`: 10/12, ~2–5 s per tool round; baseline sweep
18.6 / 37.7 / 67.8 tok/s at 1 / 4 / 8 streams, `qwen38-flash-next-nvfp4-concurrency-20261203T003724Z`).

## Getting the 27B to start under vLLM 0.28.0 (two latent faults, not the new flags)

1. A cached AOT-compiled graph (`~/.cache/vllm/torch_compile_cache/torch_aot_compile/d82863b6…`, 2026-09-01)
   referenced `torch.ops.vllm.flashinfer_mm_fp4` before `vllm.utils.flashinfer` registered it:
   `AttributeError: '_OpNamespace' 'vllm' object has no attribute 'flashinfer_mm_fp4'`. Fresh compiles work;
   every restart from that cache fails. Fix: `VLLM_USE_AOT_COMPILE=0`.
2. `has_flashinfer()` requires `nvcc` on PATH (no flashinfer-cubin). The llmctl unit's PATH lacks
   `/usr/local/cuda/bin`, so the engine raised `FlashInfer backend is not available` and systemd restarted it
   silently until llmctl's 1800 s timeout. Fix: `CUDA_HOME=/usr/local/cuda; PATH=/usr/local/cuda/bin:$PATH`.

Both are in `ENV_EXTRA`. The model also now serves tools: `--enable-auto-tool-choice --tool-call-parser
qwen3_coder` and `--default-chat-template-kwargs '{"enable_thinking": false}'`. `--reasoning-parser qwen3` stays
off (it swallows responses on 0.28.0, see the fp8 conf), so a client that turns thinking ON gets the reasoning
and `</think>` inline in `content`.

## Results (`qwen38-27b-nvfp4-agent-20261203T020949Z`, `…-concurrency-…`)

- Agent tool suite (`evals/agent_tool_suite.py`): **11/12**. Single call, 8/8 round trips with no trailing
  tool call (the OpenClaw loop), lookup→calculate→answer chain, 3 parallel calls, 60K-token needle → tool call,
  all in both modes; ~4–11 s per round. `tool_choice: "none"` with thinking off returns an empty reply (Flash-Next
  does the same in both modes).
- Memory: ~33 GiB resident at `GPU_UTIL=0.29`; **79 GiB available** with the model, whisper (GPU) and
  Kokoro (CPU) all running.
- Concurrency (`evals/concurrency_sweep.py`, 200 tokens) alone → with a continuous Kokoro→whisper loop:
  1 stream 11.2 → 9.7 tok/s, 4 streams 40.6 → 35.6, 8 streams 73.5 → 68.7.
- Speech (`evals/diagnostics/speech_load.py`, 4.2 s sentences) alone → beside the LLM sweep: Kokoro 0.82 →
  1.83 s, whisper 0.24 → 0.63 s; 0 errors either way. (The "recognised" count misses "Summarise" →
  "Summarize"; it is a first-word check, not an accuracy measure.)

## Not measured

MTP / speculative decoding on this vLLM (the DW-ASUS 0.29 run with MTP-3 reached ~50 tok/s); vision;
GPU Kokoro; long agent sessions under real Kina traffic.
