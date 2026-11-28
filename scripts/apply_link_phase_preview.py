"""Optional display-only Link phase annotation, after standard Mac HUD overlays.

No canonical lamp/vehicle control changes. Stop Jetlink before applying.
"""
from pathlib import Path
import argparse
import subprocess
import sys

from apply_lane_candidate import PIN

ROOT = "openpilot/selfdrive/carrot/cluster/"
CLOCK = '''        phase = navi.trafficSignal
        if phase.experimentalPhaseRaw in (2, 4):
          deadline = int(phase.experimentalPhaseDeadlineMonoTimeNanos) + offset_ns - 250000000
          if 0 < deadline <= (1 << 64) - 1:
            phase.experimentalPhaseDeadlineMonoTimeNanos = deadline
          else:
            phase.experimentalPhaseRaw = -1
            phase.experimentalPhaseDeadlineMonoTimeNanos = 0
'''
DRAW = '''            traffic = navi.traffic_light
            if (traffic is not None and traffic.source == "amap_link"
                    and traffic.experimental_phase_raw in (2, 4)
                    and 0 < traffic.experimental_phase_deadline_s - time.monotonic() <= 1.0):
                label = "MAP? G" if traffic.experimental_phase_raw == 2 else "MAP? R"
                self._draw_text(label, signal_x + 90.0, signal_y + 64.0, 15.0,
                                WHITE, anchor="center")
'''
EDITS = {
    "openpilot/cereal/custom.capnp": [
        ("uiCounterRemainSec @20 :Int16;", "uiCounterRemainSec @20 :Int16;\n\t\texperimentalPhaseRaw @21 :Int16 = -1;\n\t\texperimentalPhaseDeadlineMonoTimeNanos @22 :UInt64;"),
    ],
    ROOT + "cluster_models.py": [
        ('    counter_s: int | None = None\n    source: str = ""',
         '    counter_s: int | None = None\n    source: str = ""\n    experimental_phase_raw: int = -1\n    experimental_phase_deadline_s: float = 0.0'),
    ],
    ROOT + "cluster_navi.py": [
        ('                source=_text(traffic_item, "source"),',
         '                source=_text(traffic_item, "source"),\n                experimental_phase_raw=_int(traffic_item, "experimentalPhaseRaw", -1),\n                experimental_phase_deadline_s=_int(traffic_item, "experimentalPhaseDeadlineMonoTimeNanos") / 1e9,'),
    ],
    ROOT + "cluster_renderer.py": [
        ('                                color, anchor="center")\n        if camera is not None:',
         '                                color, anchor="center")\n' + DRAW + '        if camera is not None:'),
    ],
    "tools/jetlink/hud.py": [
        ('      self.generations[name] = mono\n      self.updated[name] = True',
         '      if name == "carrotNavi":\n        navi = self.data[name].carrotNavi\n        offset_ns = round(shift * 1e9)\n' + CLOCK + '      self.generations[name] = mono\n      self.updated[name] = True'),
    ],
}

def transform(text, edits, rollback=False):
    for old, new in reversed(edits) if rollback else edits:
        src, dest = (new, old) if rollback else (old, new)
        if rollback and text.count(src) == 1:
            text = text.replace(src, dest, 1)
            continue
        if text.count(dest) == 1:
            continue
        if text.count(src) != 1:
            raise ValueError("Unexpected helper anchor: " + src[:100])
        text = text.replace(src, dest, 1)
    return text

def apply(root, rollback=False):
    if subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip() != PIN:
        raise ValueError("Unexpected Mac helper revision")
    pending = {}
    for rel, edits in EDITS.items():
        p = root / rel
        old = p.read_text()
        new = transform(old, edits, rollback)
        if rel.endswith(".py"):
            compile(new, rel, "exec")
        if old != new:
            pending[p] = (old, new)
    written = []
    try:
        for p, (old, new) in pending.items():
            tmp = p.with_suffix(p.suffix + ".link-phase-tmp")
            tmp.write_text(new)
            tmp.chmod(p.stat().st_mode & 0o777)
            tmp.replace(p)
            written.append(p)
    except OSError:
        for p in written:
            p.write_text(pending[p][0])
        raise
    return len(written)

if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("root", type=Path)
    a.add_argument("--rollback", action="store_true")
    args = a.parse_args()
    if sys.platform == "darwin" and subprocess.run(["pgrep","-x","Jetlink"],stdout=subprocess.DEVNULL).returncode == 0:
        raise SystemExit("Exit Jetlink before changing HUD helper")
    print("Link phase display files changed:", apply(args.root,args.rollback))
