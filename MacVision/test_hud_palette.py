"""Pure presentation palette contract; no vehicle or graphical runtime."""
from dataclasses import dataclass
import unittest
from unittest.mock import patch
from hud_style import THEMES, PALETTES, theme_choice, apply_palette, choose_panel, panel_choice, valid_route, fresh, frame_style, speed_scale, sanitized_navigation, transition, speed_positions, monitor_columns, map_layout, scene_art, road_fade_ranges, compact_route_box, ambient_color, surface_vertex_color, scene_center_shift, road_material_spec, material_vertex, card_spec, ribbon_bands, ribbon_color, reference_scene, reference_speed, reference_card, path_art_opacity, guide_art, arrow_spans, ar_grid_segments, visible_arrow_spans, photo_box, background_opacity, remote_appearance, ar_outline_allowed
from types import SimpleNamespace as N

@dataclass(frozen=True)
class Theme:
    bg: tuple = (0,0,0)
    panel_bg: tuple = (1,1,1)
    road: tuple = (2,2,2)
    faint: tuple = (3,3,3)
    gauge_bg: tuple = (4,4,4)
    route_panel_bg: tuple = (5,5,5)
    route_video_bg: tuple = (6,6,6)
    road_edge: tuple = (118,138,158)
    lane_marking_border: tuple = (3,6,10,205)
    road_edge_backing: tuple = (4,8,12,196)
    path_shadow: tuple = (0,0,0,110)
    path_highlight: tuple = (0,0,0)
    model_vehicle: tuple = (0,0,0)
    path_body: tuple = (48,146,255,230)
    text: tuple = (238,242,247)
    primary_vehicle: tuple = (92,112,134)

class PaletteTests(unittest.TestCase):
    def test_default_and_invalid(self):
        base = Theme(bg=(255,255,255))
        dark = Theme()
        for value in (None, [], {}, "unknown"):
            self.assertEqual(theme_choice({"hud_theme":value}), "original")
        self.assertIs(apply_palette(base,dark,"original"),base)
    def test_six_distinct_presentations(self):
        dark = Theme()
        self.assertEqual(len(THEMES),11)
        self.assertEqual(len(set(PALETTES.values())),10)
        for name in PALETTES:
            if name == "tesla":
                light = Theme(text=(20,30,40))
                with patch.dict("sys.modules", cluster_config=N(LIGHT_CLUSTER_THEME=light)):
                    result = apply_palette(dark,dark,name)
                self.assertEqual(result.text, light.text)
                self.assertEqual(result.path_body, (47,129,222,218))
                self.assertEqual(result.primary_vehicle, (42,58,74))
                self.assertEqual(theme_choice({"hud_theme":name}),name)
                continue
            result = apply_palette(dark,dark,name)
            self.assertEqual(result.path_body,dark.path_body)
            self.assertEqual(result.text,dark.text)
            self.assertEqual(result.primary_vehicle,dark.primary_vehicle)
            self.assertEqual(theme_choice({"hud_theme":name}),name)

class PanelTests(unittest.TestCase):
    def nav(self, age=0, active=True, off=False, route=True):
        meta=N(received_mono_s=100-age)
        return N(status=N(meta=meta,guidance_active=active,off_route=off,route_present=route),
                 route=N(meta=meta),current=N(meta=meta))
    def test_route_state(self):
        for n in (None,self.nav(11),self.nav(active=False),self.nav(off=True),self.nav(route=False),self.nav(-1)):
            self.assertFalse(valid_route(n,100))
            self.assertEqual(choose_panel("auto",0,0,2,7,n,100),2)
        self.assertTrue(valid_route(self.nav(),100))
        self.assertEqual(choose_panel("auto",0,0,2,7,self.nav(),100),7)
    def test_manual_and_legacy(self):
        self.assertEqual(panel_choice({}),"legacy")
        self.assertEqual(panel_choice({"hud_theme":"ar"}),"auto")
        self.assertEqual(choose_panel("monitor",7,0,2,7,self.nav(),100),2)
        self.assertEqual(choose_panel("navigation",0,0,2,7,None,100),7)
        self.assertEqual(choose_panel("auto",3,0,2,7,None,100),3)
        self.assertEqual(choose_panel("legacy",0,0,2,7,self.nav(),100),0)
    def test_frame(self):
        self.assertEqual(frame_style("original",12,1,(1,2,3)),(12,1,(1,2,3)))
        self.assertEqual(len({frame_style(t,12,1,(1,2,3)) for t in PALETTES}),10)
        self.assertTrue(all(.9<=speed_scale(t)<=1.05 for t in THEMES))
    def test_transition_keeps_initial_frame_stable(self):
        p, a = transition(None,2,100.)
        self.assertEqual(a,0.)
        p, a = transition(p,7,101.)
        self.assertEqual(a,1.)
        p, a = transition(p,7,101.12)
        self.assertAlmostEqual(a,.25)
        p, a = transition(p,7,102.)
        self.assertEqual(a,0.)
        p, a = transition(p,2,102.)
        self.assertEqual(a,1.)
    def test_layouts_fit_native_panels(self):
        native=(85.,351.,249.,339.)
        self.assertEqual(speed_positions("original",18,295,304,113.6,native),(*native,1.))
        self.assertEqual(len({speed_positions(t,18,295,304,113.6,native) for t in PALETTES}),10)
        for name in THEMES:
            sx,sy,cx,cy,scale=speed_positions(name,18,295,304,113.6,native)
            self.assertTrue(18<sx<151 and 210<cx<322)
            dx,dw,hx,hw=monitor_columns(name,1124,792)
            self.assertTrue(dx+dw<=hx or hx+hw<=dx)
            self.assertTrue(min(dx,hx)>=1124 and max(dx+dw,hx+hw)<=1916)
            layout=map_layout(name,1136,768,480)
            x,y,w,h=layout["rect"]
            self.assertTrue(x>=1136 and x+w<=1904 and y>=0 and y+h<=480)
    def test_scene_art(self):
        self.assertIsNone(scene_art("original"))
        self.assertEqual(len({scene_art(t) for t in PALETTES}),10)
        self.assertEqual(scene_art("minimal")[0],(0,0,0))
    def test_fade_never_extends_observed_surface(self):
        for n in (0,1,2,8,9,49,100):
            rows=road_fade_ranges(n)
            if n<2:
                self.assertEqual(rows,())
                continue
            self.assertEqual(rows[0][0],0)
            self.assertEqual(rows[-1][1],n)
            self.assertTrue(all(0<=a<b<=n and 0<=opacity<=1 for a,b,opacity in rows))
            self.assertTrue(all(a[1]-1==b[0] for a,b in zip(rows,rows[1:])))
    def test_compact_route_box(self):
        for name in PALETTES:
            x,y,w,h=compact_route_box(name,1124.,792.,480.)
            self.assertTrue(1124<=x<x+w<=1916 and 0<y<y+h<480)
            self.assertLess(w,600)
    def test_ambient_and_surface(self):
        for theme in PALETTES:
            for x in (0.,.47,1.):
                for y in (0.,.34,1.):
                    self.assertTrue(all(0<=v<=255 for v in ambient_color(theme,x,y)))
        self.assertEqual(ambient_color("minimal",.5,.5),(0,0,0))
        self.assertNotEqual(ambient_color("ar",.47,.34),ambient_color("ar",0.,.34))
        self.assertEqual(surface_vertex_color((30,40,50),200,0.,False)[3],0)
        self.assertEqual(surface_vertex_color((30,40,50),200,1.,False)[3],0)
        self.assertEqual(surface_vertex_color((30,40,50),200,.5,False)[3],200)
        self.assertLess(surface_vertex_color((30,40,50),200,.5,True)[0],surface_vertex_color((30,40,50),200,.5,False)[0])
    def test_scene_center_shift(self):
        self.assertEqual(scene_center_shift("ar",396.,True,False,False),140.)
        self.assertEqual(scene_center_shift("original",396.,True,False,False),396.)
        self.assertEqual(scene_center_shift("ar",396.,False,False,False),396.)
        self.assertEqual(scene_center_shift("ar",396.,True,True,False),396.)
        self.assertEqual(scene_center_shift("ar",396.,True,False,True),396.)
    def test_theme_components_are_independent(self):
        self.assertIsNone(road_material_spec("original"))
        self.assertEqual(len({road_material_spec(t)[0] for t in PALETTES}),6)
        self.assertEqual(len({card_spec(t)[0] for t in PALETTES}),6)
        for t in PALETTES:
            _,bands,opacity=road_material_spec(t)
            self.assertEqual((bands[0],bands[-1]),(0.,1.))
            self.assertTrue(all(a<b for a,b in zip(bands,bands[1:])))
            self.assertTrue(0<=opacity<=1)
            for y in (0.,.2,.5,1.):
                for x in bands:
                    self.assertTrue(all(0<=c<=255 for c in material_vertex(t,(50,60,70),230,y,x)))
            self.assertEqual(material_vertex(t,(50,60,70),230,0.,.5)[3],0)
            self.assertEqual(material_vertex(t,(50,60,70),230,1.,.5)[3],0)
        self.assertEqual(material_vertex("minimal",(50,60,70),230,.5,.5)[3],0)
    def test_ribbon_profiles(self):
        native=(48,146,255,230)
        accent=(67,213,233)
        self.assertEqual(ribbon_bands("original"),())
        self.assertEqual(ribbon_color("original","body",native,accent,.5),native)
        self.assertEqual(ribbon_color("minimal","backing",native,accent,0.),native)
        for theme in PALETTES:
            bands=ribbon_bands(theme)
            self.assertEqual((bands[0],bands[-1]),(0.,1.))
            self.assertTrue(all(a<b for a,b in zip(bands,bands[1:])))
            self.assertEqual(ribbon_color(theme,"body",native,accent,.5),native)
            for u in bands:
                body=ribbon_color(theme,"body",native,accent,u)
                backing=ribbon_color(theme,"backing",native,accent,u)
                self.assertEqual(body[:3],native[:3])
                self.assertTrue(all(0<=c<=255 for c in backing))
                self.assertLessEqual(backing[3],native[3])
        self.assertGreater(len({ribbon_color(t,"backing",native,accent,.3) for t in PALETTES}),4)
    def test_reference_composition(self):
        self.assertIsNone(reference_scene("original"))
        self.assertIsNone(reference_speed("original"))
        for t in PALETTES:
            y,z,ty,tz,fov,width=reference_scene(t)
            self.assertLess(y,0.)
            self.assertGreater(ty,0.)
            if t == "tesla":
                self.assertEqual((y,z,ty,tz,fov,width), (-11.2,5.7,21.,-.2,35.,2.05))
            else:
                self.assertTrue(3.5<z<6. and 29.<fov<35. and 1.<width<2.5)
            sx,sy,cx,cy,lx,ly=reference_speed(t)
            self.assertTrue(80<sx<180 and 190<sy<240 and 290<cy<340 and 270<lx<340)
            w,h=reference_card(t)
            self.assertTrue(400<w<500 and 140<h<200)
            self.assertEqual(path_art_opacity(t,.5,0.),0)
            self.assertEqual(path_art_opacity(t,.5,1.),0)
            self.assertEqual(path_art_opacity(t,0.,.5),0)
            self.assertGreater(path_art_opacity(t,.5,.5),100)
    def test_guide_art_bounds(self):
        self.assertIsNone(guide_art("original"))
        self.assertEqual(len({guide_art(t) for t in PALETTES}),10)
        for t in PALETTES:
            w,fill,arrow,alpha=guide_art(t)
            self.assertTrue(2.<w<3. and .5<alpha<=1.)
            self.assertTrue(all(0<=c<=255 for c in (*fill,*arrow)))
        for start,end in ((0.,5.),(4.,18.),(5.,75.),(5.,5.),(0.,float("nan"))):
            spans=arrow_spans(start,end)
            self.assertLessEqual(len(spans),3)
            self.assertTrue(all(start<a<b<end for a,b in spans))
        self.assertEqual(arrow_spans(0.,5.),())
        self.assertEqual(len(arrow_spans(4.,40.)),3)
        for a,b,c,d,alpha in ar_grid_segments():
            self.assertTrue(all(0<=v<=1 for v in (a,b,c,d)))
            self.assertTrue(max(a,c)<=.31 or min(a,c)>=.69)
            self.assertTrue(0<alpha<=55)
    def test_adaptive_guide(self):
        for end in (5.,8.,12.,18.,30.,80.):
            spans=visible_arrow_spans(4.,end,4.18)
            self.assertLessEqual(len(spans),3)
            self.assertTrue(all(5.08<=a<b<=end-.65 for a,b in spans))
        self.assertEqual(visible_arrow_spans(4.,5.,4.18),())
        self.assertEqual(len(visible_arrow_spans(4.,12.,4.18)),1)
        self.assertEqual(len(visible_arrow_spans(4.,80.,4.18)),3)
        self.assertEqual(visible_arrow_spans(4.,float("nan"),4.18),())
    def test_photo_safe_zone(self):
        for iw,ih in ((1024,576),(600,1200),(1280,720)):
            x,y,w,h=photo_box(1920,462,iw,ih)
            self.assertTrue(0<=x<x+w<480 and 0<=y<y+h<=462)
        self.assertIsNone(photo_box(0,462,1024,576))
        self.assertEqual(background_opacity({}),14)
        self.assertEqual(background_opacity({"hyundai_background_opacity":18}),18)
        self.assertEqual(background_opacity({"hyundai_background_opacity":100}),14)
    def test_photo_feather_mesh(self):
        from hud_style import photo_feather_mesh
        quads = photo_feather_mesh()
        self.assertEqual(len(quads),81)
        vertices = [v for q in quads for v in q]
        self.assertTrue(all(0<=u<=1 and 0<=v<=1 and 0<=a<=1 for u,v,a in vertices))
        self.assertTrue(all(a==0 for u,v,a in vertices if u in (0.,1.) or v in (0.,1.)))
        self.assertTrue(any(a==1 for u,v,a in vertices))
        self.assertTrue(any(0<a<1 for u,v,a in vertices))
        self.assertAlmostEqual(sum((q[2][0]-q[0][0])*(q[2][1]-q[0][1]) for q in quads),1.)

    def test_remote_appearance(self):
        import base64
        local=("original","legacy",False,14)
        encode=lambda v:base64.b64encode(str(v).encode()).decode()
        self.assertEqual(remote_appearance({},local),local)
        self.assertEqual(remote_appearance(None,local),local)
        keys=("ClusterMacHudStyle","ClusterMacHudPanel","ClusterMacHudPhoto","ClusterMacHudPhotoOpacity")
        data=dict(zip(keys,map(encode,(7,2,2,3))))
        self.assertEqual(remote_appearance(data,local),("hyundai","auto",True,18))
        self.assertEqual(remote_appearance({keys[0]:encode(2)},local),("ar","auto",False,14))
        self.assertEqual(remote_appearance(dict(zip(keys,map(encode,(0,0,0,0)))),local),local)
        self.assertEqual(remote_appearance({keys[0]:"!",keys[1]:encode(99)},local),local)
    def test_ar_outline_only_native_nonwarning_targets(self):
        from types import SimpleNamespace
        v=SimpleNamespace(source="radarState",primary=False,cut_in=False,confidence=.9)
        self.assertTrue(ar_outline_allowed(v))
        v.primary=True
        self.assertFalse(ar_outline_allowed(v))
        v.primary=False
        v.cut_in=True
        self.assertFalse(ar_outline_allowed(v))
        v.cut_in=False
        v.confidence=.2
        self.assertFalse(ar_outline_allowed(v))
    def test_stale_map(self):
        @dataclass(frozen=True)
        class State:
            navi_live: object
            navi_dashboard: object
        s=State(self.nav(11),object())
        self.assertIsNone(sanitized_navigation(s,100).navi_live)
        self.assertIsNone(sanitized_navigation(s,100).navi_dashboard)

if __name__ == "__main__":
    unittest.main()
