"""Cross-check allowlist offsets/decoding against official pycapnp on synthetic data.
Run in a separate process with the exact historical schema, not two schema versions
loaded into a single parser. Nothing here uses or uploads private log content.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import random
from .timing_capnp import messages, extract
from .replay import SCHEMA_LOG_SHA256

SCHEMA_DIGESTS = {
    'log.capnp': SCHEMA_LOG_SHA256,
    'custom.capnp': '43a9712ad848cd5f727ea957fac4f620cac06a9ef3b6b6bf898accf1f6b91f4d',
    'car.capnp': 'a5439052976b51b945c00dd1ee20279efc1af0d797cbb0360da9be7f095ef5db',
}


def verify(root: Path):
    import capnp
    for name,digest in SCHEMA_DIGESTS.items():
        if hashlib.sha256((root/name).read_bytes()).hexdigest()!=digest:
            raise ValueError('historical schema hash mismatch: '+name)
    parser=capnp.SchemaParser()
    log=parser.load(str(root/'log.capnp'),imports=[str(root)])
    car=parser.load(str(root/'car.capnp'),imports=[str(root)])
    for sch,expected in [
        (log.Event.schema, {'logMonoTime':0,'valid':80}),
        (log.FrameData.schema, {'frameId':0,'timestampEof':1,'timestampSof':4,'frameIdSensor':19}),
        (log.EncodeIndex.schema, {'frameId':0,'segmentNum':3,'segmentId':4,'timestampSof':3,'timestampEof':4}),
        (log.InitData.schema, {'gitCommit':8,'gitBranch':9,'version':3,'deviceType':0}),
        (car.CarState.schema, {'vEgo':0,'aEgo':7,'canValid':74}),
        (log.LiveCalibrationData.schema, {'calStatus':1,'rpyCalib':4,'wideFromDeviceEuler':6,'height':7}),
        (log.ModelDataV2.schema, {'frameId':0,'frameIdExtra':7,'timestampEof':2,'modelExecutionTime':3}),
    ]:
        for key,offset in expected.items():
            assert sch.fields[key].proto.slot.offset==offset,(key,offset)
    assert log.Event.schema.node.struct.discriminantOffset==4
    rng=random.Random(20261207);count=0;multiple=0
    types=('roadCameraState','wideRoadCameraState','roadEncodeIdx','wideRoadEncodeIdx','qRoadEncodeIdx','initData','carState','liveCalibration','modelV2')
    for words in (1,2,8,1024):
        for t in types:
            for sample in range(8):
                e=log.Event.new_message(num_first_segment_words=words)
                e.logMonoTime=rng.randrange(10**9,10**12);e.valid=bool(sample%2)
                f=e.init(t)
                if t.endswith('CameraState'):
                    f.frameId=rng.randrange(2**32);f.frameIdSensor=rng.randrange(2**32)
                    f.timestampSof=e.logMonoTime-30_000_000;f.timestampEof=e.logMonoTime-20_000_000
                elif t.endswith('EncodeIdx'):
                    f.frameId=rng.randrange(2**32);f.segmentNum=rng.randrange(100);f.segmentId=rng.randrange(1200)
                    f.timestampSof=e.logMonoTime-30_000_000;f.timestampEof=e.logMonoTime-20_000_000
                elif t=='initData':
                    f.gitCommit='0'*40;f.gitBranch='synthetic/schema-'+str(sample);f.version='test'
                elif t=='carState':f.vEgo=rng.random()*30;f.aEgo=rng.random()*3;f.canValid=bool(sample%2)
                elif t=='liveCalibration':
                    f.calStatus=1;f.rpyCalib=[.01,rng.random(),.03];f.wideFromDeviceEuler=[.04,.05,.06];f.height=[1.5]
                else:
                    f.frameId=rng.randrange(2**32);f.frameIdExtra=rng.randrange(2**32);f.modelExecutionTime=.03+rng.random()*.01;f.timestampEof=e.logMonoTime-20_000_000
                raw=e.to_bytes();multiple+=int.from_bytes(raw[:4],'little')>0
                actual=extract(next(messages(io.BytesIO(raw))))
                with log.Event.from_bytes(raw) as event:
                    f=getattr(event,t);expected={'type':t,'event_ns':event.logMonoTime,'valid':event.valid}
                    if t.endswith('CameraState'):
                        expected.update(frame_id=f.frameId,sof_ns=f.timestampSof,eof_ns=f.timestampEof,sensor_frame_id=f.frameIdSensor)
                    elif t.endswith('EncodeIdx'):
                        expected.update(frame_id=f.frameId,sof_ns=f.timestampSof,eof_ns=f.timestampEof,segment=f.segmentNum,segment_id=f.segmentId)
                    elif t=='initData':expected.update(git_commit=f.gitCommit,git_branch=f.gitBranch,version=f.version,device_type=f.deviceType.raw)
                    elif t=='carState':expected.update(v_ego=f.vEgo,a_ego=f.aEgo,can_valid=f.canValid)
                    elif t=='liveCalibration':expected.update(cal_status=f.calStatus.raw,rpy=tuple(f.rpyCalib),wide_rpy=tuple(f.wideFromDeviceEuler),height=tuple(f.height))
                    else:expected.update(frame_id=f.frameId,frame_id_extra=f.frameIdExtra,model_execution=f.modelExecutionTime,eof_ns=f.timestampEof)
                assert actual==expected,(words,t,actual,expected)
                count+=1
    return {'passed':True,'synthetic_cases':count,'multi_segment_cases':multiple,
            'schema_sha256':SCHEMA_DIGESTS,'private_data_used':False}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--schema',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();result=verify(a.schema)
    with a.out.open('x',encoding='utf8') as fp:json.dump(result,fp,indent=2)
    print(json.dumps(result))
if __name__=='__main__':main()
