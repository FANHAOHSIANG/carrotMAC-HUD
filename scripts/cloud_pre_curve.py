"""Offline checks with synthetic inputs. No device or native messaging."""
from pathlib import Path
from types import SimpleNamespace as Obj
import runpy
import sys

branch = Path.cwd().name
sys.path.insert(0, str(Path.cwd()))


def pre():
  import pytest
  from openpilot.selfdrive.carrot.tests.test_carrot_pre_adjust import snapshot, select_with_production_code
  from openpilot.selfdrive.carrot.tests.test_carrot_shared_pre_adjust import parse
  from openpilot.selfdrive.carrot.pre_advisory_guard import PreAdvisoryGuard
  from openpilot.selfdrive.carrot.carrot_pre_adjust import pre_adjust_candidate
  from openpilot.selfdrive.carrot.exit_pre import ExitPre
  # Use the identical HUD fixture for both versions, even where the service
  # does not subscribe to the next-exit feature.
  fixture = runpy.run_path('../hud/openpilot/selfdrive/carrot/tests/test_exit_pre.py')
  sample, push = fixture['sample'], fixture['push']
  for distance in (801, 800, 790):
    tracker = ExitPre()
    trace = []
    for i in range(3):
      sm = sample(i)
      sm['carrotNavi'].guidanceNext.distanceM = distance + (2-i)*30
      trace.append(push(tracker, sm))
    print('EXIT helper', branch, distance, trace)
    assert trace == [250,250,90 if distance <= 800 else 250]
  guard = PreAdvisoryGuard()
  trace = [guard.admit(*args) for args in [('a',110,90),('a',100,80),('a',100,70),('a',90,80),('b',90,80)]]
  print('PRE gap/latch', branch, trace)
  assert trace == [90,80,250,250,80]
  for name,ego,target,limit,expected in [
      ('right_turn_1200m',100,90,110,(90,'pre')), ('disabled_guidance',100,90,110,(110,'road')),
      ('invalid_36',45,36,110,(110,'road')), ('road_36',45,36,36,(36,'road')),
      ('gap18pct',110,90,110,(90,'pre')), ('gap20pct',100,80,110,(80,'pre')),
      ('gap30pct',100,70,110,(110,'road')), ('camera',100,90,110,(60,'cam'))]:
    s = snapshot(target=target)
    if name == 'right_turn_1200m':
      s['items']['guidance_current']['value'].update(turn_type=13, distance_m=1200)
    if name == 'disabled_guidance':
      s['items']['navigation_status']['value']['guidance_active'] = False
    navi = parse(s)
    result = select_with_production_code(navi, v_ego_kph=ego, limit_speed=limit, sdi_speed=60 if name=='camera' else 250)
    print('PRE arbitration', branch, name, 'candidate', pre_adjust_candidate(navi,True,10100000000), 'winner', result)
    assert result == expected

  # Load each branch's portable harness with its own schemas and service.
  # Substitute our cross-version scenario for the pytest entry point here.
  def scenario(_):
    from openpilot.selfdrive.carrot import carrot_serv
    class Params:
      def __init__(self,*args): pass
      def get(self,key): return str({'AutoNaviSpeedCtrlMode':1,'AutoNaviSpeedSafetyFactor':100}.get(key,0))
      def get_int(self,key): return int(self.get(key))
      def get_float(self,key): return float(self.get(key))
      def get_bool(self,key): return bool(self.get_int(key))
    with pytest.MonkeyPatch.context() as mp:
      mp.setattr(carrot_serv,'Params',Params)
      clock = [10_000_000_000]
      mp.setattr(carrot_serv.time,'monotonic_ns',lambda: clock[0])
      for mode in ['next_exit','right_turn_1200m','no_navigation','target36','no_advice']:
        serv = carrot_serv.CarrotServ()
        serv._update_gps = lambda *_: 0.
        serv.update_nav_instruction = lambda _: None
        serv.update_auto_turn = lambda *a,**kw: (250.,'none',250.,0.)
        serv._vehicle_navigation_display = lambda _: (False,0,False)
        sent = {}
        pm = Obj(send=lambda name,msg: sent.update({name:msg}))
        results = []
        for i in range(4):
          sm = sample(i,36 if mode=='target36' else 90)
          nav = sm['carrotNavi']
          if mode == 'right_turn_1200m':
            nav.guidanceCurrent,nav.guidanceNext = nav.guidanceNext, nav.guidanceCurrent
            step = nav.guidanceCurrent
            step.turnType,step.distanceM = 13,1200-i*30
            step.mainText,step.roadName,step.nearDirection = '右轉','中山路','中山路'
          if mode == 'no_navigation': nav.navigationStatus.guidanceActive = False
          if mode == 'no_advice' or i == 3: nav.speed.preAdjustValid = False
          clock[0] = sm.logMonoTime['carrotNavi']
          cs = sm['carState']
          cs.schoolZoneActive = cs.gasPressed = cs.brakePressed = False
          cs.vCruise = 115.
          sm.alive.update(selfdriveState=True,navInstruction=False)
          sm.updated = {'carrotNavi':True}
          sm.update(selfdriveState=Obj(distanceTraveled=30.*i),modelV2=Obj(meta=Obj(modelTurnSpeed=16.)))
          serv.update_navi('',sm,pm,250.,[],[],250.,'gpsLocationExternal')
          car = sent['carrotMan'].carrotMan
          results.append((car.desiredSource, car.desiredSpeed))
        print('PRE published',branch,mode,results)
        road = ('road',110)
        if mode == 'next_exit':
          assert results == [road,road,('pre',90) if branch=='hud' else road,road]
        elif mode == 'right_turn_1200m':
          assert results == [('pre',90)]*3 + [road]
        else:
          assert results == [road]*4
    return 0
  harness = runpy.run_path('tools/check_pre_adjust_portable.py')
  with pytest.MonkeyPatch.context() as mp:
    mp.setattr(pytest,'main',scenario)
    assert harness['main']() == 0


def curve():
  from openpilot.tools.curve_centering_v15_control_regression import responses, synthetic
  from openpilot.selfdrive.controls.lib.curve_centering import CurveCentering
  for radius,k,v in [(1667,.0006,30.),(300,1/300,20.),(120,1/120,12.)]:
    for side in (-1,1):
      model = synthetic(side,raw=k,lane=k)
      old = responses(model,v,False)
      new = responses(model,v,True)
      first = next((i for i,x in enumerate(new,1) if x),None)
      print('CURVE',branch,radius,'m',v*3.6,'kph side',side,'first',first,'V1/V1.5 delta a_y',round(old[-1]*v*v,6),round(new[-1]*v*v,6))
      assert first == 4 and new[-1]*side < 0 and abs(new[-1]*v*v) <= .1500001
      assert (old == new) == (radius != 1667)
      for bias,prob in [(0.,.95),(-.3,.95),(.30,.5)]:
        helper = CurveCentering()
        for _ in range(40): helper.update(model,v,gentle_bend_test=True)
        assert helper.update(synthetic(side,raw=k,lane=k,bias=bias,prob=prob),v,gentle_bend_test=True) == 0
  print('CURVE',branch,'18 withdrawal checks passed')


if __name__ == '__main__':
  {'pre':pre, 'curve':curve}[sys.argv[1]]()
