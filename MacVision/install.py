"""Entry point for the preserved installer plus reversible signature ornaments.
The core is byte-identical to b9b1577; only explicit display hooks extend it.
"""
import install_base as _base

_base.MODULES += ("hud_signature.py",)
# Added last, reversed first by the original install/remove transaction.
_base.POLISH_HOOKS += (('    def _draw_mac_reference_speed_shell(self,choice) -> None:\n', '    def _draw_mac_reference_speed_shell(self,choice) -> None:\n        from hud_signature import draw_instrument\n        if draw_instrument(rl,choice):\n            return\n'), ('        self._rounded_rect(panel_x, panel_y, panel_w, panel_h, radius, theme.panel_bg, outline, border)\n', '        self._rounded_rect(panel_x, panel_y, panel_w, panel_h, radius, theme.panel_bg, outline, border)\n        from hud_signature import draw_panel\n        draw_panel(rl,HUD_THEME,panel_x,panel_y,panel_w,panel_h)\n'), ('            if HUD_THEME in ("ar", "technology") and screen_mode in (CLUSTER_SCREEN_MODE_DEFAULT, CLUSTER_SCREEN_MODE_DEBUG_SYSTEM, CLUSTER_SCREEN_MODE_MAP_CARD):\n', '            if HUD_THEME in ("ar", "technology", "premium", "bmw", "hyundai", "tesla", "fusion") and screen_mode in (CLUSTER_SCREEN_MODE_DEFAULT, CLUSTER_SCREEN_MODE_DEBUG_SYSTEM, CLUSTER_SCREEN_MODE_MAP_CARD):\n'), ('                draw_motion_art(rl,state,signal_lights,DESIGN_WIDTH,DESIGN_HEIGHT,**MOTION_OPTIONS)\n', '                draw_motion_art(rl,state,signal_lights,DESIGN_WIDTH,DESIGN_HEIGHT,theme=HUD_THEME,**MOTION_OPTIONS)\n'), ('        from hud_style import HUD_THEME, apply_palette\n', '        from hud_signature import configure_style\n        configure_style()\n        from hud_style import HUD_THEME, apply_palette\n'))

# Opt-in model-surface flow: reversible and below every native semantic layer.
_base.MODULES += ("hud_road_flow.py",)
_base.POLISH_HOOKS += ((
    "            self._draw_mac_theme_surface(scene.road_surface)\n",
    "            self._draw_mac_theme_surface(scene.road_surface)\n"
    "            if self._mac_reference_layout(state):\n"
    "                from hud_road_flow import draw as draw_road_flow, clip_bounds\n"
    "                from hud_style import HUD_THEME, MOTION_OPTIONS\n"
    "                draw_road_flow(rl,scene.road_surface,state,time.monotonic(),clip=clip_bounds(self.width,self.height,self._effective_screen_mode(state)==CLUSTER_SCREEN_MODE_MAP_CARD),theme=HUD_THEME,**MOTION_OPTIONS)\n",
),)

# Keep small CJK requests in a stable ASCII-sized atlas. Existing coverage
# validation remains mandatory; this avoids repeated tiny-atlas churn in P/R.
_base.MODULES += ("hud_route_trim.py",)
_base.POLISH_HOOKS += (
    ("                key = tuple(sorted(set(map(ord, text))))\n",
     "                key = tuple(sorted(set(map(ord, text)) | set(range(32,127))))\n"),
    ("        self._draw_navi_turn_icon(g.turn_type,x+59.,y+54.,76.)\n",
     "        from hud_route_trim import draw_route_trim\n"
     "        draw_route_trim(rl,choice,x,y,w,h)\n"
     "        self._draw_navi_turn_icon(g.turn_type,x+59.,y+54.,76.)\n"),
)

# Reversible opt-in sustained-acceleration background; checked on EVERY frame.
_base.MODULES += ("hud_warp.py",)
_base.POLISH_HOOKS += (('        gear = gear_screen(state)\n        if gear is not None:\n            self._gear_screens.draw(self, state, gear)\n', '        from hud_warp import tick_renderer\n        tick_renderer(self,state,time.monotonic())\n        gear = gear_screen(state)\n        if gear is not None:\n            self._gear_screens.draw(self, state, gear)\n'), ('        self._draw_mac_scene_art(state)\n', '        self._draw_mac_scene_art(state)\n        from hud_warp import draw_background\n        draw_background(rl,self,state)\n'), ('            if self._mac_reference_layout(state):\n                from hud_road_flow import draw as draw_road_flow, clip_bounds\n', '            from hud_warp import WARP_ENABLED\n            if self._mac_reference_layout(state) and not WARP_ENABLED:\n                from hud_road_flow import draw as draw_road_flow, clip_bounds\n'), ('                draw_motion_art(rl,state,signal_lights,DESIGN_WIDTH,DESIGN_HEIGHT,theme=HUD_THEME,**MOTION_OPTIONS)\n', '                from hud_warp import WARP_ENABLED\n                motion_options=dict(MOTION_OPTIONS)\n                if WARP_ENABLED:\n                    motion_options["motion"]=False\n                draw_motion_art(rl,state,signal_lights,DESIGN_WIDTH,DESIGN_HEIGHT,theme=HUD_THEME,**motion_options)\n'))

# Additive hooks keep the prior installed form reversible; do not rewrite the
# existing published rows (older installations are normalized in reverse order).
_base.MODULES += ("hud_cruise_flow.py", "hud_ar_art.py", "hud_visible_warp.py", "hud_ar_finish.py")
_base.ROAD_EDGE_HOOKS += (
    ('cluster_models.py', '    right_road_edge_offset: float | None = None\n',
     '    hud_motion_received: float = 0.0\n    hud_motion_deadline: float = 0.0\n'),
    ('cluster_live.py', '        cruise_override_kph = None\n',
     '        from hud_warp import live_motion_times\n'
     '        motion_received,motion_deadline=live_motion_times(self,car_state,now)\n'
     '        state=replace(state,hud_motion_received=motion_received,hud_motion_deadline=motion_deadline)\n'),
)
_base.POLISH_HOOKS += (
    ('        draw_background(rl,self,state)\n',
     '        draw_background(rl,self,state)\n'
     '        from hud_warp import draw_cruise_background\n'
     '        draw_cruise_background(rl,self,state)\n'),
    ('            from hud_warp import WARP_ENABLED\n'
     '            if self._mac_reference_layout(state) and not WARP_ENABLED:\n',
     '            from hud_warp import ordinary_motion_enabled\n'
     '            if self._mac_reference_layout(state) and ordinary_motion_enabled(self):\n'),
    ('                from hud_warp import WARP_ENABLED\n'
     '                motion_options=dict(MOTION_OPTIONS)\n'
     '                if WARP_ENABLED:\n'
     '                    motion_options["motion"]=False\n',
     '                from hud_warp import ordinary_motion_enabled\n'
     '                motion_options=dict(MOTION_OPTIONS)\n'
     '                if not ordinary_motion_enabled(self):\n'
     '                    motion_options["motion"]=False\n'),
)

# Separate reversible anchors allow in-place upgrades from the previous helper.
_base.MODULES += ("hud_lab.py",)
_base.ROAD_EDGE_HOOKS += (
    ('cluster_models.py', '    model_path: tuple[ModelPathPoint, ...] = ()\n',
     '    hud_lab_frame: tuple = ()\n'),
    ('cluster_live.py', '        cruise_override_label = None\n',
     '        from hud_lab import capture\n'
     '        state = replace(state, hud_lab_frame=capture(self, state))\n'),
)
_lab_scene = '            from hud_style import HUD_THEME,valid_route\n'
_lab_speed = ('            self._draw_text("km/h" if self.is_metric else "mph", speed_x,\n'
              '                            speed_y+65. if reference_layout else SPEED_PANEL_Y+SPEED_PANEL_H+11.,\n')
_base.POLISH_HOOKS += (
    (_lab_scene, _lab_scene +
     '            from hud_lab import draw_lab\n'
     '            draw_lab(rl, self, state, scene, time.monotonic())\n'),
    (_lab_speed,
     '            from hud_lab import speed_caption\n'
     '            self._draw_text(speed_caption(self, state, time.monotonic()), speed_x,\n'
     '                            speed_y+65. if reference_layout else SPEED_PANEL_Y+SPEED_PANEL_H+11.,\n'),
)

# Preserve the existing CLI and import contract for installer regression tests.
from install_base import *

if __name__ == "__main__":
    install(Path(sys.argv[1]), "--remove" in sys.argv[2:], "--check" in sys.argv[2:])
