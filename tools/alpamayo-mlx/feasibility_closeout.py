"""Collect final offline feasibility checks, not a driving qualification."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from replay import offline_guard, LAT2V_MODEL, LAT2V_REV, MLX_REV

ROOT=Path(__file__).resolve().parent

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    offline_guard()
    a.output.mkdir(parents=True,exist_ok=False)
    report=dict(status="running",model=LAT2V_MODEL,revision=LAT2V_REV,mlx_source=MLX_REV,
        offline_only=True,real_driving_samples=0,driving_accuracy_validated=False,
        control_validated=False,live_integration=False,checks={},
        limitations=["All inputs are fixed non-road synthetic patterns.",
          "Shifted frames are artificial slot shifts, not a physically timed camera sequence.",
          "No cross-call language KV cache reuse implemented or tested.",
          "Speculative test uses identical inputs, not a representative road workload.",
          "Prior chunk-size hashes are not remeasured or imported as new results.",
          "No complete dual-camera recorded segment supplied; road replay not run."])
    def save():
        (a.output/"feasibility-closeout.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    def run(name,script,opts,filename):
        offline_guard()
        print("==",name,"==",flush=True)
        folder=a.output/name
        with (a.output/(name+".log")).open("w") as log:
            p=subprocess.run([sys.executable,str(ROOT/script),*opts,"--output",str(folder)],stdout=log,stderr=subprocess.STDOUT)
        row={"exit_code":p.returncode,"status":"completed" if p.returncode==0 else "failed"}
        path=folder/filename
        if path.is_file():
            try: row["result"]=json.loads(path.read_text())
            except (ValueError,OSError): row["status"]="invalid_summary"
        elif p.returncode==0: row["status"]="missing_summary"
        report["checks"][name]=row
        save()
    save()
    run("prefix_scope","prefix_scope_audit.py",[],"prefix-scope-summary.json")
    opts=["--offline-bench","--synthetic-smoke","--lat2v","--repeat-cache-probe",
          "--prefill-step-size","1024","--smoke-runs","5"]
    run("standard","replay.py",opts,"summary.json")
    run("speculative","replay.py",opts+["--synthetic-speculative-probe"],"summary.json")
    if all(x["status"]=="completed" for x in report["checks"].values()):
        base=report["checks"]["standard"]["result"]
        spec=report["checks"]["speculative"]["result"]
        bh=base["synthetic_output_sha256"]
        sh=spec["synthetic_output_sha256"]
        bm=base["warm_p50_ms"]; sm=spec["warm_p50_ms"]
        report["comparison"]=dict(standard_warm_p50_ms=bm,speculative_warm_p50_ms=sm,
            speedup=bm/max(sm,1e-9),warm_outputs_all_exact_equal=len(set(bh[1:]+sh[1:]))==1,
            speculative_accepted_draft_tokens=[s.get("accepted_draft_tokens") for s in spec["speculative_stats"]],
            timing_scope="identical synthetic inputs, MLX vision feature cache, full sequential model call",
            not_a_road_latency_measurement=True)
        report["status"]="completed_offline_only"
    else: report["status"]="partial"
    save()
    print(json.dumps(report,indent=2,allow_nan=False),flush=True)
    if report["status"]=="partial": raise SystemExit(1)

if __name__=="__main__": main()
