# Lat2V compact-model research: evidence baseline and release gates
2026-12-02. User goal: compact model with credible vehicle-environment performance. Scope of this branch remains offline research; no driving model release, control integration or road authorization.

## Stop repeating completed tests
Local user inventory lat2v-inventory.json confirms directory pin 34c8c070b1557c8df79ebf3688ed0ff840f339a0, both shard headers and matching index, 2,651,163,378 stored BF16 elements / 5,302,326,756 bytes. Payload hashes were not verified.
| Literal group | Stored elements |
| --- | ---: |
| Language model | 1,686,226,944 |
| LM head | 276,824,064 |
| Visual | 412,649,712 |
| Projector | 76,692,992 |
| Expert (all prefixes) | 198,769,666 |

Language + LM head: about 74.04% of stored elements; visual + projector: about 18.46%. These are storage counts, not a detachable-module or exact trainable-parameter proof.
RTX4060 CUDA and generic KD tests passed. Do not repeat MNIST, CIFAR, generic capacity tests or checkpoint header inventory. Original M4 model synthetic warm ~4.4s; precomputed-feature results and fully cached results in ../alpamayo-mlx/RESEARCH-CLOSEOUT-20261202.md are not integrated live measurements. Global Q4 did not significantly speed full synthetic inference. No compact Lat2V checkpoint exists.

## Decision
Maintain original checkpoint and all active C4/JetLink branches untouched. A smaller model must not be represented as equivalent to the original without independent validation. Prioritize read-only research on representation efficiency and end-to-end offline benchmark evidence; do not use parameter count or isolated kernel speed as release criteria. Prefer supported original model and appropriate hardware over unqualified compressed driving model for any eventual deployment decision. No driver control or vehicle interface changes.

## Evidence gates (not a safety certification)
1. Baseline: fixed model/software provenance, actual complete synchronized local recordings with permission, representative conditions and documented evaluation protocol. Existing offline runner accepts a segment containing rlog.zst, fcamera.hevc, ecamera.hevc. This research branch recursive tree was inspected at 7e7c6ef4; no such files, NPZ, or final-audit JSON were found. This does not establish absence on user's NAS, other branches or Mac.
2. Offline candidate: independently documented model and licensed dataset, no train/evaluation leakage, measured memory and speed on intended M4; held-out validation must be designed before accepting results. No candidate or training implementation exists.
3. Offline comparative evaluation: independent qualified evaluation of accuracy and failure modes, latency distribution including input/output overhead, memory, sustained load, stale data, missed deadlines and fault conditions. No numerical acceptance limits established: they require system requirements and safety expertise, not arbitrary values from this lab.
4. Vehicle environment: any eventual non-actuating observation must be independently isolated from actuation; no control commands, no automatic fallback to candidate, no substitution into active model selection. No live observer built here.
5. Driving deployment: separate professional safety case, controlled closed-course verification, appropriate regulatory/insurance review and manufacturer/system safeguards. Passing offline or observer benchmarks alone does not establish driving safety.

## Next decision
If lawful complete dual-camera recorded data is available, reuse existing offline replay tool for baseline rather than adding a new synthetic benchmark. Otherwise record the data blocker and defer rather than manufacturing evidence. This commit is evidence preservation and scope definition, not training or vehicle readiness.
