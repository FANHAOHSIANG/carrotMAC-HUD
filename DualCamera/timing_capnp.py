"""Bounded, schema-pinned extraction of timing-only fields, not a general LogReader.
Schema offsets from pycapnp 2.1.0 introspection of openpilot-carrot e6e91ac.
Never traverse GPS, CAN, driver images, user text, credentials or device identities.
"""
import struct

class DecodeError(ValueError): pass

def messages(fp):
    while True:
        h=fp.read(4)
        if not h:return
        if len(h)!=4:raise DecodeError('truncated header')
        n=struct.unpack('<I',h)[0]+1
        if not 1<=n<=512:raise DecodeError('segment count')
        rest=fp.read(4*n+(4 if n%2==0 else 0))
        if len(rest)!=4*n+(4 if n%2==0 else 0):raise DecodeError('truncated table')
        sizes=struct.unpack_from('<'+'I'*n,rest)
        if sum(sizes)>32*1024*1024:raise DecodeError('oversize message')
        seg=[]
        for size in sizes:
            data=fp.read(size*8)
            if len(data)!=size*8:raise DecodeError('truncated body')
            seg.append(data)
        yield Message(seg)

class Message:
    def __init__(self,segs):self.segs=segs
    def read(self,seg,pos,n):
        if not 0<=seg<len(self.segs) or pos<0 or pos+n>len(self.segs[seg]):raise DecodeError('pointer bounds')
        return self.segs[seg][pos:pos+n]
    def word(self,seg,pos):return struct.unpack('<Q',self.read(seg,pos,8))[0]
    def pointer(self,seg,pos,depth=0):
        if depth>8:raise DecodeError('pointer depth')
        w=self.word(seg,pos)
        if w==0:return None
        k=w&3
        if k==2:
            dest=w>>32;landing=((w>>3)&0x1fffffff)*8
            if not (w&4):return self.pointer(dest,landing,depth+1)
            first=self.word(dest,landing);tag=self.word(dest,landing+8)
            if first&7!=2 or tag&3 not in (0,1):raise DecodeError('bad double far')
            return tag,first>>32,((first>>3)&0x1fffffff)*8
        if k not in (0,1):raise DecodeError('unsupported pointer')
        off=(w>>2)&0x3fffffff
        if off&(1<<29):off-=1<<30
        return w,seg,pos+8+off*8
    def struct_at(self,seg,pos):
        p=self.pointer(seg,pos)
        if p is None:return Struct(self,seg,0,0,0)
        w,seg,pos=p
        if w&3:raise DecodeError('not a struct')
        dw=(w>>32)&0xffff;pc=w>>48
        self.read(seg,pos,(dw+pc)*8)
        return Struct(self,seg,pos,dw,pc)
    def root(self):return self.struct_at(0,0)

class Struct:
    def __init__(self,m,s,p,dw,pc):self.m,self.s,self.p,self.dw,self.pc=m,s,p,dw,pc
    def scalar(self,fmt,byte_offset,default=0):
        size=struct.calcsize(fmt)
        if byte_offset+size>self.dw*8:return default
        return struct.unpack(fmt,self.m.read(self.s,self.p+byte_offset,size))[0]
    def boolean(self,bit,default=False):
        return bool(self.scalar('<B',bit//8)&(1<<(bit%8))) ^ default
    def child(self,index):
        if index>=self.pc:return Struct(self.m,self.s,0,0,0)
        return self.m.struct_at(self.s,self.p+self.dw*8+index*8)
    def list_value(self,index,elem_type,max_count):
        if index>=self.pc:return b'' if elem_type==2 else ()
        point=self.m.pointer(self.s,self.p+self.dw*8+index*8)
        if point is None:return b'' if elem_type==2 else ()
        w,s,p=point
        if w&3!=1 or ((w>>32)&7)!=elem_type:raise DecodeError('list type')
        count=w>>35
        if count>max_count:raise DecodeError('list size')
        if elem_type==2:return self.m.read(s,p,count).rstrip(b'\0')
        if elem_type==4:return struct.unpack('<'+'f'*count,self.m.read(s,p,count*4))
        raise DecodeError('unsupported list')
    def text(self,index):return self.list_value(index,2,1024).decode('utf8','strict')

TYPES={0:'initData',1:'roadCameraState',5:'deviceState',6:'controlsState',12:'radarState',14:'roadEncodeIdx',18:'liveCalibration',21:'carState',62:'cameraOdometry',67:'carParams',68:'driverCameraState',72:'wideRoadCameraState',73:'modelV2',74:'driverEncodeIdx',75:'wideRoadEncodeIdx',84:'roadEncodeData',85:'driverEncodeData',86:'wideRoadEncodeData',87:'qRoadEncodeData',88:'qRoadEncodeIdx',126:'drivingModelData'}
def extract(m):
    e=m.root();d=e.scalar('<H',8);mono=e.scalar('<Q',0);valid=e.boolean(80,True)
    typ=TYPES.get(d,'other:'+str(d))
    out={'type':typ,'event_ns':mono,'valid':valid}
    if d not in (0,1,14,18,21,72,73,75,88):return out
    f=e.child(0)
    if d in (1,72):out.update(frame_id=f.scalar('<I',0),sof_ns=f.scalar('<Q',32),eof_ns=f.scalar('<Q',8),sensor_frame_id=f.scalar('<I',76))
    elif d in (14,75,88):out.update(frame_id=f.scalar('<I',0),sof_ns=f.scalar('<Q',24),eof_ns=f.scalar('<Q',32),segment=f.scalar('<i',12),segment_id=f.scalar('<I',16))
    elif d==0:out.update(git_commit=f.text(8),git_branch=f.text(9),version=f.text(3),device_type=f.scalar('<H',0))
    elif d==18:out.update(cal_status=f.scalar('<H',2),rpy=f.list_value(4,4,10),wide_rpy=f.list_value(6,4,10),height=f.list_value(7,4,10))
    elif d==21:out.update(v_ego=f.scalar('<f',0),a_ego=f.scalar('<f',28),can_valid=f.boolean(74))
    elif d==73:out.update(frame_id=f.scalar('<I',0),frame_id_extra=f.scalar('<I',28),model_execution=f.scalar('<f',12),eof_ns=f.scalar('<Q',16))
    return out
