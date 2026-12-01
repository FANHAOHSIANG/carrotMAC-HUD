"""Aggregate non-road prefill diagnostics; never emit model trajectory values."""
import json
import sys
from pathlib import Path
from statistics import median

def summarize(run):
    rows = {}
    for step in (512,256,1024,2048):
        key = str(step)
        path = run/f"prefill-{step}"/"summary.json"
        if (run/f"prefill-{step}.failed").exists() or not path.is_file():
            rows[key] = {"status":"failed_or_missing"}
            continue
        row = json.loads(path.read_text())
        if (row.get("status") != "synthetic_smoke_passed"
            or row.get("precision") != "bf16"
            or row.get("prefill_step_size") != step
            or not row.get("offline_only")
            or not row.get("synthetic_nonroad_input")
            or row.get("real_driving_samples") != 0
            or row.get("control_validated") is not False):
            raise ValueError("Invalid benchmark metadata")
        stages = row["stage_ms"]
        if len(stages) != 3 or row["cache_miss_counts"] != [10,0,0]:
            raise ValueError("Expected cold and two full-cache synthetic runs")
        rows[key] = {
            "status":row["status"],"warm_p50_ms":row["warm_p50_ms"],
            "warm_prefill_ms":median(s["language_prefill"] for s in stages[1:]),
            "peak_metal_bytes":row["peak_metal_bytes"],
            "synthetic_output_sha256":row["synthetic_output_sha256"],
            "generated_token_counts":row["generated_token_counts"]}
    baseline = rows["512"]
    for row in rows.values():
        if "warm_p50_ms" in row and "warm_p50_ms" in baseline:
            row["speedup_vs_512"] = round(baseline["warm_p50_ms"]/row["warm_p50_ms"],3)
            row["exact_synthetic_hash_match_vs_512"] = row["synthetic_output_sha256"] == baseline["synthetic_output_sha256"]
    return {"offline_only":True,"synthetic_nonroad_input":True,
            "cache_probe":"identical_frames_upper_bound_only","driving_accuracy_tested":False,
            "control_validated":False,"variants":rows}

if __name__ == "__main__":
    run = Path(sys.argv[1])
    report = summarize(run)
    output = json.dumps(report,indent=2,allow_nan=False)+"\n"
    (run/"prefill-summary.json").write_text(output)
    print(output)
    if any(row["status"] != "synthetic_smoke_passed" for row in report["variants"].values()):
        sys.exit(1)
