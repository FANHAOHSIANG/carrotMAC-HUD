from types import SimpleNamespace as Obj
import ast,math
from pathlib import Path
from openpilot.selfdrive.controls.lib.curve_centering import CurveCentering, MIN_SPEED as CURVE_CENTERING_MIN_SPEED
from openpilot.tools.curve_centering_v15_experiment import synthetic
source=Path('openpilot/selfdrive/controls/controlsd.py')
body=ast.parse(source.read_text())
method=next(n for n in ast.walk(body) if isinstance(n,ast.FunctionDef) and n.name=='_update_curve_centering')
exec(compile(ast.Module(body=[method],type_ignores=[]),str(source),'exec'))
car=Obj(CarState=Obj(GearShifter=Obj(drive='drive')))
log=Obj(LaneChangeState=Obj(off=0),Desire=Obj(none=0),LiveCalibrationData=Obj(Status=Obj(calibrated=1)))
time=Obj(monotonic_ns=lambda: now)
def get_carrot_man(sm):return nav
class SM(dict):pass
for case in ('turn99','turn100','signal','steering','stale_car','stale_model','laneline','disabled','lane_change','lat_off','calibration','can_invalid','speed29','duplicate'):
  sm=SM(liveCalibration=Obj(calStatus=1))
  nav=Obj(activeCarrot=2,xDistToTurn=350)
  sm.all_checks=lambda x:True
  sm.updated={'modelV2':True}
  ctl=Obj(curve_centering=CurveCentering(),curve_centering_enabled=True,curve_centering_v15_enabled=True,lanefull_mode_enabled=False,curve_centering_eof=0,curve_centering_frame=0,sm=sm)
  cs=Obj(vEgo=30.,gearShifter='drive',steeringPressed=False,leftBlinker=False,rightBlinker=False,canValid=True,canTimeout=False,steerFaultTemporary=False,steerFaultPermanent=False)
  cc=Obj(latActive=True)
  model=synthetic(1)
  model.meta=Obj(laneChangeState=0,desire=0)
  for i in range(1,22):
    now=10000000000+i*50000000
    sm.recv_time={'modelV2':now*1e-9}
    sm.logMonoTime={'carState':now}
    model.timestampEof=now
    model.frameId=i
    if i==21:
      assert ctl.curve_centering_delta<0
      if case=='turn99':nav.xDistToTurn=99
      if case=='turn100':nav.xDistToTurn=100
      if case=='signal':cs.leftBlinker=True
      if case=='steering':cs.steeringPressed=True
      if case=='stale_car':sm.logMonoTime['carState']-=101000000
      if case=='stale_model':model.timestampEof-=201000000
      if case=='laneline':ctl.lanefull_mode_enabled=True
      if case=='disabled':ctl.curve_centering_enabled=False
      if case=='lane_change':model.meta.laneChangeState=1
      if case=='lat_off':cc.latActive=False
      if case=='calibration':sm['liveCalibration'].calStatus=0
      if case=='can_invalid':cs.canValid=False
      if case=='speed29':cs.vEgo=29/3.6
      if case=='duplicate':model.frameId-=1
    _update_curve_centering(ctl,cs,cc,model)
  print(case,ctl.curve_centering_delta)
  assert (ctl.curve_centering_delta!=0)==(case=='turn100')
