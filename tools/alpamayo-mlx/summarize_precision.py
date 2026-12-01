"""Summarize disconnected synthetic precision benchmarks without trajectory data."""
import json
import sys
from pathlib import Path

def summarize(run):
    rows = {}
    for name in ("bf16","q8","q4"):
        path = run/name/"summary.json"
        if (run/(name+".failed")).exists() or not path.is_file():
            rows[name] = {"status":"failed_or_missing"}
            continue
        row = json.loads(path.read_text())
        if (row.get("status") != "synthetic_smoke_passed"
            or row.get("precision") != name
            or not row.get("synthetic_nonroad_input")
            or not row.get("offline_only")
            or row.get("control_validated") is not False
            or row.get("real_driving_samples") != 0):
            raise ValueError("Unexpected benchmark metadata")
        rows[name] = row
    baseline = rows["bf16"].get("warm_p50_ms")
    if baseline and baseline > 0:
        for row in rows.values():
            latency = row.get("warm_p50_ms")
            if latency and latency > 0:
                row["warm_speedup_vs_bf16"] = round(baseline/latency,3)
    return {"offline_only":True,"synthetic_nonroad_input":True,
            "driving_accuracy_tested":False,"control_validated":False,"variants":rows}

if __name__ == "__main__":
    run = Path(sys.argv[1])
    report = summarize(run)
    output = json.dumps(report,indent=2,allow_nan=False)+"\n"
    (run/"precision-summary.json").write_text(output)
    print(output)
    if any(v["status"] != "synthetic_smoke_passed" for v in report["variants"].values()):
        sys.exit(1)
