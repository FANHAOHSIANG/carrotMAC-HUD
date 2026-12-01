# Lat2V-specific distillation feasibility — 2026-12-02

Status: source and hardware review, no Lat2V student training or release. The previous MNIST/CIFAR labs are generic CUDA proof-of-environment only. Do not rerun them as a substitute for this project. Prior M4 research is preserved separately at test/tony-lat2v-mlx-offline-20261201 commit 805fbb3b45b4d9f7996aee233512f62ec24c0856.

## Teacher and evidence
- Teacher ID: karelnagel/alpamayo2-edge-lat2v; existing locally validated inference pin 34c8c070b1557c8df79ebf3688ed0ff840f339a0. Public main model card/config/index were inspected on 2026-12-02; pinned checkpoint bytes were not re-inspected in this session. Do not conflate the public main metadata with a newly verified immutable revision.
- Public checkpoint index metadata total_size: 5302326756 bytes; roughly 2.65B BF16 elements if all were BF16. This is a storage-based approximation, not an exact trainable-parameter count.
- Public config: VLM text 28 layers, hidden 2048, FFN 9216; vision 27 layers, hidden 1152; expert 28 layers, hidden 512. The three components are not interchangeable, and reducing language depth does not establish compatibility with the expert.
- Model card describes merged LoRA adaptation of Alpamayo2 Edge, not student architecture distillation, and reports training on two RX 7900 XTX cards. Limited validation; no safety-rated driving claim.
- OpenMDW-1.1 permits modification subject to its terms; retain applicable license/origin notices when redistributing covered materials, clear third-party rights separately. Dataset access/terms are independent.
- Official Edge BF16 inference examples recommend >=16 GB GPU memory. Edge SFT recipe uses Linux, Python 3.12, CUDA 12.8 toolkit and an eight-GPU allocation for joint training. Official distillation recipe is for Alpamayo 1/1.5, not a verified Lat2V-to-500M student recipe.

## Hardware evidence and decision
- Existing RTX 4060: 8585216000 bytes VRAM; Windows RAM 16GB (user-provided configuration); torch 2.7.1+cu126 successfully tested in separate generic labs.
- Generic FP32 AdamW synthetic dense 250M model: 4079165952 peak allocated bytes for three steps, not VLA capacity. 500M was skipped by memory budget, not an OOM result.
- Rough FP32 parameter + gradient + two Adam moments: 16 bytes per parameter before activations, temporary buffers, teacher and framework overhead. 500M: ~8GB alone; 2.65B: ~42.4GB alone. BF16 autocast does not automatically eliminate FP32 optimizer states.
- Existing M4 teacher loading and synthetic offline inference succeeded; complete real-road validation absent.
- No ready-made compatible small student or reproducible Lat2V student training recipe verified. LoRA alone changes training cost, not parameter count of the merged architecture.
- Do not launch full VLA training on the existing hardware based on generic lab results. Separate offline research could evaluate non-driving representation learning without action outputs. A complete driving model requires a properly licensed and representative dataset, independent qualified evaluation, suitable compute, and closed-loop safety validation; no vehicle integration in this project.

## Current gates
Teacher provenance: reviewed (main metadata, previously pinned local inference).
License: weights reviewed; dataset rights/access not established.
Hardware: generic CUDA verified; Lat2V student fit not demonstrated.
Dataset: no representative licensed teacher/student dataset prepared.
Student architecture: not implemented or selected.
Training: not started. No student checkpoint or vehicle interface.
No further generic benchmark runs are necessary for this decision.

## Sources
https://huggingface.co/karelnagel/alpamayo2-edge-lat2v
https://huggingface.co/karelnagel/alpamayo2-edge-lat2v/blob/main/config.json
https://huggingface.co/karelnagel/alpamayo2-edge-lat2v/blob/main/model.safetensors.index.json
https://huggingface.co/karelnagel/alpamayo2-edge-lat2v/blob/main/LICENSE
https://github.com/NVlabs/alpamayo2-edge
https://github.com/NVlabs/alpamayo-recipes/blob/main/README.md
https://github.com/NVlabs/alpamayo-recipes/blob/main/recipes/alpamayo2edge_sft/README.md
