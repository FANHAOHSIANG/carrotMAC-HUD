# M4 YOLOX single-image benchmark — 2026-12-02

User-supplied real-device benchmark-result.txt, reported local time 03:40 UTC+8. This is evidence of isolated inference, not a dual-camera or driving test.

- Hardware: Apple M4, arm64; macOS 27.0.1; ONNX Runtime 1.19.2.
- Available EPs: CoreMLExecutionProvider, AzureExecutionProvider, CPUExecutionProvider.
- Procedure from the supplied benchmark instructions: static dog.jpg, YOLOX release 0.1.1rc0 ONNX Nano/S, BGR letterbox with 114 padding, float32 NCHW input, 10 warmups, 60 timed session.run calls, profiling enabled. Core ML requested MLProgram and ALL compute units with CPU fallback. Model/image hashes and raw profiling files were not supplied; exact artifact identity and effective Core ML options are not independently verified.

| Model | Input | EP | Mean ms | P95 ms | FPS | Output shape | Finite |
|---|---|---|---:|---:|---:|---|---|
| Nano | 416x416 | CPU | 15.08 | 17.79 | 66.32 | 1,3549,85 | true |
| Nano | 416x416 | Core ML | 4.83 | 4.98 | 207.25 | 1,3549,85 | true |
| S | 640x640 | CPU | 135.42 | 135.72 | 7.38 | 1,8400,85 | true |
| S | 640x640 | Core ML | 15.56 | 16.20 | 64.27 | 1,8400,85 | true |

Reported profiling provider event counts:
- Nano CPU: CPU 17990. Core ML: Core ML 140, CPU 70; supported 366/367 graph nodes, 2 partitions.
- S CPU: CPU 13790. Core ML: Core ML 140, CPU 70; supported 276/277 graph nodes, 2 partitions.
- BENCHMARK FINISHED.

These event counts are not device utilization or percentages of work. ANE/GPU assignment, CPU/Core ML numerical agreement, detection accuracy, NMS, real dual-camera synchronization, calibrated fusion/depth, end-to-end latency and thermal stability under Jetlink load remain unverified.
Candidate: ROAD S + WIDE Nano, sequential isolated inference estimate 20.39 ms per pair, 49.04 pairs/s, excluding all other work. Not a measured dual-camera throughput.
No control changes. No vehicle connection or deployment authorization implied. Next step: reproducible offline dual-image inference, postprocessing parity, paired frame evidence, measured full pipeline and sustained load; real data and stationary display-only test gates remain.
