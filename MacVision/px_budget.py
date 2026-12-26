"""Schedule display work only. Never hold up JetLink or reuse another capture's results."""
import json
import os
import time


class VisionBudget:
    # Minimum seconds between ROAD, second-camera and occupancy tasks.
    INTERVALS = ((0., 0., 0.), (.125, .25, .25), (.25, .5, .5), (.5, None, None))

    def __init__(self):
        self.level = self.good = 0
        self.session = self.frame = None
        self.fresh_until = 0.
        self.due = [0., 0., 0.]
        self.counts = dict(objects=0, dual=0, occupancy=0)
        self.publish_at = 0.

    def update(self, sample, now, requested):
        # C4 emits one aggregate per second. Repeated snapshots are one observation.
        if not requested and not sample:
            self.level = self.good = 0
            self.frame = self.session = None
            self.due = [0., 0., 0.]
            return
        try:
            session, frame, peak, samples = (sample[k] for k in ('session','frames','peak_us','samples'))
            if (not all(type(v) is int and v > 0 for v in (session, frame, peak, samples))
                    or samples > frame or (self.session == session and frame <= self.frame)):
                raise ValueError
        except (KeyError, TypeError, ValueError):
            if now >= self.fresh_until:
                self.level, self.good = max(2, self.level), 0
            return
        if self.session != session:
            self.level, self.good = 2, 0
        self.session, self.frame, self.fresh_until = session, frame, now + 2.5
        # Escalate on a single slow window. Recover one step at a time only
        # after three independent windows, with at least 10 samples each.
        target = 3 if peak >= 48000 else 2 if peak >= 44000 else 1 if peak >= 39000 else 0
        if target >= self.level or samples < 10:
            self.level, self.good = max(target, self.level), 0
        else:
            self.good += 1
            if self.good == 3:
                self.level -= 1
                self.good = 0

    def admit(self, now, dual, occupancy):
        road, wide, surface = self.INTERVALS[self.level]
        if now < self.due[0]:
            return None
        self.due[0] = now + road
        run_wide = dual and wide is not None and now >= self.due[1]
        run_surface = occupancy and surface is not None and now >= self.due[2]
        if self.level and run_wide and run_surface:
            # Avoid launching both secondary workloads on a single frame.
            run_wide = self.due[1] <= self.due[2]
            run_surface = not run_wide
        if run_wide:
            self.due[1] = now + wide
        if run_surface:
            self.due[2] = now + surface
        return run_wide, run_surface

    def record(self, cache, objects, dual, occupancy):
        for key, ran in zip(self.counts, (objects, dual, occupancy), strict=True):
            self.counts[key] += int(ran)
        now = time.monotonic()
        if now < self.publish_at:
            return
        self.publish_at = now + .5
        try:
            data = dict(self.counts, pid=os.getpid(), level=self.level, updated_epoch=time.time())
            tmp = cache / f"vision-work-{os.getpid()}.tmp"
            tmp.write_text(json.dumps(data))
            tmp.replace(cache / "vision-work.json")
        except OSError:
            pass  # Optional telemetry must not break rendering.
