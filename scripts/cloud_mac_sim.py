"""Exercise the pinned upstream simulator on loopback, with no external controller."""
import json
import math
import os
from pathlib import Path
import sys

import cv2
import numpy as np
from opgta6.sim.config import SimConfig
from opgta6.sim.course import Course
from opgta6.sim.runner import RealtimeSim


def run_case(name, start, seconds, output):
    cfg = SimConfig(seed=42, npc=6, start_speed=10.0, duration=seconds, start_s=start,
                    host='127.0.0.1', gt_host='127.0.0.1', show=False)
    sim = RealtimeSim(cfg)
    before = sim.renderer.render(sim.world.render_view()).copy()
    result = sim.run()
    after = sim.renderer.render(sim.world.render_view())
    for label, frame in [('start', before), ('end', after)]:
        if frame.shape != (720, 1280, 3) or frame.std() < 1.0:
            raise RuntimeError(f'{name} invalid {label} image')
        if not cv2.imwrite(str(output / f'{name}-{label}.png'), frame):
            raise OSError('Cannot save preview')
    print(name, json.dumps(result, allow_nan=False), flush=True)
    (output / f'{name}.json').write_text(json.dumps(result, indent=2, allow_nan=False))
    if (np.array_equal(before, after) or abs(result['duration_s'] - seconds) > .05
            or result['distance_m'] <= 1 or result['frames_rendered'] < 2
            or result['frames_published'] < 2 or result['gt_messages'] < 2
            or result['commands'] != 0 or not math.isfinite(result['max_abs_lat_m'])):
        raise RuntimeError(f'{name} simulation integrity check failed')
    return result


if __name__ == '__main__':
    out = Path(sys.argv[1])
    out.mkdir(exist_ok=True, parents=True)
    course = Course.default()
    line = next(s for s in course.segments if s.curvature == 0 and s.length > 120)
    bend = next(s for s in course.segments if math.isclose(s.curvature, 1/300))
    with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as report:
        print('### Synthetic simulator • no controller / no Carrot or openpilot model', file=report)
        print('Coasting at initial 10 m/s, 6 traffic vehicles, 1280×720. Lane drift is expected.', file=report)
        print('\n|Case|Seconds|Distance m|Rendered|Published|Dropped|Render p95 ms|Max offset m|', file=report)
        print('|---|---:|---:|---:|---:|---:|---:|---:|', file=report)
        for name, start, duration in [('straight', line.s0+10, 6), ('left-R300', bend.s0+5, 3)]:
            res = run_case(name, start, duration, out)
            keys = ['duration_s','distance_m','frames_rendered','frames_published',
                    'frames_dropped','render_ms_p95','max_abs_lat_m']
            print('|' + name + '|' + '|'.join(str(res[k]) for k in keys) + '|', file=report)
