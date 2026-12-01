# Lat2V Apple Silicon offline research closeout — 2026-12-02

Preservation snapshot: 5152aac32213b4e308bdc82a71f652979b22ed02. Research branch only. No live vehicle integration or driving qualification. Original merged checkpoint karelnagel/alpamayo2-edge-lat2v@34c8c070b1557c8df79ebf3688ed0ff840f339a0; MLX implementation SMJD11/mlx-vla@43893667449fd5cdc621a8c8da3624ce014f202f. User-provided local M4 synthetic benchmark summaries were reviewed; this is a curated summary, not the original JSON logs.

| Experiment | Observed result |
|---|---|
| Strict BF16 loading | successful, no fallback |
| Initial full synthetic inference | warm ~4.4 s |
| Core ML single-frame vision | 228.81 ms MLX vs 121.51 ms Core ML; ANE actual execution not verified |
| Artificial rolling vision feature cache | median 251.49 ms vs 1212.70 ms uncached, 8/10 hits in synthetic test |
| Full synthetic model, features prepared separately | BF16 2090.96 ms; Core ML BF16 2087.79 ms; Core ML INT8 shadow 2008.57 ms; Core ML INT4 shadow 1926.31 ms (average of two per-pattern warm medians) |
| Shadow decoder memory | BF16 6.15 GB; INT8 8.23 GB; INT4 7.25 GB Metal peak during inference |
| Isolated 28-layer ReLU2 fusion | 1024 tokens: 900.66 ms to 889.03 ms; zero observed hidden-state difference |
| Prefix identity audit | 2025 tokens total; 33 identical contiguous tokens after artificial eight-frame slot shift; no cross-call KV reuse implemented |
| Speculative CoT, identical non-road input | standard 2076.60 ms vs speculative 1874.495 ms warm P50; P95 2083.0795 vs 2037.3155 ms; output SHA256 differs; not numerically qualified |

The reported speculative result uses a fully hit vision cache, not a measured live camera-to-plan pipeline. The artificial rolling feature-cache measurement is separate. Do not combine these as a measured integrated latency. The 9.73% reduction is specific to the tested synthetic input. No real road samples were supplied, no real driving accuracy or safety was established, and no vehicle or JetLink driving integration was developed.

Decision: preserve this research branch and its offline scripts; pause repeated micro-optimization. Keep baseline driving software untouched. Future work may consider general-purpose small-model distillation as a separate offline research project, subject to license, suitable non-sensitive datasets, held-out evaluation and hardware availability. A distilled student is a different model; compatibility, speed, and safety cannot be inferred from the teacher. No student trained or exported in this closeout.
