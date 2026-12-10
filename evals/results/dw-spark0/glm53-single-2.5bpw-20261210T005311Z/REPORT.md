# GLM-5.3-Flash EXL3 2.5bpw on one Spark: battery

Status: complete. Server restarts during the run: 0. Lowest spark1 MemAvailable: 5.94 GiB.

## High effort (same settings as the two-Spark TR3 4bpw run of 2026-10-08)

| test | this model, 1 Spark | TR3 4bpw, 2 Sparks |
|---|---|---|
| reasoning | 297/302 | 298/302 |
| work | 407/438 | 417/438 |
| vision | 75/78 | 70/78 |
| tok/s at 1/2/4, thinking high | 33.2 / 48.9 / 64.7 | 45.0 / 83.2 / 147.5 |
| tok/s at 1/2/4, thinking off | 33.0 / 45.7 / 60.6 | 42.0 / 60.3 / 108.6 |

## Leaderboard settings

| test | this model (effort low) | Flash-Next NVFP4, 1 Spark (thinking off) | glm53-flash-nvfp4, 2 Sparks (effort low) |
|---|---|---|---|
| work | 393/438 | 393/438 | 415/438 |
| reasoning | 285/302 | 213/302 | 279/302 |
| tok/s at 1/2/4/8/16 | 31.1 / 45.5 / 63.2 / 62.2 / 62.4 | 20 / 33 / 42 / 70 / 116 | 14 / 26 / 44 / 70 / 98 |
| agent tools | 12/12 | 10/12 | not run |

## Retrieval

| target | prompt tokens | found | exact format | seconds |
|---|---|---|---|---|
| 32000 | 31931 | True | False | 23.7 |
| 100000 | 99722 | True | False | 74.3 |
| 200000 | 199363 | True | True | 150.4 |
| 500000 | 498365 | True | True | 397.3 |
| 700000 | 697696 | True | True | 582.1 |

Failed stages: {}
Tasks with request errors: {}
