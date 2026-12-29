"""20 Hz closed loop, analytic driver and single-track plant, no native interfaces.

Road-relative state is updated after every command. The path generator is an
assumed critically damped tracker, not recorded perception or a neural model.
Positive y is right. Integrate steering lag in five 10 ms substeps per frame.
"""
from collections import deque
from math import atan, tan, sin, cos, sqrt, exp, isfinite
from pathlib import Path
from statistics import fmean
from types import SimpleNamespace as Obj
import csv
import json
import sys
sys.path.insert(0, str(Path.cwd()))
from openpilot.selfdrive.controls.lib.curve_centering import CurveCentering

DT = .05
WB = 3.0  # assumed wheelbase in metres
MODES = ('off','V1','V1.5')
ROOT = Path(sys.argv[1])
ROOT.mkdir(exist_ok=True,parents=True)
xs = list(range(51))


def observation(k, e, yaw, v, bias, omega, confidence):
  # Project the actual lane circle into the current vehicle frame.
  # A path starts at the current pose and converges toward the biased aim.
  center, path = [], []
  de = v*sin(yaw)
  for x in xs:
    u = e + x*sin(yaw)
    a = cos(yaw)*(1-k*e)
    b = 2*u-k*(e*e+2*x*e*sin(yaw)+x*x)
    y = -b/(a+sqrt(a*a+k*b))
    t = x/v
    rel = bias+(e-bias+(de+omega*(e-bias))*t)*exp(-omega*t)
    center.append(y)
    path.append(y+rel)
  raw = k*cos(yaw)/(1-k*e)+((bias-e)*omega**2-2*omega*de)/(v*v)
  lines = [Obj(x=xs,y=[y+offset for y in center]) for offset in (-5.4,-1.8,1.8,5.4)]
  return Obj(action=Obj(desiredCurvature=raw),position=Obj(x=xs,y=path),
             laneLines=lines,laneLineProbs=[confidence]*4,laneLineStds=[.1]*4)


def run(radius,v,side,mode,profile,delay,lag,omega,writer):
  k = side/radius
  e = yaw = 0.
  wheel = atan(WB*k)
  fifo = deque([wheel]*delay)
  helper = CurveCentering()
  history, trims = [], []
  for i in range(300):
    t = i*DT
    bias = {'center':0.,'outward':-.30,'mild':.10}.get(profile,.30)*side if 1<=t<10 else 0.
    confidence = .5 if profile=='drop' and 6<=t<8 else .95
    model = observation(k,e,yaw,v,bias,omega,confidence)
    trim = helper.update(model,v,gentle_bend_test=mode=='V1.5') if mode!='off' else 0.
    assert abs(trim*v*v)<=.15000001
    if confidence<.8: assert trim==0.
    target = atan(WB*(model.action.desiredCurvature+trim))
    fifo.append(target)
    demand = fifo.popleft()
    for _ in range(5):
      wheel += (demand-wheel)*(1-exp(-DT/5/lag))
      de = v*sin(yaw)
      dyaw = v*tan(wheel)/WB - k*v*cos(yaw)/(1-k*e)
      e += DT/5*de
      yaw += DT/5*dyaw
    assert isfinite(e) and isfinite(yaw)
    history.append(e*side*100)
    trims.append(trim*v*v)
    if writer: writer.writerow([radius,v,side,mode,profile,delay,lag,omega,round(t+DT,2),round(history[-1],6),round(trims[-1],7)])
  if profile in ('center','outward','mild'): assert not any(trims)
  return dict(steady_cm=fmean(history[120:200]),peak_in_cm=max(history),
              opposite_after_cm=max(0.,-min(history[200:])),final_cm=history[-1],
              peak_abs_cm=max(map(abs,history)),active_frames=sum(x!=0. for x in trims),
              crossings=sum((x==0)!=(y==0) for x,y in zip(trims,trims[1:])))


def main():
  results = []
  with (ROOT/'trace.csv').open('w',newline='') as f:
    writer=csv.writer(f)
    writer.writerow('radius_m speed_mps side mode profile delay_frames lag_s omega t_s inward_cm trim_mps2'.split())
    for radius,v in [(1667,30.),(300,20.),(120,12.)]:
      for profile in ('inward','center','outward','mild','drop'):
        for delay,lag,omega in [(2,.15,1.25),(0,.08,1.),(4,.2,1.25),(2,.15,1.65)]:
          pair=[]
          for side in (-1,1):
            modes = {m:run(radius,v,side,m,profile,delay,lag,omega,writer if (delay,omega)==(2,1.25) else None) for m in MODES}
            results.append(dict(radius=radius,speed=v,side=side,profile=profile,delay=delay,lag=lag,omega=omega,modes=modes))
            pair.append(modes)
          for m in MODES:
            for key in pair[0][m]: assert abs(pair[0][m][key]-pair[1][m][key])<1e-7
          if profile=='inward':
            print('LOOP',radius,delay,lag,omega,'off / V1 / V1.5',[(round(r['steady_cm'],3),round(r['peak_in_cm'],3),round(r['opposite_after_cm'],3),r['active_frames'],r['crossings']) for r in modes.values()])
  (ROOT/'metrics.json').write_text(json.dumps(results,indent=2,allow_nan=False))
  print('LOOPS',len(results)*len(MODES),'max offset cm',max(r['peak_abs_cm'] for s in results for r in s['modes'].values()))
  if len(sys.argv)>2:
    assert json.loads(Path(sys.argv[2]).read_text())==results
    print('All branch metrics identical')


if __name__ == '__main__':
  main()
