"""AR finish tests: unchanged mesh bounds and lamps; feather within the mask."""
import math
import unittest
from hud_ar_finish import ego_finish_vertices, road_color, feather_vertices, draw_flow_stroke
from hud_cruise_flow import cruise_streaks, mask_segments

PAINT=(200,211,218)
ROOF=((-0.32,-.36,.958),(.32,-.36,.958),(.365,-.315,.958),
      (.365,.105,.958),(.32,.15,.958),(-.32,.15,.958),
      (-.365,.105,.958),(-.365,-.315,.958))
LAMP=(255,42,45)
LAMP_POINTS=((-0.4,-.535,.5),(.4,-.535,.5),(.4,-.535,.6),(-.4,-.535,.6))


def twice_area(points):
    return sum(a[0]*b[1]-a[1]*b[0] for a,b in zip(points,points[1:]+points[:1]))


class ARFinishTest(unittest.TestCase):
    def test_roof_subdivision_has_no_extra_surface_or_envelope(self):
        faces=((PAINT,ROOF),(LAMP,LAMP_POINTS))
        vertices=ego_finish_vertices(faces,PAINT)
        roof=tuple((rgb,p) for rgb,p in vertices if p[2]==.958)
        self.assertGreater(len(roof),18)
        self.assertGreater(len(set(rgb for rgb,_ in roof)),3)
        self.assertAlmostEqual(sum(twice_area(tuple(p for _,p in roof[i:i+3]))
                                   for i in range(0,len(roof),3)),twice_area(ROOF))
        for _,p in roof:
            self.assertTrue(all(twice_area((a,b,p))>=-1e-10 for a,b in zip(ROOF,ROOF[1:]+ROOF[:1])))
        lamp=tuple((rgb,p) for rgb,p in vertices if p[2]!=.958)
        self.assertEqual(lamp,tuple((LAMP,LAMP_POINTS[j]) for i in (1,2) for j in (0,i,i+1)))
        self.assertIs(ego_finish_vertices(faces,PAINT),vertices)

    def test_road_opacity_is_identical(self):
        for t in (0.,.08,.12,.5,.76,.9,1.):
            fade=min(1.,t/.12,(1.-t)/.24)
            fade=fade*fade*(3.-2.*fade)
            for u in (0.,.18,.5,.82,1.):
                r=road_color((43,60,72),160,t,u,.84)
                self.assertEqual(r[-1],round(160*fade*.84))
                self.assertTrue(all(0<=v<=255 for v in r))
        self.assertNotEqual(road_color((43,60,72),160,.5,0.,.84),
                            road_color((43,60,72),160,.5,.5,.84))

    def test_feather_winding_alpha_and_bounds(self):
        for x,y,xx,yy in ((10,10,80,20),(80,20,10,10),(0,10,0,80),(8,12,8.1,12.05)):
            width=4.2
            vertices=feather_vertices(x,y,xx,yy,width,(67,213,233),143)
            self.assertEqual(len(vertices),54)
            self.assertEqual(set(v[-1] for v in vertices),{0,143})
            length=math.hypot(xx-x,yy-y)
            dx,dy=(xx-x)/length,(yy-y)/length
            for a,b,*_ in vertices:
                along=(a-x)*dx+(b-y)*dy
                across=-(a-x)*dy+(b-y)*dx
                self.assertTrue(-.650001<=along<=length+.650001)
                self.assertLessEqual(abs(across),width*.5+.650001)
            for i in range(0,len(vertices),3):
                tri=tuple(v[:2] for v in vertices[i:i+3])
                self.assertLess(twice_area(tri),1e-9)
        self.assertFalse(feather_vertices(0,0,0,0,3,(1,2,3),100))

    def test_soft_core_keeps_full_halo_out_of_masks(self):
        width,height=1920,462
        for cx,offset in ((.294,0),(.427,230)):
            center=cx*width
            regions=((0,0,1920,120),(0,0,370,480),(0,252,460,480),
                     (center-110,0,center+110,480),
                     (968+offset-54,0,968+offset+78+54,386),
                     (1124-62+offset-65,350,1124-62+offset+65,480),(1124,0,1920,480))
            boxes=tuple((l,t*height/480,r,b*height/480) for l,t,r,b in regions)
            for phase in range(40):
                lines=mask_segments(cruise_streaks(cx,phase/40,.8,(67,213,233),True,1124/1920),boxes,width,height)
                for x,y,xx,yy,w,rgb,alpha in lines:
                    if alpha<48:
                        continue
                    for px,py,*_ in feather_vertices(x*width,y*height,xx*width,yy*height,w*height/480,rgb,alpha):
                        self.assertFalse(any(l<px<r and t<py<b for l,t,r,b in boxes))

    def test_legacy_stroke_does_not_use_custom_mesh(self):
        class Fake:
            def __init__(self): self.calls=[]
            def __getattr__(self,name):
                def call(*args):
                    self.calls.append(name)
                    return args
                return call
        rl=Fake()
        draw_flow_stroke(rl,0,0,10,20,3,(1,2,3),150,soft=False)
        self.assertEqual(rl.calls,["Vector2","Vector2","Color","draw_line_ex"])
        rl=Fake()
        draw_flow_stroke(rl,0,0,10,20,3,(1,2,3),150,soft=True)
        self.assertEqual(rl.calls.count("rl_vertex2f"),54)
        self.assertEqual(rl.calls.count("rl_begin"),1)
        self.assertEqual(rl.calls.count("rl_end"),1)


if __name__=="__main__":
    unittest.main()
