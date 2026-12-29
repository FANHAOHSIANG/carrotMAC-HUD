"""Exercise the patched CarrotServ through its existing portable test harness."""
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace as Obj

import pytest

sys.path.insert(0, str(Path.cwd()))
sample = runpy.run_path('../hud/openpilot/selfdrive/carrot/tests/test_exit_pre.py')['sample']


class Params:
  def __init__(self, *args): pass
  def get(self, key):
    return str({'AutoNaviSpeedCtrlMode': 1, 'AutoNaviSpeedSafetyFactor': 100, 'TurnSpeedControlMode': 2, 'AutoCurveSpeedLowerLimit': 30}.get(key, 0))
  def get_int(self, key): return int(self.get(key))
  def get_float(self, key): return float(self.get(key))
  def get_bool(self, key): return bool(self.get_int(key))


def scenarios(_):
  from openpilot.selfdrive.carrot import carrot_serv
  from openpilot.selfdrive.carrot.pre_advisory_guard import PreAdvisoryGuard
  guard = PreAdvisoryGuard()
  assert [guard.admit(*row) for row in [('a',100,83),('a',110,90),('a',108,90),('b',108,90)]] == [83,250,250,90]
  with pytest.MonkeyPatch.context() as mp:
    mp.setattr(carrot_serv, 'Params', Params)
    now = 10**10
    mp.setattr(carrot_serv.time, 'monotonic_ns', lambda: now)
    for mode in ['next','current','tracking','turn1200','turn300','no_nav','off_route','invalid36','withdraw','late',
                 'no_limit','no_name','gap18','expired','earlier_turn','lower_cap','missing_policy','new_exit','reset']:
      now = 10**10
      serv = carrot_serv.CarrotServ()
      serv._update_gps = lambda *args: 0.
      serv.update_nav_instruction = lambda _: None
      serv.update_auto_turn = lambda *args, **kwargs: (250.,'none',250.,0.)
      serv._vehicle_navigation_display = lambda _: (False,0,False)
      sent = {}
      pm = Obj(send=lambda name,msg: sent.update({name:msg}))
      result = []
      for i in range(10):
        sm = sample(i, 36 if mode=='invalid36' else 90)
        nav, cs = sm['carrotNavi'], sm['carState']
        step = nav.guidanceNext
        step.distanceM = (861 if mode=='late' else 860)-30*i
        if mode in ('current','turn1200','turn300'):
          nav.guidanceCurrent, nav.guidanceNext = step, nav.guidanceCurrent
        if mode in ('turn1200','turn300','earlier_turn'):
          if mode == 'earlier_turn':
            nav.guidanceCurrent = sample(i)['carrotNavi'].guidanceNext
          turn = nav.guidanceCurrent
          turn.turnType = 13
          turn.distanceM = (1200 if mode=='turn1200' else 300)-30*i
          turn.mainText,turn.roadName,turn.nearDirection = '右轉','中山路','中山路'
        if mode == 'tracking':
          # Synthetic speed follows the previous advisory toward the target.
          speed = [108,108,108,105,102,99,96,93,90,90]
          distance = round(sum((a+b)/7.2 for a,b in zip(speed[:i], speed[1:i+1])))
          cs.vEgo, nav.vehicle.speedKph = speed[i]/3.6, float(speed[i])
          step.distanceM = 860-distance
          nav.route.remainingDistanceM = 5000-distance
        if mode == 'gap18':
          cs.vEgo = 110/3.6 if i<3 else 30.
          nav.vehicle.speedKph = cs.vEgo*3.6
        if mode == 'no_nav' or (mode == 'withdraw' and i>=5): nav.navigationStatus.guidanceActive = False
        if mode == 'off_route': nav.navigationStatus.offRoute = True
        if mode == 'expired': nav.speed.preAdjustDeadlineMonoTimeNanos -= 10**9
        if mode == 'no_limit': nav.speed.roadLimitValid = False
        if mode == 'no_name': step.roadName = ''
        if mode == 'missing_policy' or (mode == 'reset' and i==5): nav.speed.preAdjustValid = False
        if mode == 'new_exit' and i>=5: step.roadName = step.mainText = step.nearDirection = '下一出口'
        now = sm.logMonoTime['carrotNavi']
        cs.schoolZoneActive = cs.gasPressed = cs.brakePressed = False
        cs.vCruise = 115.
        sm.alive.update(selfdriveState=True,navInstruction=False)
        sm.updated = {'carrotNavi':True}
        sm.update(selfdriveState=Obj(distanceTraveled=30.*i),modelV2=Obj(meta=Obj(modelTurnSpeed=16.)))
        serv.update_navi('',sm,pm,60. if mode=='lower_cap' and i==5 else 250.,[],[],250.,'gpsLocationExternal')
        car = sent['carrotMan'].carrotMan
        result.append((car.desiredSource, car.desiredSpeed))
      print('PUBLISHED',mode,' '.join(f'{src}/{v}' for src,v in result))
      road = ('road',110)
      ramp = [('pre',v) for v in (108,105,102,99,96,93,90,90)]
      if mode in ('next','current','tracking'): assert result == [road]*2+ramp
      elif mode == 'late': assert result == [road]*3+ramp[:-1]
      elif mode == 'withdraw': assert result == [road]*2+ramp[:3]+[road]*5
      elif mode == 'new_exit': assert result == [road]*2+ramp[:3]+[road]*2+ramp[:3]
      elif mode == 'reset': assert result == [road]*2+ramp[:3]+[road]+ramp[:4]
      elif mode == 'lower_cap': assert result[5][1] == 60 and result[5][0]!='pre'
      elif mode == 'no_limit': assert all(s!='pre' for s,v in result)
      else: assert result == [road]*10
  return 0


harness = runpy.run_path('tools/check_pre_adjust_portable.py')
with pytest.MonkeyPatch.context() as mp:
  mp.setattr(pytest,'main',scenarios)
  assert harness['main']() == 0
