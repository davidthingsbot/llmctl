# Qwen4-35B-A3B-FP8 on dw-spark0: battery

Status: complete. Window 524288, 16 streams. Restarts: 0. Lowest spark0 MemAvailable: 50.26 GiB.

Leaderboard rows: both Qwens with thinking off, GLM at effort low. Flash-Next high-effort figures are from two Sparks at xhigh (2026-09-17).

| test | Qwen4-35B, 1 Spark | GLM-5.3-Flash 2.5bpw, 1 Spark | Qwen3.8 Flash-Next |
|---|---|---|---|
| work, leaderboard | 368/438 | 393/438 | 393/438 |
| reasoning, leaderboard | 234/302 | 285/302 | 213/302 |
| tok/s at 1/2/4/8/16 | 52.2 / 70.8 / 91.8 / 142.8 / 181.5 | 31.1 / 45.5 / 63.2 / 62.2 / 62.4 | 20 / 33 / 42 / 70 / 116 |
| agent tools | 12/12 | 12/12 | 10/12 |
| reasoning, high effort | 298/302 | 297/302 | 287/302 |
| work, high effort | 402/438 | 407/438 | 357/438 |
| vision, high effort | 75/78 | 75/78 | 74/78 |
| tok/s at 1/2/4, thinking high | 82.3 / 80.8 / 115.5 | 33.2 / 48.9 / 64.7 | not run |
| tok/s at 1/2/4, thinking off | 67.7 / 89.3 / 137.6 | 33.0 / 45.7 / 60.6 | not run |
| retrieval 32000 | found, 5.8 s | found, 23.7 s | not run |
| retrieval 100000 | found, 18.7 s | found, 74.3 s | not run |
| retrieval 200000 | found, 37.8 s | found, 150.4 s | not run |
| retrieval 500000 | found, 107.5 s | found, 397.3 s | not run |

Failed stages: {}
Tasks with request errors: {}
