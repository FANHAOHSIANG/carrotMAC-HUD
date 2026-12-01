"""Two-machine, read-only evidence exchange for offline Lat2V research.

No inference, model training, live vehicle connection, or driving model export.
Only explicit JSON reports are copied to an existing shared directory.
"""
import argparse
import hashlib
import json
import os
import platform
import re
import uuid
from pathlib import Path

PIN = "34c8c070b1557c8df79ebf3688ed0ff840f339a0"
MAX = 16 * 1024 * 1024
ROLES = ("mac", "windows")
PROJECT = "lat2v-offline-evidence-v1"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def atomic(path, data):
    temp = path.parent / ("." + path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with temp.open("xb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def read_limited(path):
    with path.open("rb") as f:
        data = f.read(MAX + 1)
    if len(data) > MAX:
        raise ValueError("Report too large: " + str(path))
    return data


def validate(role, obj):
    if role == "mac":
        if (obj.get("scope") != "read_only_local_weight_inventory"
            or obj.get("requested_snapshot_revision") != PIN
            or obj.get("index_checked") is not True
            or obj.get("snapshot_directory_name_matches_pin") is not True
            or obj.get("total_tensor_elements") != 2651163378
            or obj.get("total_tensor_bytes") != 5302326756
            or obj.get("student_trained") is not False):
            raise ValueError("Unexpected Mac inventory report")
    else:
        if (obj.get("scope") != "generic_image_classification_and_synthetic_dense_training_only"
            or obj.get("status") != "completed_with_capacity_results"
            or obj.get("driving_model_trained") is not False
            or "RTX 4060" not in str(obj.get("gpu", ""))):
            raise ValueError("Unexpected Windows vision-capacity report")
        rows = obj.get("capacity", [])
        if not any(x.get("target_millions") == 250 and x.get("status") == "completed" for x in rows):
            raise ValueError("Expected completed generic 250M capacity result")


def workspace(root):
    if not root.is_dir():
        raise ValueError("Choose an existing mounted NAS/shared folder; not a new local path.")
    w = root / PROJECT
    w.mkdir(exist_ok=True)
    for role in ROLES:
        (w / role).mkdir(exist_ok=True)
    return w


def publish(w, role, report):
    data = read_limited(report)
    validate(role, json.loads(data))
    h = digest(data)
    folder = w / role
    dest = folder / (h + ".json")
    if dest.exists():
        if read_limited(dest) != data:
            raise ValueError("Existing content-addressed file differs; refusing overwrite.")
    else:
        atomic(dest, data)
    if digest(read_limited(dest)) != h:
        raise ValueError("Copy verification failed")
    manifest = dict(schema=1, role=role, sha256=h, bytes=len(data),
                    report_type="weight_inventory" if role=="mac" else "generic_capacity",
                    source="user_selected_local_report", model_training_started=False)
    atomic(folder / "latest.json", json.dumps(manifest, indent=2).encode())
    print(role + ": published and verified " + h, flush=True)


def status(w):
    result = {"scope":"offline_evidence_exchange_only","roles":{},
              "lat2v_student_trained":False,"vehicle_integration":False,
              "remaining_blockers":["Representative licensed dataset",
                 "Qualified independent evaluation plan",
                 "No compact Lat2V checkpoint",
                 "No verified live driving capability"]}
    for role in ROLES:
        folder = w / role
        try:
            m = json.loads(read_limited(folder / "latest.json"))
            h = m["sha256"]
            if m.get("schema") != 1 or m.get("role") != role or not re.fullmatch(r"[0-9a-f]{64}",h):
                raise ValueError("Invalid manifest")
            data = read_limited(folder / (h + ".json"))
            if len(data) != m["bytes"] or digest(data) != h:
                raise ValueError("Report integrity check failed")
            obj = json.loads(data)
            validate(role,obj)
            result["roles"][role] = dict(status="verified",sha256=h,bytes=len(data))
        except FileNotFoundError:
            result["roles"][role] = dict(status="not_published")
        except (ValueError,KeyError,TypeError,OSError) as exc:
            result["roles"][role] = dict(status="invalid",error=str(exc))
    result["both_reports_verified"] = all(r["status"]=="verified" for r in result["roles"].values())
    print(json.dumps(result,indent=2),flush=True)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--share",type=Path,help="Existing mounted NAS directory")
    p.add_argument("--role",choices=ROLES)
    p.add_argument("--report",type=Path)
    p.add_argument("--status-only",action="store_true")
    a = p.parse_args()
    if not a.share:
        raw = input("Existing NAS folder path: ").strip().strip('"').strip("'")
        if not raw: p.error("A NAS folder is required")
        a.share = Path(raw)
    w = workspace(a.share.expanduser())
    if not a.status_only:
        role = a.role or {"Darwin":"mac","Windows":"windows"}.get(platform.system())
        if role not in ROLES: p.error("Specify --role")
        default = (Path.home()/"Desktop"/"lat2v-inventory.json" if role=="mac"
                   else Path(__file__).resolve().parent.parent/"windows-kd-lab"/"vision-results"/"vision-capacity-summary.json")
        report = a.report or default
        if not report.is_file():
            raw=input("Existing JSON report path: ").strip().strip('"').strip("'")
            if not raw: p.error("A report file is required")
            report=Path(raw).expanduser()
        publish(w,role,report)
    result=status(w)
    # Each machine writes its own snapshot; no shared report-write race.
    role=a.role or {"Darwin":"mac","Windows":"windows"}.get(platform.system())
    if role in ROLES:
        atomic(w/role/"observed-status.json",json.dumps(result,indent=2).encode())
    if any(x["status"]=="invalid" for x in result["roles"].values()):
        raise SystemExit(2)

if __name__=="__main__":
    main()
