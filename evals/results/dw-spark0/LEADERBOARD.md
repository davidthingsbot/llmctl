# dw-spark0 leaderboard

Clean sweep, all three tiers, 12k-token floor. Tier columns are legacy / easy / medium / hard. `(cold)` = no retry; `(retry×N)` = N tasks got a do-over, credited at 0.7. Fable 5.1 answered offline and is the harness reference: anything it does not max is a harness suspect.

| model | work L/E/M/H = total | reasoning L/E/M/H = total | concurrency 1/2/4/8 tok/s | tokens | wall |
|---|---|---|---|---:|---:|
| **Fable 5.1 (reference)** | 100 / 64 / 154 / 120 = **438**/438 | 100 / 56 / 68 / 78 = **302**/302 | — | — | — |
| `glm53-flash-nvfp4` | 96 / 64 / 153 / 102 = **415**/438 (retry×4) | 85 / 56 / 60 / 78 = **279**/302 (retry×8) | 14 / 26 / 44 / 70 / 98 / 80 (…/16/32 streams) | 19282 | 23 min |
| `deepseek-v4-flash` | 94 / 64 / 135 / 117 = **410**/438 (retry×5) | 80 / 42 / 31 / 39 = **192**/302 (retry×11) | 34 / 54 / 77 / 113 / 118 (…/16 streams) | 13006 | 4 min |
| `qwen38-flash-next` | 98 / 64 / 136 / 111 = **409**/438 (retry×5) | 78 / 56 / 46 / 32 = **212**/302 (retry×9) | 22 / 36 / 48 / 48 | 19152 | 15 min |
| `nemotron-120b` | 96 / 61 / 122 / 117 = **396**/438 (retry×7) | 83 / 42 / 31 / 36 = **192**/302 (retry×12) | 15 / 24 / 41 / 62 | 14655 | 17 min |
| `glm53-flash-single` | 100 / 64 / 143 / 86 = **393**/438 (retry×4) | 91 / 56 / 60 / 78 = **285**/302 (retry×6) | 31 / 46 / 63 / 62 / 62 (…/16 streams) | 21416 | 8 min |
| `qwen38-flash-next-nvfp4` | 100 / 64 / 118 / 111 = **393**/438 (retry×3) | 80 / 56 / 42 / 35 = **213**/302 (retry×10) | 20 / 33 / 42 / 70 / 116 (…/16 streams) | 20037 | 12 min |
| `deepseek-flash-150b` | 94 / 64 / 132 / 98 = **388**/438 (retry×8) | 69 / 56 / 22 / 27 = **174**/302 (retry×14) | 15 / 14 / 34 / 33 | 30904 | 35 min |
| `qwen38-27b-fp8` | 92 / 64 / 118 / 109 = **383**/438 (retry×6) | 75 / 48 / 37 / 67 = **227**/302 (retry×10) | 8 / 14 / 29 / 56 | 24128 | 54 min |
| `qwen38-flash-next-tp2` | 94 / 59 / 110 / 120 = **383**/438 (retry×7) | 76 / 52 / 46 / 35 = **209**/302 (retry×10) | 31 / 45 / 89 / 141 / 154 (…/16 streams) | 28051 | 10 min |
| `qwen38-27b-nvfp4` | 86 / 64 / 130 / 92 = **372**/438 (retry×8) | 79 / 48 / 51 / 30 = **208**/302 (retry×11) | 11 / 20 / 41 / 78 | 21815 | 34 min |
| `qwen4-35b-fp8` | 100 / 54 / 133 / 81 = **368**/438 (retry×5) | 72 / 56 / 52 / 54 = **234**/302 (retry×10) | 52 / 71 / 92 / 143 / 182 (…/16 streams) | 19831 | 6 min |

## Cold vs retry — same model, same prompts

| model | suite | cold | retry-credited | Δ | first attempt of retry run | tasks changed by a do-over |
|---|---|---:|---:|---:|---:|---|
| `qwen38-27b-fp8` | work | 365 | **383** | +18 | 365 | acquisition_timing 0→1, verilog_hard 2→19 |
| `qwen38-27b-nvfp4` | work | 370 | **372** | +2 | 372 | — |
| `qwen38-27b-nvfp4` | reason | 208 | **208** | +0 | 208 | — |

_The 'first attempt of retry run' column is the retry run's own cold score; its difference from the cold column is run-to-run noise, not retry._

## Retry gaps (score_first → credited)

- `deepseek-flash-150b` embedded_c_review: 10 → retry 12 → credited **10**/12
- `deepseek-flash-150b` protocol_architecture: 16 → retry 16 → credited **16**/18
- `deepseek-flash-150b` acquisition_timing: 4 → retry 4 → credited **4**/6
- `deepseek-flash-150b` cobs_codec: 14 → retry 14 → credited **14**/24
- `deepseek-flash-150b` cuda_medium: 26 → retry 26 → credited **26**/26
- `deepseek-flash-150b` ml_medium: 14 → retry 0 → credited **14**/26
- `deepseek-flash-150b` verilog_hard: 5 → retry 12 → credited **8**/30
- `deepseek-flash-150b` cuda_hard: 30 → retry 30 → credited **30**/30
- `deepseek-flash-150b` logic_grid: 6 → retry 6 → credited **6**/12
- `deepseek-flash-150b` causal_inference: 4 → retry 4 → credited **4**/14
- `deepseek-flash-150b` bayesian_reasoning: 4 → retry 4 → credited **4**/12
- `deepseek-flash-150b` adversarial_epistemology: 12 → retry 14 → credited **12**/14
- `deepseek-flash-150b` value_of_information: 10 → retry 10 → credited **10**/12
- `deepseek-flash-150b` wason_selection: 9 → retry 9 → credited **9**/10
- `deepseek-flash-150b` complex_policy_reasoning: 12 → retry 12 → credited **12**/14
- `deepseek-flash-150b` physics_medium: 13 → retry 13 → credited **13**/16
- `deepseek-flash-150b` optimization_medium: 0 → retry 0 → credited **0**/16
- `deepseek-flash-150b` causal_medium: 9 → retry 9 → credited **9**/18
- `deepseek-flash-150b` sizing_medium: 0 → retry 0 → credited **0**/18
- `deepseek-flash-150b` physics_hard: 0 → retry 0 → credited **0**/20
- `deepseek-flash-150b` optimization_hard: 4 → retry 4 → credited **4**/22
- `deepseek-flash-150b` sizing_hard: 3 → retry 3 → credited **3**/16
- `deepseek-v4-flash` embedded_c_review: 10 → retry 12 → credited **10**/12
- `deepseek-v4-flash` long_context_retrieval: 14 → retry 16 → credited **14**/16
- `deepseek-v4-flash` acquisition_timing: 4 → retry 4 → credited **4**/6
- `deepseek-v4-flash` cobs_codec: 5 → retry 7 → credited **5**/24
- `deepseek-v4-flash` verilog_hard: 27 → retry 27 → credited **27**/30
- `deepseek-v4-flash` logic_grid: 3 → retry 3 → credited **3**/12
- `deepseek-v4-flash` causal_inference: 5 → retry 12 → credited **8**/14
- `deepseek-v4-flash` bayesian_reasoning: 8 → retry 8 → credited **8**/12
- `deepseek-v4-flash` value_of_information: 11 → retry 11 → credited **11**/12
- `deepseek-v4-flash` sizing_easy: 0 → retry 0 → credited **0**/14
- `deepseek-v4-flash` physics_medium: 13 → retry 13 → credited **13**/16
- `deepseek-v4-flash` optimization_medium: 0 → retry 0 → credited **0**/16
- `deepseek-v4-flash` sizing_medium: 0 → retry 0 → credited **0**/18
- `deepseek-v4-flash` physics_hard: 12 → retry 12 → credited **12**/20
- `deepseek-v4-flash` optimization_hard: 4 → retry 4 → credited **4**/22
- `deepseek-v4-flash` sizing_hard: 3 → retry 3 → credited **3**/16
- `glm53-flash-nvfp4` bom_consolidation: 8 → retry 10 → credited **8**/10
- `glm53-flash-nvfp4` protocol_architecture: 16 → retry 18 → credited **16**/18
- `glm53-flash-nvfp4` cobs_codec: 23 → retry 24 → credited **23**/24
- `glm53-flash-nvfp4` verilog_hard: 12 → retry 12 → credited **12**/30
- `glm53-flash-nvfp4` logic_grid: 3 → retry 12 → credited **8**/12
- `glm53-flash-nvfp4` causal_inference: 12 → retry 14 → credited **12**/14
- `glm53-flash-nvfp4` bayesian_reasoning: 8 → retry 12 → credited **8**/12
- `glm53-flash-nvfp4` hypothesis_discrimination: 11 → retry 11 → credited **11**/12
- `glm53-flash-nvfp4` value_of_information: 10 → retry 12 → credited **10**/12
- `glm53-flash-nvfp4` complex_policy_reasoning: 12 → retry 14 → credited **12**/14
- `glm53-flash-nvfp4` physics_medium: 13 → retry 13 → credited **13**/16
- `glm53-flash-nvfp4` sizing_medium: 13 → retry 9 → credited **13**/18
- `glm53-flash-single` cobs_codec: 13 → retry 24 → credited **17**/24
- `glm53-flash-single` stream_reassembler: 20 → retry 24 → credited **20**/24
- `glm53-flash-single` cpp_hard: 0 → retry 30 → credited **21**/30
- `glm53-flash-single` verilog_hard: 5 → retry 0 → credited **5**/30
- `glm53-flash-single` causal_inference: 12 → retry 14 → credited **12**/14
- `glm53-flash-single` hypothesis_discrimination: 10 → retry 12 → credited **10**/12
- `glm53-flash-single` wason_selection: 6 → retry 10 → credited **7**/10
- `glm53-flash-single` complex_policy_reasoning: 12 → retry 14 → credited **12**/14
- `glm53-flash-single` physics_medium: 13 → retry 16 → credited **13**/16
- `glm53-flash-single` sizing_medium: 13 → retry 18 → credited **13**/18
- `nemotron-120b` bom_consolidation: 8 → retry 8 → credited **8**/10
- `nemotron-120b` protocol_architecture: 16 → retry 18 → credited **16**/18
- `nemotron-120b` ml_easy: 13 → retry 13 → credited **13**/16
- `nemotron-120b` cobs_codec: 15 → retry 15 → credited **15**/24
- `nemotron-120b` stream_reassembler: 20 → retry 20 → credited **20**/24
- `nemotron-120b` verilog_medium: 7 → retry 9 → credited **7**/26
- `nemotron-120b` verilog_hard: 27 → retry 12 → credited **27**/30
- `nemotron-120b` logic_grid: 3 → retry 6 → credited **4**/12
- `nemotron-120b` bayesian_reasoning: 8 → retry 8 → credited **8**/12
- `nemotron-120b` value_of_information: 9 → retry 9 → credited **9**/12
- `nemotron-120b` complex_policy_reasoning: 12 → retry 12 → credited **12**/14
- `nemotron-120b` sizing_easy: 0 → retry 0 → credited **0**/14
- `nemotron-120b` physics_medium: 13 → retry 13 → credited **13**/16
- `nemotron-120b` optimization_medium: 0 → retry 0 → credited **0**/16
- `nemotron-120b` sizing_medium: 0 → retry 0 → credited **0**/18
- `nemotron-120b` physics_hard: 12 → retry 12 → credited **12**/20
- `nemotron-120b` optimization_hard: 4 → retry 0 → credited **4**/22
- `nemotron-120b` causal_hard: 17 → retry 20 → credited **17**/20
- `nemotron-120b` sizing_hard: 3 → retry 3 → credited **3**/16
- `qwen38-27b-fp8` bom_consolidation: 9 → retry 10 → credited **9**/10
- `qwen38-27b-fp8` embedded_c_review: 10 → retry 10 → credited **10**/12
- `qwen38-27b-fp8` acquisition_timing: 0 → retry 2 → credited **1**/6
- `qwen38-27b-fp8` cobs_codec: 14 → retry 14 → credited **14**/24
- `qwen38-27b-fp8` ml_medium: 0 → retry 0 → credited **0**/26
- `qwen38-27b-fp8` verilog_hard: 2 → retry 27 → credited **19**/30
- `qwen38-27b-fp8` logic_grid: 3 → retry 6 → credited **4**/12
- `qwen38-27b-fp8` causal_inference: 10 → retry 11 → credited **10**/14
- `qwen38-27b-fp8` bayesian_reasoning: 4 → retry 4 → credited **4**/12
- `qwen38-27b-fp8` value_of_information: 8 → retry 8 → credited **8**/12
- `qwen38-27b-fp8` wason_selection: 9 → retry 10 → credited **9**/10
- `qwen38-27b-fp8` physics_easy: 6 → retry 6 → credited **6**/14
- `qwen38-27b-fp8` physics_medium: 8 → retry 8 → credited **8**/16
- `qwen38-27b-fp8` causal_medium: 13 → retry 13 → credited **13**/18
- `qwen38-27b-fp8` sizing_medium: 0 → retry 0 → credited **0**/18
- `qwen38-27b-fp8` physics_hard: 9 → retry 9 → credited **9**/20
- `qwen38-27b-nvfp4` bom_consolidation: 9 → retry 10 → credited **9**/10
- `qwen38-27b-nvfp4` embedded_c_review: 10 → retry 10 → credited **10**/12
- `qwen38-27b-nvfp4` protocol_architecture: 10 → retry 10 → credited **10**/18
- `qwen38-27b-nvfp4` acquisition_timing: 3 → retry 3 → credited **3**/6
- `qwen38-27b-nvfp4` cobs_codec: 15 → retry 15 → credited **15**/24
- `qwen38-27b-nvfp4` stream_reassembler: 20 → retry 24 → credited **20**/24
- `qwen38-27b-nvfp4` verilog_medium: 15 → retry 15 → credited **15**/26
- `qwen38-27b-nvfp4` verilog_hard: 2 → retry 2 → credited **2**/30
- `qwen38-27b-nvfp4` logic_grid: 6 → retry 6 → credited **6**/12
- `qwen38-27b-nvfp4` causal_inference: 10 → retry 13 → credited **10**/14
- `qwen38-27b-nvfp4` bayesian_reasoning: 4 → retry 4 → credited **4**/12
- `qwen38-27b-nvfp4` value_of_information: 11 → retry 11 → credited **11**/12
- `qwen38-27b-nvfp4` complex_policy_reasoning: 12 → retry 12 → credited **12**/14
- `qwen38-27b-nvfp4` physics_easy: 6 → retry 6 → credited **6**/14
- `qwen38-27b-nvfp4` physics_medium: 13 → retry 13 → credited **13**/16
- `qwen38-27b-nvfp4` sizing_medium: 4 → retry 4 → credited **4**/18
- `qwen38-27b-nvfp4` physics_hard: 6 → retry 6 → credited **6**/20
- `qwen38-27b-nvfp4` optimization_hard: 4 → retry 4 → credited **4**/22
- `qwen38-27b-nvfp4` sizing_hard: 0 → retry 0 → credited **0**/16
- `qwen38-flash-next` protocol_architecture: 16 → retry 16 → credited **16**/18
- `qwen38-flash-next` cuda_easy: 16 → retry 16 → credited **16**/16
- `qwen38-flash-next` cobs_codec: 14 → retry 14 → credited **14**/24
- `qwen38-flash-next` ml_medium: 0 → retry 26 → credited **18**/26
- `qwen38-flash-next` verilog_hard: 7 → retry 30 → credited **21**/30
- `qwen38-flash-next` logic_grid: 0 → retry 0 → credited **0**/12
- `qwen38-flash-next` bayesian_reasoning: 8 → retry 8 → credited **8**/12
- `qwen38-flash-next` value_of_information: 10 → retry 10 → credited **10**/12
- `qwen38-flash-next` complex_policy_reasoning: 10 → retry 12 → credited **10**/14
- `qwen38-flash-next` optimization_medium: 12 → retry 12 → credited **12**/16
- `qwen38-flash-next` sizing_medium: 0 → retry 0 → credited **0**/18
- `qwen38-flash-next` physics_hard: 9 → retry 9 → credited **9**/20
- `qwen38-flash-next` optimization_hard: 0 → retry 0 → credited **0**/22
- `qwen38-flash-next` sizing_hard: 3 → retry 3 → credited **3**/16
- `qwen38-flash-next-nvfp4` cobs_codec: 14 → retry 14 → credited **14**/24
- `qwen38-flash-next-nvfp4` ml_medium: 0 → retry 0 → credited **0**/26
- `qwen38-flash-next-nvfp4` verilog_hard: 5 → retry 30 → credited **21**/30
- `qwen38-flash-next-nvfp4` logic_grid: 0 → retry 0 → credited **0**/12
- `qwen38-flash-next-nvfp4` bayesian_reasoning: 8 → retry 8 → credited **8**/12
- `qwen38-flash-next-nvfp4` value_of_information: 11 → retry 11 → credited **11**/12
- `qwen38-flash-next-nvfp4` wason_selection: 9 → retry 9 → credited **9**/10
- `qwen38-flash-next-nvfp4` complex_policy_reasoning: 12 → retry 12 → credited **12**/14
- `qwen38-flash-next-nvfp4` optimization_medium: 0 → retry 12 → credited **8**/16
- `qwen38-flash-next-nvfp4` sizing_medium: 0 → retry 0 → credited **0**/18
- `qwen38-flash-next-nvfp4` physics_hard: 12 → retry 12 → credited **12**/20
- `qwen38-flash-next-nvfp4` optimization_hard: 0 → retry 0 → credited **0**/22
- `qwen38-flash-next-nvfp4` sizing_hard: 3 → retry 3 → credited **3**/16
- `qwen38-flash-next-tp2` embedded_c_review: 10 → retry 10 → credited **10**/12
- `qwen38-flash-next-tp2` protocol_architecture: 16 → retry 18 → credited **16**/18
- `qwen38-flash-next-tp2` acquisition_timing: 4 → retry 6 → credited **4**/6
- `qwen38-flash-next-tp2` cuda_easy: 6 → retry 16 → credited **11**/16
- `qwen38-flash-next-tp2` cobs_codec: 14 → retry 14 → credited **14**/24
- `qwen38-flash-next-tp2` cpp_medium: 0 → retry 28 → credited **20**/28
- `qwen38-flash-next-tp2` ml_medium: 0 → retry 0 → credited **0**/26
- `qwen38-flash-next-tp2` logic_grid: 0 → retry 0 → credited **0**/12
- `qwen38-flash-next-tp2` bayesian_reasoning: 4 → retry 4 → credited **4**/12
- `qwen38-flash-next-tp2` value_of_information: 10 → retry 10 → credited **10**/12
- `qwen38-flash-next-tp2` complex_policy_reasoning: 12 → retry 12 → credited **12**/14
- `qwen38-flash-next-tp2` sizing_easy: 0 → retry 14 → credited **10**/14
- `qwen38-flash-next-tp2` optimization_medium: 12 → retry 4 → credited **12**/16
- `qwen38-flash-next-tp2` sizing_medium: 0 → retry 0 → credited **0**/18
- `qwen38-flash-next-tp2` physics_hard: 12 → retry 12 → credited **12**/20
- `qwen38-flash-next-tp2` optimization_hard: 0 → retry 0 → credited **0**/22
- `qwen38-flash-next-tp2` sizing_hard: 3 → retry 3 → credited **3**/16
- `qwen4-35b-fp8` cuda_easy: 6 → retry 6 → credited **6**/16
- `qwen4-35b-fp8` cobs_codec: 11 → retry 13 → credited **11**/24
- `qwen4-35b-fp8` cuda_medium: 9 → retry 26 → credited **18**/26
- `qwen4-35b-fp8` cpp_hard: 16 → retry 16 → credited **16**/30
- `qwen4-35b-fp8` verilog_hard: 5 → retry 0 → credited **5**/30
- `qwen4-35b-fp8` logic_grid: 0 → retry 3 → credited **2**/12
- `qwen4-35b-fp8` causal_inference: 8 → retry 12 → credited **8**/14
- `qwen4-35b-fp8` bayesian_reasoning: 8 → retry 8 → credited **8**/12
- `qwen4-35b-fp8` hypothesis_discrimination: 11 → retry 11 → credited **11**/12
- `qwen4-35b-fp8` adversarial_epistemology: 12 → retry 14 → credited **12**/14
- `qwen4-35b-fp8` value_of_information: 7 → retry 7 → credited **7**/12
- `qwen4-35b-fp8` physics_medium: 13 → retry 13 → credited **13**/16
- `qwen4-35b-fp8` sizing_medium: 5 → retry 5 → credited **5**/18
- `qwen4-35b-fp8` physics_hard: 9 → retry 9 → credited **9**/20
- `qwen4-35b-fp8` sizing_hard: 3 → retry 3 → credited **3**/16
