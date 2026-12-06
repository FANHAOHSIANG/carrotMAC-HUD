"""Install or remove Mac Vision and the Mac-only HUD appearance controls."""
import ast
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory

SRC = Path(__file__).resolve().parent
REL = Path("openpilot/selfdrive/carrot/cluster")
FILES = ("cluster_models.py", "cluster_live.py", "cluster_renderer.py", "cluster_scene.py", "cluster_route_replay.py")
MODULES = ("hud_style.py", "ioniq5_model.py", "mac_vision_overlay.py", "hud_road_edges.py",
           "hud_object_icons.py", "mac_vision_icons.py", "hud_motion_art.py", "hud_material.py", "hud_cjk_font.py")
LOOP = "            for vehicle in scene.vehicles:\n"
LEGACY_MODEL_LOOP = """            if scene.vehicles:
                from ioniq5_model import draw as draw_ioniq5
                self._draw_vehicle_shadow(scene.vehicles[0])
                draw_ioniq5(scene.vehicles[0])
            for vehicle in scene.vehicles[1:]:
"""
MODEL_LOOP = LEGACY_MODEL_LOOP.replace(
    "            for vehicle in scene.vehicles[1:]:\n",
    "            from mac_vision_overlay import draw as draw_mac_vision\n"
    "            drawn_bikes = draw_mac_vision(self, state, scene.scene_shift_x_m, EGO_FORWARD_M, scene.vehicles[1:])\n"
    "            for index, vehicle in enumerate(scene.vehicles[1:]):\n"
    "                if index in drawn_bikes:\n                    continue\n")
OLD_LAMPS = "                    self._draw_ego_lamps(scene.vehicles[0], brake, left, right)"
NEW_LAMPS = """                    from ioniq5_model import draw_lamps
                    draw_lamps(scene.vehicles[0], brake, left, right)"""
ARROWS = "        if not lit and not show_inactive:\n"
LIMIT = "        if state.speed_limit_kph is not None or state.navi_debug is not None:\n"
ROAD_EDGE_HOOKS = (
    ('cluster_models.py', '    left_road_edge_offset: float | None = None\n',
     '    road_edge_filter_active: bool = False\n'),
    ('cluster_live.py', '        return replace(\n            state,\n            onroad=onroad,\n',
     '        from hud_road_edges import filter_live_targets\n        if self._service_alive("modelV2") and self._service_valid("modelV2"):\n            state = filter_live_targets(state, self._service_receive_time("modelV2"), now)\n'),
)
LEGACY_CAR_MARKER = ('        self._draw_vehicle_box(marker_vehicle)\n',
     '        if vehicle.source.startswith("modelV2") or vehicle.source == "radarState":\n'
     '            from mac_vision_overlay import draw_native_car\n'
     '            draw_native_car(self, vehicle, Vec3)\n'
     '        else:\n'
     '            self._draw_vehicle_box(marker_vehicle)\n')
# These insertions run inside the same post-3D matrix as native distance/speed
# labels. At rest the existing renderer doesn't need any extra text measurement.
BADGE_CALL = "            self._draw_vehicle_badges(\n"
BADGE_END = ('                state.radar_source_color_mode,\n'
             '            )\n'
             '            self._profile_add("draw_scene.vehicle_badges", profile_stage)\n')
BADGE_SIGNATURE = ('        radar_source_color_mode: int = 0,\n'
                   '    ) -> None:\n'
                   '        show_vehicle_info = radar_info_shows_vehicle(radar_info_mode)\n')
METRIC_SIGNATURE = ('        bounds: tuple[float, float, float, float] | None = None,\n'
                    '    ) -> None:\n'
                    '        lead = next((label for label in labels if vehicle_has_lead_one_metrics(label.vehicle)), None)\n')
METRIC_RECTS_PARAM = '        metric_rects: list[tuple[float, float, float, float]] | None = None,\n'
VISIBLE_METRIC = """            if protected is not None and rectangles_overlap(self._vehicle_metric_label_rect(label), protected):
                continue
            visible.append(label)
        if lead is not None:
            visible.append(lead)
"""
CAMERA_BACKGROUND = """    def _draw_camera_background(
        self,
        state: ClusterUiState,
        projection: CameraOverlayProjection | None = None,
    ) -> None:
"""
CAMERA_OVERLAY = CAMERA_BACKGROUND.replace('_draw_camera_background', '_draw_camera_projected_overlay').replace(
    '        self,\n', '        self,\n        scene: ClusterScene,\n')
CAMERA_PROFILE = '            self._profile_add("render_world.camera_projected_overlay", profile_stage)\n'
CAMERA_OVERLAY_CALL = '            self._draw_camera_projected_overlay(scene, state, projection)\n'
CAMERA_VIGNETTE = '                rl.draw_rectangle_rec(projection.dest, rl_color((0, 0, 0), CAMERA_BACKGROUND_VIGNETTE_ALPHA))\n'
CAMERA_METRIC_END = ('            ))\n'
                     '            self._profile_add("render_world.camera_projected_overlay.vehicles", profile_stage)\n')
CAMERA_HOOKS = (
    (CAMERA_BACKGROUND, CAMERA_BACKGROUND.replace(' -> None:', ' -> tuple | None:')),
    ('            self._draw_camera_background(state, projection)\n',
     '            display_frame = self._draw_camera_background(state, projection)\n'),
    (CAMERA_VIGNETTE, CAMERA_VIGNETTE +
     '                if texture is None and (overlay is None or overlay.video_rgba is None):\n'
     '                    return getattr(live_camera, "last_frame", None)\n'),
    (CAMERA_OVERLAY, CAMERA_OVERLAY.replace('    ) -> None:', METRIC_RECTS_PARAM + '    ) -> None:')),
    (CAMERA_OVERLAY_CALL + CAMERA_PROFILE,
     '            from mac_vision_overlay import draw_camera_icons, has_camera_icons\n'
     '            metric_rects = [] if has_camera_icons(self, display_frame) else None\n'
     '            self._draw_camera_projected_overlay(scene, state, projection, metric_rects)\n'
     '            if metric_rects is not None:\n'
     '                draw_camera_icons(self, state, projection, display_frame, metric_rects)\n' + CAMERA_PROFILE),
    (CAMERA_METRIC_END, CAMERA_METRIC_END.replace('            ))\n', '            ), metric_rects)\n')),
)
ICON_HOOKS = (
    (BADGE_CALL, '            from mac_vision_overlay import draw_scene_icons, has_scene_icons\n'
     '            metric_rects = [] if has_scene_icons(self) else None\n' + BADGE_CALL),
    (BADGE_END, """                state.radar_source_color_mode,
                metric_rects,
            )
            if metric_rects is not None:
                left = driving_offset_x if abs(view_shift_x) > .001 else 0.
                right = left + NAVI_LIVE_PANEL_X * self.width / DESIGN_WIDTH if abs(view_shift_x) > .001 else float(self.width)
                bounds = (left - scene_offset_x, 0., right - scene_offset_x, self.height)
                draw_scene_icons(self, state, camera, bounds, metric_rects)
            self._profile_add("draw_scene.vehicle_badges", profile_stage)
"""),
    (BADGE_SIGNATURE, BADGE_SIGNATURE.replace('    ) -> None:', METRIC_RECTS_PARAM + '    ) -> None:')),
    ('        self._draw_vehicle_metric_labels(metric_labels)\n',
     '        self._draw_vehicle_metric_labels(metric_labels, metric_rects=metric_rects)\n'),
    (METRIC_SIGNATURE, METRIC_SIGNATURE.replace('    ) -> None:', METRIC_RECTS_PARAM + '    ) -> None:')),
    (VISIBLE_METRIC, """            rect = self._vehicle_metric_label_rect(label) if protected is not None or metric_rects is not None else None
            if protected is not None and rectangles_overlap(rect, protected):
                continue
            visible.append(label)
            if metric_rects is not None:
                metric_rects.append(rect)
        if lead is not None:
            visible.append(lead)
            if metric_rects is not None:
                metric_rects.append((x + dx, y + dy, width, height))
"""),
)
HOOKS = (
    ('        self._theme = current_cluster_theme(self.theme_mode)\n        return self._theme\n',
     '        from hud_style import HUD_THEME, apply_palette\n'
     '        self._theme = apply_palette(current_cluster_theme(self.theme_mode), current_cluster_theme("dark"), HUD_THEME)\n'
     '        return self._theme\n'),
    ("        requested_screen_mode = getattr(self, \"screen_mode\", CLUSTER_SCREEN_MODE_DEFAULT)\n",
     "        requested_screen_mode = getattr(self, \"screen_mode\", CLUSTER_SCREEN_MODE_DEFAULT)\n        from hud_style import HUD_PANEL, choose_panel\n        requested_screen_mode = choose_panel(HUD_PANEL, requested_screen_mode, CLUSTER_SCREEN_MODE_DEFAULT,\n                                            CLUSTER_SCREEN_MODE_DEBUG_SYSTEM, CLUSTER_SCREEN_MODE_MAP_CARD,\n                                            getattr(state, \"navi_live\", None), time.monotonic())\n"),
    ("                self._draw_mode7_map_card(state)\n",
     "                from hud_style import HUD_PANEL, sanitized_navigation\n                self._draw_mode7_map_card(sanitized_navigation(state, time.monotonic()) if HUD_PANEL != \"legacy\" else state)\n                self._draw_mac_panel_transition(screen_mode)\n"),
    ("        health_w = panel_x + panel_w - 16.0 - health_x\n\n        self._rounded_rect(panel_x, panel_y, panel_w, panel_h, 12.0, theme.panel_bg, theme.faint, 1.5)\n",
     "        health_w = panel_x + panel_w - 16.0 - health_x\n\n        from hud_style import HUD_THEME, frame_style\n        radius, border, outline = frame_style(HUD_THEME, 12.0, 1.5, theme.faint)\n        self._rounded_rect(panel_x, panel_y, panel_w, panel_h, radius, theme.panel_bg, outline, border)\n"),
    ("        self._rounded_rect(x, 12.0, width, DESIGN_HEIGHT - 30.0, 14.0,\n                           theme.panel_bg, theme.faint, 2.0)\n",
     "        from hud_style import HUD_THEME, frame_style\n        radius, border, outline = frame_style(HUD_THEME, 14.0, 2.0, theme.faint)\n        self._rounded_rect(x, 12.0, width, DESIGN_HEIGHT - 30.0, radius,\n                           theme.panel_bg, outline, border)\n"),
    ("        self._draw_speed_panel_bg()\n        self._draw_text_with_stroke(\n            speed_text,\n",
     "        from hud_style import HUD_THEME, speed_scale\n        speed_font_size *= speed_scale(HUD_THEME)\n        self._draw_speed_panel_bg()\n        self._draw_text_with_stroke(\n            speed_text,\n"),
    ("        texture = self._speed_bg_texture\n        if texture is None:\n",
     "        from hud_style import HUD_THEME, frame_style\n        if HUD_THEME != \"original\":\n            theme = self._current_theme()\n            radius, border, outline = frame_style(HUD_THEME, 12., 1., theme.faint)\n            self._rounded_rect(SPEED_PANEL_X, SPEED_PANEL_Y, SPEED_PANEL_W, SPEED_PANEL_H,\n                               radius, theme.panel_bg, outline, border)\n            return\n        texture = self._speed_bg_texture\n        if texture is None:\n"),
    ("            self._draw_text(self._format_navi_distance(distance), camera_x + 124.0, center.y,\n                            31.0, theme.text, anchor=\"center\")\n",
     "            from hud_style import HUD_THEME\n            if HUD_THEME == \"original\":\n                self._draw_text(self._format_navi_distance(distance), camera_x + 124.0, center.y,\n                                31.0, theme.text, anchor=\"center\")\n            else:\n                speed = navi.speed\n                section = bool(speed is not None and speed.section_active and speed.section_speed_limit_kph == limit\n                               and speed.section_remaining_distance_m == distance)\n                label = (\"區間測速\" if section else \"測速提醒\") if self.language == CLUSTER_LANGUAGE_ZH_TW else (\"SECTION\" if section else \"SPEED CAMERA\")\n                self._draw_text(label, camera_x + 124.0, camera_y + 18.0, 16.0, AMBER, anchor=\"center\")\n                self._draw_text(self._format_navi_distance(distance), camera_x + 124.0, camera_y + 48.0,\n                                28.0, AMBER, anchor=\"center\")\n"),
    ("    def _draw_system_dashboard_panel(self, state: ClusterUiState) -> None:\n",
     "    def _draw_mac_panel_transition(self, mode: int) -> None:\n        from hud_style import HUD_THEME, HUD_PANEL, FRAMES, transition\n        if HUD_THEME not in FRAMES or HUD_PANEL == \"legacy\":\n            return\n        self._mac_panel_transition, phase = transition(\n            getattr(self, \"_mac_panel_transition\", None), mode, time.monotonic())\n        if phase <= 0.0:\n            return\n        x = self._information_panel_x(NAVI_LIVE_PANEL_X) + 22.0\n        y = NAVI_LIVE_PANEL_Y + 4.0\n        accent = FRAMES[HUD_THEME][2]\n        # Keep every value readable; only animate a short accent along the top edge.\n        rl.draw_line_ex(rl.Vector2(x, y),\n                        rl.Vector2(x + (NAVI_LIVE_PANEL_W - 44.0)*phase, y),\n                        2.0, rl_color(accent, int(180*phase)))\n\n    def _draw_system_dashboard_panel(self, state: ClusterUiState) -> None:\n"),
    ("                self._draw_system_dashboard_panel(state)\n",
     "                self._draw_system_dashboard_panel(state)\n                self._draw_mac_panel_transition(screen_mode)\n"),
    (LOOP, MODEL_LOOP),
    ("LEAD_ONE_DISTANCE_FONT_SIZE = 24\n", "LEAD_ONE_DISTANCE_FONT_SIZE = 28\n"),
    ("LEAD_ONE_SPEED_FONT_SIZE = 22\n", "LEAD_ONE_SPEED_FONT_SIZE = 26\n"),
    ("            lead = replace(lead, lines=tuple(",
     "            lead = replace(lead, color=(255, 94, 94), lines=tuple("),
    ('    def _draw_vehicle(self, vehicle: VehicleBox) -> None:\n',
     '    def _draw_vehicle(self, vehicle: VehicleBox) -> None:\n'
     '        from mac_vision_overlay import native_road_vehicle, draw_native_car\n'
     '        if native_road_vehicle(vehicle):\n'
     '            draw_native_car(self, vehicle, Vec3)\n'
     '            return\n'),
    ('        self._profile_add("hud.git_status", profile_stage)\n',
     '        self._profile_add("hud.git_status", profile_stage)\n'
     '        from mac_vision_overlay import draw_detection_notice\n'
     '        draw_detection_notice(offset_x)\n'),
    (ARROWS, '        from hud_style import SHOW_ARROWS\n'
     '        if not SHOW_ARROWS:\n            return\n' + ARROWS),
    (LIMIT, '        from hud_style import SHOW_LIMIT\n'
     '        if SHOW_LIMIT and (state.speed_limit_kph is not None or state.navi_debug is not None):\n'),
    (OLD_LAMPS, NEW_LAMPS),
    *ICON_HOOKS,
    *CAMERA_HOOKS,
)

# Layout hooks are a second reversible layer on top of the existing appearance hooks.
LAYOUT_HOOKS = (
    ("    def _draw_speed_panel_bg(self) -> None:\n",
     "    def _draw_mac_speed_shell(self, choice: str) -> None:\n        from hud_style import FRAMES\n        theme = self._current_theme()\n        x,y,w,h = SPEED_PANEL_X,SPEED_PANEL_Y,SPEED_PANEL_W,SPEED_PANEL_H\n        radius,border,accent,_ = FRAMES[choice]\n        def line(ax,ay,bx,by,thick=1.5,alpha=210):\n            rl.draw_line_ex(rl.Vector2(x+w*ax,y+h*ay),rl.Vector2(x+w*bx,y+h*by),\n                            thick,rl_color(accent,alpha))\n        if choice == \"minimal\":\n            # No bounding card: one fine divider, no visual clutter.\n            line(.58,.14,.58,.87,1.,130)\n            return\n        if choice == \"bmw\":\n            # Angular performance frame, with generous negative space around the text.\n            self._rounded_rect(x,y,w,h,4.,theme.panel_bg,None,0.)\n            for ax,ay,bx,by in ((0,.25,.08,.04),(.08,.04,.48,.04),(0,.25,0,.73),(0,.73,.08,.96),(.08,.96,.55,.96),(.99,.25,.93,.04),(.99,.25,.99,.78)):\n                line(ax,ay,bx,by,3.)\n            line(.06,.22,.12,.07,6.,105)\n        elif choice == \"ar\":\n            self._rounded_rect(x,y,w,h,10.,theme.panel_bg,None,0.)\n            for a in ((0,0,.25,0),(0,0,0,.28),(1,0,.75,0),(1,0,1,.28),(0,1,.25,1),(0,1,0,.72),(1,1,.75,1),(1,1,1,.72)):\n                line(*a,2.5)\n            line(.02,.96,.56,.96,6.,55)\n        elif choice == \"tesla\":\n            self._rounded_rect(x,y,w*.57,h,18.,theme.panel_bg,None,0.)\n            self._rounded_rect(x+w*.61,y,w*.39,h,18.,theme.gauge_bg,theme.faint,1.)\n        elif choice == \"hyundai\":\n            self._rounded_rect(x,y,w,h,24.,theme.panel_bg,None,0.)\n            for i in range(3):\n                yy=.04+i*.035\n                line(.02,yy+.12,.14,yy,2.,120-i*30)\n                line(.14,yy,.96,yy,2.,120-i*30)\n            line(.03,.97,.97,.97,2.,125)\n        else:\n            self._rounded_rect(x,y,w,h,radius,theme.panel_bg,accent,border)\n            line(.59,.13,.59,.85,1.,100)\n\n    def _draw_speed_panel_bg(self) -> None:\n"),
    ("            radius, border, outline = frame_style(HUD_THEME, 12., 1., theme.faint)\n            self._rounded_rect(SPEED_PANEL_X, SPEED_PANEL_Y, SPEED_PANEL_W, SPEED_PANEL_H,\n                               radius, theme.panel_bg, outline, border)\n            return\n",
     "            self._draw_mac_speed_shell(HUD_THEME)\n            return\n"),
    ("        from hud_style import HUD_THEME, speed_scale\n        speed_font_size *= speed_scale(HUD_THEME)\n",
     "        from hud_style import HUD_THEME, speed_positions\n        speed_x, speed_y, cruise_x, cruise_y, scale = speed_positions(HUD_THEME, SPEED_PANEL_X, SPEED_PANEL_Y, SPEED_PANEL_W, SPEED_PANEL_H, (SPEED_VALUE_CENTER_X,SPEED_VALUE_CENTER_Y,CRUISE_SET_SPEED_CENTER_X,CRUISE_SPEED_CENTER_Y))\n        speed_font_size *= scale\n"),
    ("            speed_text,\n            SPEED_VALUE_CENTER_X,\n            SPEED_VALUE_CENTER_Y,\n            speed_font_size,\n",
     "            speed_text,\n            speed_x,\n            speed_y,\n            speed_font_size,\n"),
    ("            cruise_text,\n            CRUISE_SET_SPEED_CENTER_X,\n            CRUISE_SPEED_CENTER_Y,\n            CRUISE_SET_SPEED_FONT_SIZE,\n",
     "            cruise_text,\n            cruise_x,\n            cruise_y,\n            CRUISE_SET_SPEED_FONT_SIZE,\n"),
    ("        radius, border, outline = frame_style(HUD_THEME, 12.0, 1.5, theme.faint)\n        self._rounded_rect(panel_x, panel_y, panel_w, panel_h, radius, theme.panel_bg, outline, border)\n",
     "        radius, border, outline = frame_style(HUD_THEME, 12.0, 1.5, theme.faint)\n        from hud_style import monitor_columns\n        if HUD_THEME != \"original\":\n            detail_x, detail_w, health_x, health_w = monitor_columns(HUD_THEME, panel_x, panel_w)\n        self._rounded_rect(panel_x, panel_y, panel_w, panel_h, radius, theme.panel_bg, outline, border)\n"),
    ("        map_rect = rl.Rectangle(x + 16.0, 94.0, width - 32.0, DESIGN_HEIGHT - 132.0)\n        title = self._draw_navigation_map_content(state.navi_live, state.navi_dashboard, map_rect)\n        self._draw_text(title, x + 20.0, 22.0, 18.0, BLUE_SOFT)\n",
     "        from hud_style import map_layout\n        layout = map_layout(HUD_THEME, x, width, DESIGN_HEIGHT)\n        map_rect = rl.Rectangle(*layout[\"rect\"])\n        title = self._draw_navigation_map_content(state.navi_live, state.navi_dashboard, map_rect)\n        self._draw_text(title, *layout[\"title\"], 18.0, BLUE_SOFT)\n"),
    ("            self._draw_text(self._ellipsize_text(wording, 24.0, width - 240.0),\n                            x + 20.0, 51.0, 24.0, theme.text)\n            self._draw_text(self._format_navi_distance(guidance.distance_m),\n                            x + width - 22.0, 58.0, 30.0, theme.text, anchor=\"right\")\n",
     "            self._draw_text(self._ellipsize_text(wording, 24.0, layout[\"text_w\"]),\n                            *layout[\"text\"], 24.0, theme.text)\n            self._draw_text(self._format_navi_distance(guidance.distance_m),\n                            *layout[\"distance\"], layout[\"dist_size\"], theme.text, anchor=layout[\"dist_anchor\"])\n"),
)

ART_HOOKS = (
    ("    def _render_world(self, state: ClusterUiState, signal_lights: tuple[bool, bool] | None = None) -> None:\n",
     "    def _draw_mac_scene_art(self, state: ClusterUiState) -> None:\n        from hud_style import HUD_THEME, scene_art\n        art = scene_art(HUD_THEME)\n        if art is None or cluster_camera_view_is_road_camera(state.camera_view_mode):\n            return\n        top, bottom, accent = art\n        w,h = self.width,self.height\n        # A stylized non-spatial backdrop, not a camera image or perceived geometry.\n        rl.draw_rectangle_gradient_v(0,0,w,h,rl_color(top),rl_color(bottom))\n        if HUD_THEME == \"minimal\":\n            return\n        def line(ax,ay,bx,by,thickness,alpha,rgb=accent):\n            rl.draw_line_ex(rl.Vector2(w*ax,h*ay),rl.Vector2(w*bx,h*by),\n                            thickness,rl_color(rgb,alpha))\n        if HUD_THEME == \"ar\":\n            for j in range(5):\n                t = j*.018\n                line(0,.08+t,.16,.08+t,1.,65-j*7)\n                line(.84,.08+t,1,.08+t,1.,65-j*7)\n            line(0,.99,1,.99,3.,155)\n            line(0,.96,.14,.96,5.,68)\n            line(.86,.96,1,.96,5.,68)\n        elif HUD_THEME == \"bmw\":\n            for j in range(4):\n                d=j*.011\n                line(.004+d,.94,.048+d,.50,7.,125-j*23)\n                line(.048+d,.50,.004+d,.06,7.,125-j*23)\n            line(.004,.96,.18,.96,3.,170,(246,149,48))\n            line(.84,.96,.998,.96,3.,170,(246,149,48))\n        elif HUD_THEME == \"hyundai\":\n            # Sample smooth bezel curves; no road or hazard semantics.\n            for k in range(3):\n                for j in range(24):\n                    a=j/24.; b=(j+1)/24.\n                    line(.20*a,.02+.23*(1-a)**2+k*.012,\n                         .20*b,.02+.23*(1-b)**2+k*.012,2.,155-k*40)\n                    line(1-.20*a,.98-.23*(1-a)**2-k*.012,\n                         1-.20*b,.98-.23*(1-b)**2-k*.012,2.,155-k*40)\n        elif HUD_THEME == \"oem\":\n            line(.012,.18,.012,.82,2.,130)\n            line(.012,.82,.075,.94,2.,100)\n        elif HUD_THEME == \"tesla\":\n            line(.004,.985,.996,.985,1.,70)\n\n    def _mac_road_material(self, scene: ClusterScene, state: ClusterUiState, theme: ClusterTheme) -> ClusterScene:\n        from hud_style import HUD_THEME\n        if HUD_THEME == \"original\" or cluster_camera_view_is_road_camera(state.camera_view_mode) or state.surround_view_active:\n            return scene\n        # Only shade the span of BOTH existing model road edges, without extrapolation.\n        from cluster_scene import strip_between_model_lines, longitudinal_render_distance_scale, DRIVE_VIEW_ROAD_START_M, ROAD_FAR_M\n        left,right=state.left_road_edge_points,state.right_road_edge_points\n        if len(left)<2 or len(right)<2 or min(state.left_road_edge_confidence,state.right_road_edge_confidence)<.5:\n            return scene\n        if any(not math.isfinite(p.forward_m) or not math.isfinite(p.lateral_m) for p in (*left,*right)):\n            return scene\n        if any(a.forward_m>=b.forward_m for points in (left,right) for a,b in zip(points,points[1:])):\n            return scene\n        rgb=theme.road\n        alpha=160 if HUD_THEME==\"ar\" else 230 if HUD_THEME!=\"minimal\" else 90\n        floor=strip_between_model_lines(left,right,state.left_road_edge_lateral_shift_m,\n            state.right_road_edge_lateral_shift_m,DRIVE_VIEW_ROAD_START_M,ROAD_FAR_M,48,\n            (*rgb,alpha),-.035,longitudinal_scale=longitudinal_render_distance_scale(state),\n            extend_before_model=False)\n        if floor is None:\n            return scene\n        return replace(scene,road_surface=floor)\n\n    def _draw_mac_route_card(self, state: ClusterUiState, choice: str) -> None:\n        from hud_style import FRAMES\n        theme=self._current_theme()\n        radius,border,accent,_=FRAMES[choice]\n        # Keep the same native information-panel footprint; a floating inset card\n        # leaves negative space around the artwork and all original alert positions.\n        px=self._information_panel_x(NAVI_LIVE_PANEL_X)\n        x=px+40.; y=36.; w=NAVI_LIVE_PANEL_W-80.; h=DESIGN_HEIGHT-72.\n        navi=state.navi_live\n        if navi is not None and navi.status is not None and navi.status.off_route:\n            navi=None\n        g=navi.current if navi is not None else None\n        route=navi.route if navi is not None else None\n        self._rounded_rect(x,y,w,h, radius+5.,theme.panel_bg,accent,border)\n        rl.draw_line_ex(rl.Vector2(x+20.,y+98.),rl.Vector2(x+w-20.,y+98.),1.,rl_color(accent,120))\n        if g is not None:\n            self._draw_navi_turn_icon(g.turn_type,x+52.,y+49.,68.)\n            wording=self._readable_navi_text(g.main_text,g.road_name,g.near_direction)\n            self._draw_text(self._format_navi_distance(g.distance_m),x+105.,y+33.,42.,theme.text)\n            self._draw_text(self._ellipsize_text(wording,24.,w-125.),x+105.,y+76.,24.,theme.text)\n        else:\n            self._draw_text(\"NAVIGATION\",x+24.,y+36.,26.,theme.text)\n        map_rect=rl.Rectangle(x+20.,y+111.,w-40.,h-162.)\n        self._draw_navigation_map_content(navi,state.navi_dashboard,map_rect)\n        if route is not None:\n            text=self._format_navi_distance(route.remaining_distance_m)\n            if route.remaining_time_s>0:\n                text+=f\"  /  {max(1,round(route.remaining_time_s/60.))} min\"\n            self._draw_text(text,x+24.,y+h-24.,23.,theme.text)\n        if choice==\"bmw\":\n            rl.draw_line_ex(rl.Vector2(x+3.,y+h-6.),rl.Vector2(x+w*.33,y+h-6.),3.,rl_color((246,149,48)))\n        elif choice==\"ar\":\n            rl.draw_line_ex(rl.Vector2(x+3.,y+12.),rl.Vector2(x+3.,y+h*.44),4.,rl_color(accent,110))\n\n    def _render_world(self, state: ClusterUiState, signal_lights: tuple[bool, bool] | None = None) -> None:\n"),
    ("        self._profile_add(\"render_world.clear_background\", profile_stage)\n        if cluster_camera_view_is_road_camera(state.camera_view_mode):\n            self._camera_overlay_wide = self._select_camera_overlay_stream(state)\n",
     "        self._profile_add(\"render_world.clear_background\", profile_stage)\n        self._draw_mac_scene_art(state)\n        if cluster_camera_view_is_road_camera(state.camera_view_mode):\n            self._camera_overlay_wide = self._select_camera_overlay_stream(state)\n"),
    ("        self._scene_cache_key = cache_key\n        self._scene_cache = scene\n",
     "        scene = self._mac_road_material(scene, state, theme)\n        self._scene_cache_key = cache_key\n        self._scene_cache = scene\n"),
    ("            for strip in scene.highlight_lanes:\n                self._draw_strip(strip)\n",
     "            self._draw_strip(scene.road_surface)\n            for strip in scene.highlight_lanes:\n                self._draw_strip(strip)\n"),
    ("    def _draw_mode7_map_card(self, state: ClusterUiState) -> None:\n        theme = self._current_theme()\n",
     "    def _draw_mode7_map_card(self, state: ClusterUiState) -> None:\n        from hud_style import HUD_THEME\n        if HUD_THEME in (\"ar\",\"oem\",\"tesla\",\"bmw\",\"hyundai\"):\n            self._draw_mac_route_card(state, HUD_THEME)\n            return\n        theme = self._current_theme()\n"),
)

FINISH_HOOKS = (
    ("    def _mac_road_material(self, scene: ClusterScene, state: ClusterUiState, theme: ClusterTheme) -> ClusterScene:\n",
     "    def _draw_mac_road_material(self, strip: MeshStrip) -> None:\n        from hud_style import road_fade_ranges\n        # Preserve original points and make the ends of the shaded span less abrupt.\n        n=min(len(strip.left),len(strip.right))\n        for a,b,alpha in road_fade_ranges(n):\n            self._draw_strip(replace(strip,left=strip.left[a:b],right=strip.right[a:b],\n                                     color=(*strip.color[:3],round(strip.color[3]*alpha))))\n\n    def _mac_road_material(self, scene: ClusterScene, state: ClusterUiState, theme: ClusterTheme) -> ClusterScene:\n"),
    ("            self._draw_strip(scene.road_surface)\n            for strip in scene.highlight_lanes:\n",
     "            self._draw_mac_road_material(scene.road_surface)\n            for strip in scene.highlight_lanes:\n"),
    ("        x=px+40.; y=36.; w=NAVI_LIVE_PANEL_W-80.; h=DESIGN_HEIGHT-72.\n",
     "        from hud_style import compact_route_box\n        x,y,w,h=compact_route_box(choice,px,NAVI_LIVE_PANEL_W,DESIGN_HEIGHT)\n"),
    ("        self._rounded_rect(x,y,w,h, radius+5.,theme.panel_bg,accent,border)\n        rl.draw_line_ex(rl.Vector2(x+20.,y+98.),rl.Vector2(x+w-20.,y+98.),1.,rl_color(accent,120))\n",
     "        if choice == \"minimal\":\n            rl.draw_line_ex(rl.Vector2(x,y),rl.Vector2(x,y+h),1.5,rl_color(accent,150))\n        else:\n            self._rounded_rect(x,y,w,h,radius+5.,(*theme.panel_bg[:3],230),accent,border)\n        rl.draw_line_ex(rl.Vector2(x+20.,y+98.),rl.Vector2(x+w-20.,y+98.),1.,rl_color(accent,120))\n"),
    ("        if HUD_THEME in (\"ar\",\"oem\",\"tesla\",\"bmw\",\"hyundai\"):\n            self._draw_mac_route_card(state, HUD_THEME)\n",
     "        if HUD_THEME in (\"ar\",\"oem\",\"minimal\",\"tesla\",\"bmw\",\"hyundai\"):\n            self._draw_mac_route_card(state, HUD_THEME)\n"),
    ("        self._draw_driving_mode_indicator(state)\n        self._draw_model_traffic_state(state.traffic_state)\n",
     "        if HUD_THEME != \"original\":\n            self._draw_text(\"km/h\" if self.is_metric else \"mph\", speed_x,\n                            SPEED_PANEL_Y+SPEED_PANEL_H+11.,16.,theme.text,anchor=\"center\")\n        self._draw_driving_mode_indicator(state)\n        self._draw_model_traffic_state(state.traffic_state)\n"),
    ("    def _font_candidates(self) -> list[Path]:\n        return [\n",
     "    def _font_candidates(self) -> list[Path]:\n        # Prefer an installed CJK-capable face in Traditional Chinese mode.\n        # Do not package or redistribute system fonts.\n        cjk = [\n            Path(\"/System/Library/Fonts/PingFang.ttc\"),\n            Path(\"/System/Library/Fonts/Supplemental/Songti.ttc\"),\n            Path(\"/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc\"),\n            Path(\"/Library/Fonts/NotoSansCJKtc-Regular.otf\"),\n            Path.home() / \"Library/Fonts/NotoSansCJKtc-Regular.otf\",\n        ] if self.language == CLUSTER_LANGUAGE_ZH_TW else []\n        return cjk + [\n"),
)

SCENE_FINISH_HOOKS = (
    ("        rl.draw_rectangle_gradient_v(0,0,w,h,rl_color(top),rl_color(bottom))\n",
     "        from hud_style import ambient_color\n        # A continuous tiled vertex gradient, across the full physical panel.\n        # The viewport is flushed before the 3D scene is shifted.\n        cols,rows=8,6\n        for j in range(rows):\n            y0,y1=j/rows,(j+1)/rows\n            for i in range(cols):\n                x0,x1=i/cols,(i+1)/cols\n                rl.draw_rectangle_gradient_ex(rl.Rectangle(w*x0,h*y0,w*(x1-x0),h*(y1-y0)),\n                    rl_color(ambient_color(HUD_THEME,x0,y0)),rl_color(ambient_color(HUD_THEME,x0,y1)),\n                    rl_color(ambient_color(HUD_THEME,x1,y1)),rl_color(ambient_color(HUD_THEME,x1,y0)))\n"),
    ("        self._draw_mac_scene_art(state)\n        if cluster_camera_view_is_road_camera(state.camera_view_mode):\n",
     "        self._draw_mac_scene_art(state)\n        from hud_style import HUD_THEME\n        if HUD_THEME != \"original\":\n            # Raylib batches 2D draws; flush before changing the viewport.\n            rl.rl_draw_render_batch_active()\n        if cluster_camera_view_is_road_camera(state.camera_view_mode):\n"),
    ("            self._draw_mac_road_material(scene.road_surface)\n            for strip in scene.highlight_lanes:\n",
     "            self._draw_mac_smooth_surface(scene.road_surface)\n            for strip in scene.highlight_lanes:\n"),
    ("    def _draw_mac_road_material(self, strip: MeshStrip) -> None:\n",
     "    def _draw_mac_smooth_surface(self, strip: MeshStrip) -> None:\n        from hud_style import surface_vertex_color\n        n=min(len(strip.left),len(strip.right))\n        if n<2:\n            return\n        # The vertices are the observed surface mesh plus its interior midpoint;\n        # no new extent, lane, curb or obstacle is introduced.\n        def vertex(p,i,edge):\n            rl.rl_color4ub(*surface_vertex_color(strip.color[:3],strip.color[3],i/(n-1),edge))\n            rl.rl_vertex3f(p.x+strip.x_offset_m,p.y,p.z)\n        def center(a,b):\n            return Vec3((a.x+b.x)*.5,(a.y+b.y)*.5,(a.z+b.z)*.5)\n        rl.rl_disable_backface_culling()\n        try:\n            rl.rl_begin(0x0004)\n            try:\n                for i in range(n-1):\n                    a,b=strip.left[i],strip.right[i]\n                    c,d=strip.left[i+1],strip.right[i+1]\n                    m,k=center(a,b),center(c,d)\n                    for p,j,e in ((a,i,True),(m,i,False),(k,i+1,False),\n                                  (a,i,True),(k,i+1,False),(c,i+1,True),\n                                  (m,i,False),(b,i,True),(d,i+1,True),\n                                  (m,i,False),(d,i+1,True),(k,i+1,False)):\n                        vertex(p,j,e)\n            finally:\n                rl.rl_end()\n        finally:\n            rl.rl_enable_backface_culling()\n\n    def _draw_mac_road_material(self, strip: MeshStrip) -> None:\n"),
    ("        if screen_mode in (\n            CLUSTER_SCREEN_MODE_MAP_CARD,\n            CLUSTER_SCREEN_MODE_DEBUG,\n",
     "        from hud_style import HUD_THEME, scene_center_shift\n        if screen_mode == CLUSTER_SCREEN_MODE_MAP_CARD and HUD_THEME != \"original\":\n            return scene_center_shift(HUD_THEME,NAVI_WORLD_VIEW_SHIFT_X,True,\n                                      self._panel_swap_active(),state.surround_view_active)*self.width/DESIGN_WIDTH\n        if screen_mode in (\n            CLUSTER_SCREEN_MODE_MAP_CARD,\n            CLUSTER_SCREEN_MODE_DEBUG,\n"),
    ("        side_gauge_offset_x = self._side_gauge_offset_design_x(screen_mode)\n        rl.rl_push_matrix()\n",
     "        side_gauge_offset_x = self._side_gauge_offset_design_x(screen_mode)\n        from hud_style import HUD_THEME\n        if (HUD_THEME != \"original\" and screen_mode == CLUSTER_SCREEN_MODE_MAP_CARD\n                and not self._panel_swap_active() and not state.surround_view_active\n                and not cluster_camera_view_is_road_camera(state.camera_view_mode)):\n            # Keep native gauges outside the recentered world rather than hiding them.\n            tpms_offset_x += 230.\n            side_gauge_offset_x += 230.\n        rl.rl_push_matrix()\n"),
)

THEME_COMPONENT_HOOKS = (
    ("    def _draw_mac_smooth_surface(self, strip: MeshStrip) -> None:\n",
     "    def _draw_mac_theme_surface(self, strip: MeshStrip) -> None:\n        from hud_style import HUD_THEME,road_material_spec,material_vertex\n        spec=road_material_spec(HUD_THEME)\n        n=min(len(strip.left),len(strip.right))\n        if spec is None or n<2:\n            return\n        kind,bands,_=spec\n        if kind==\"void\":\n            return\n        def point(i,u):\n            a,b=strip.left[i],strip.right[i]\n            return Vec3(a.x+(b.x-a.x)*u+strip.x_offset_m,\n                        a.y+(b.y-a.y)*u,a.z+(b.z-a.z)*u)\n        def vertex(i,u):\n            p=point(i,u)\n            rl.rl_color4ub(*material_vertex(HUD_THEME,strip.color[:3],strip.color[3],i/(n-1),u))\n            rl.rl_vertex3f(p.x,p.y,p.z)\n        rl.rl_disable_backface_culling()\n        try:\n            rl.rl_begin(0x0004)\n            try:\n                for i in range(n-1):\n                    for a,b in zip(bands,bands[1:]):\n                        for j,u in ((i,a),(i,b),(i+1,b),(i,a),(i+1,b),(i+1,a)):\n                            vertex(j,u)\n            finally:\n                rl.rl_end()\n            # AR mesh material: faint short cross strokes inside the known\n            # surface only. No vertical obstacles, extra lane lines or path arrows.\n            if kind==\"mesh\":\n                rl.rl_begin(0x0001)\n                try:\n                    for i in range(3,n-3,4):\n                        alpha=round(30*min(1.,i/8.,(n-1-i)/8.))\n                        for a,b in ((.14,.21),(.43,.57),(.79,.86)):\n                            rl.rl_color4ub(61,190,209,alpha)\n                            for u in (a,b):\n                                p=point(i,u)\n                                rl.rl_vertex3f(p.x,p.y,p.z+.002)\n                finally:\n                    rl.rl_end()\n        finally:\n            rl.rl_enable_backface_culling()\n\n    def _draw_mac_card_shell(self, choice,x,y,w,h,theme,accent,radius,border) -> None:\n        from hud_style import card_spec\n        kind,_,_,header=card_spec(choice)\n        def line(a,b,c,d,weight=1.5,alpha=170,rgb=accent):\n            rl.draw_line_ex(rl.Vector2(x+a,y+b),rl.Vector2(x+c,y+d),\n                            weight,rl_color(rgb,alpha))\n        if kind==\"divider\":\n            line(0,0,0,h,1.5,145)\n            line(16,header,w-18,header,1.,95)\n        elif kind==\"corners\":\n            self._rounded_rect(x,y,w,h,10.,(*theme.panel_bg[:3],176),None,0.)\n            for a,b,c,d in ((0,0,54,0),(0,0,0,34),(w,0,w-54,0),(w,0,w,34),\n                            (0,h,54,h),(0,h,0,h-34),(w,h,w-54,h),(w,h,w,h-34)):\n                line(a,b,c,d,3.,210)\n            line(20,header,w-20,header,1.5,130)\n        elif kind==\"angular\":\n            self._rounded_rect(x,y,w,h,3.,(*theme.panel_bg[:3],220),None,0.)\n            line(0,h-18,0,34,4.,195)\n            line(0,34,30,0,4.,220)\n            line(30,0,w,0,2.,150)\n            line(0,h-18,20,h,4.,230,(246,149,48))\n            line(20,h,w*.58,h,4.,230,(246,149,48))\n            line(20,header,w-20,header,1.,130)\n        elif kind==\"split\":\n            self._rounded_rect(x,y,w,header+2.,24.,(*theme.panel_bg[:3],242),None,0.)\n            self._rounded_rect(x,y+header+8.,w,h-header-8.,22.,(*theme.panel_bg[:3],230),theme.faint,1.)\n        elif kind==\"capsule\":\n            self._rounded_rect(x,y,w,h,36.,(*theme.panel_bg[:3],206),accent,1.5)\n            line(30,header,w-30,header,1.,100)\n            line(40,4,w-40,4,3.,95)\n        else:\n            self._rounded_rect(x,y,w,h,20.,(*theme.panel_bg[:3],218),theme.faint,1.5)\n            line(20,header,w-20,header,1.,100)\n\n    def _draw_mac_smooth_surface(self, strip: MeshStrip) -> None:\n"),
    ("            self._draw_mac_smooth_surface(scene.road_surface)\n            for strip in scene.highlight_lanes:\n",
     "            self._draw_mac_theme_surface(scene.road_surface)\n            for strip in scene.highlight_lanes:\n"),
    ("        if choice == \"minimal\":\n            rl.draw_line_ex(rl.Vector2(x,y),rl.Vector2(x,y+h),1.5,rl_color(accent,150))\n        else:\n            self._rounded_rect(x,y,w,h,radius+5.,(*theme.panel_bg[:3],230),accent,border)\n        rl.draw_line_ex(rl.Vector2(x+20.,y+98.),rl.Vector2(x+w-20.,y+98.),1.,rl_color(accent,120))\n",
     "        from hud_style import card_spec\n        kind,_,_,header=card_spec(choice)\n        self._draw_mac_card_shell(choice,x,y,w,h,theme,accent,radius,border)\n"),
    ("            self._draw_navi_turn_icon(g.turn_type,x+52.,y+49.,68.)\n",
     "            self._draw_navi_turn_icon(g.turn_type,x+52.,y+header*.5,60. if kind=='divider' else 68.)\n"),
    ("            self._draw_text(self._format_navi_distance(g.distance_m),x+105.,y+33.,42.,theme.text)\n            self._draw_text(self._ellipsize_text(wording,24.,w-125.),x+105.,y+76.,24.,theme.text)\n",
     "            self._draw_text(self._format_navi_distance(g.distance_m),x+105.,y+header*.33,44. if kind=='divider' else 42.,theme.text)\n            self._draw_text(self._ellipsize_text(wording,24.,w-125.),x+105.,y+header*.78,24.,theme.text)\n"),
    ("        map_rect=rl.Rectangle(x+20.,y+111.,w-40.,h-162.)\n",
     "        map_rect=rl.Rectangle(x+20.,y+header+12.,w-40.,h-header-62.)\n"),
)

RIBBON_HOOKS = (
    ("    def _draw_mac_theme_surface(self, strip: MeshStrip) -> None:\n",
     "    def _draw_mac_ribbon(self, strip: MeshStrip, layer: str, accent: tuple) -> None:\n        from hud_style import HUD_THEME,ribbon_bands,ribbon_color\n        bands=ribbon_bands(HUD_THEME)\n        n=min(len(strip.left),len(strip.right))\n        if HUD_THEME in (\"original\",\"minimal\") or not bands or n<2 or len(strip.color)!=4:\n            self._draw_strip(strip)\n            return\n        # Subdivide the *existing* mesh in width only. Keep degenerate\n        # separators intact so native dashed markings never become solid.\n        colors={u:ribbon_color(HUD_THEME,layer,strip.color,accent,u) for u in bands}\n        def vertex(i,u):\n            a,b=strip.left[i],strip.right[i]\n            rl.rl_color4ub(*colors[u])\n            rl.rl_vertex3f(a.x+(b.x-a.x)*u+strip.x_offset_m,\n                           a.y+(b.y-a.y)*u,a.z+(b.z-a.z)*u)\n        rl.rl_disable_backface_culling()\n        try:\n            rl.rl_begin(0x0004)\n            try:\n                for i in range(n-1):\n                    # Native strip separators collapse to zero width. The\n                    # connecting segment between two collapsed rows has no area.\n                    if strip.left[i]==strip.right[i] and strip.left[i+1]==strip.right[i+1]:\n                        continue\n                    for a,b in zip(bands,bands[1:]):\n                        for j,u in ((i,a),(i,b),(i+1,b),(i,a),(i+1,b),(i+1,a)):\n                            vertex(j,u)\n            finally:\n                rl.rl_end()\n        finally:\n            rl.rl_enable_backface_culling()\n\n    def _draw_mac_theme_surface(self, strip: MeshStrip) -> None:\n"),
    ("            for strip in scene.lane_markings:\n                self._draw_strip(strip)\n            self._profile_add(\"draw_scene.lane_markings\", profile_stage)\n            profile_stage = self._profile_start()\n            for strip in scene.planned_path:\n                self._draw_strip(strip)\n",
     "            from hud_style import HUD_THEME, FRAMES\n            ribbon_theme = self._current_theme()\n            ribbon_active = HUD_THEME in FRAMES and HUD_THEME != \"minimal\" and not state.surround_view_active\n            visible_lanes = tuple(lane for lane in state.lanes if lane.visible)\n            decorate_lanes = ribbon_active and bool(visible_lanes) and all(len(lane.model_points)>=2 for lane in visible_lanes)\n            for strip in scene.lane_markings:\n                if decorate_lanes and strip.color == ribbon_theme.lane_marking_border:\n                    self._draw_mac_ribbon(strip,\"backing\",FRAMES[HUD_THEME][2])\n                else:\n                    self._draw_strip(strip)\n            self._profile_add(\"draw_scene.lane_markings\", profile_stage)\n            profile_stage = self._profile_start()\n            decorate_path = ribbon_active and len(state.model_path)>=2\n            for strip in scene.planned_path:\n                if decorate_path and strip.color == ribbon_theme.path_shadow:\n                    self._draw_mac_ribbon(strip,\"backing\",ribbon_theme.path_body[:3])\n                elif decorate_path and strip.color == ribbon_theme.path_body:\n                    self._draw_mac_ribbon(strip,\"body\",ribbon_theme.path_body[:3])\n                else:\n                    self._draw_strip(strip)\n"),
)

REFERENCE_HOOKS = (
    ("    def _draw_mac_ribbon(self, strip: MeshStrip, layer: str, accent: tuple) -> None:\n",
     "    def _mac_reference_layout(self,state) -> bool:\n        from hud_style import reference_scene,HUD_THEME\n        return (reference_scene(HUD_THEME) is not None and state.camera_view_mode==0\n                and not state.surround_view_active\n                and self._effective_screen_mode(state) in\n                (CLUSTER_SCREEN_MODE_MAP_CARD,CLUSTER_SCREEN_MODE_DEBUG_SYSTEM)\n                and not self._panel_swap_active())\n\n    def _mac_reference_camera(self,scene,state):\n        from hud_style import reference_scene,HUD_THEME\n        if not self._mac_reference_layout(state):\n            return scene\n        y,z,ty,tz,fov,_=reference_scene(HUD_THEME)\n        # Use one camera for the complete scene and projected labels.\n        camera=replace(scene.camera,position=Vec3(scene.camera.position.x,y,z),\n                       target=Vec3(scene.camera.target.x,ty,tz),fovy_deg=fov)\n        return replace(scene,camera=camera)\n\n    def _draw_mac_path_art(self,strip: MeshStrip,choice: str,accent) -> None:\n        from hud_style import reference_scene,path_art_opacity\n        n=min(len(strip.left),len(strip.right))\n        if n<2:\n            return\n        width=reference_scene(choice)[-1]\n        bands=(0.,.12,.38,.62,.88,1.)\n        # Decorative ribbon centered on the existing planned-path shadow,\n        # not a sensed lane or a drivable-space estimate. No forward extension.\n        def vertex(i,u):\n            a,b=strip.left[i],strip.right[i]\n            q=.5+(u-.5)*width\n            rl.rl_color4ub(*accent[:3],path_art_opacity(choice,u,i/(n-1)))\n            rl.rl_vertex3f(a.x+(b.x-a.x)*q+strip.x_offset_m,\n                           a.y+(b.y-a.y)*q,-.012)\n        rl.rl_disable_backface_culling()\n        try:\n            rl.rl_begin(0x0004)\n            try:\n                for i in range(n-1):\n                    for a,b in zip(bands,bands[1:]):\n                        for j,u in ((i,a),(i,b),(i+1,b),(i,a),(i+1,b),(i+1,a)):\n                            vertex(j,u)\n            finally:\n                rl.rl_end()\n        finally:\n            rl.rl_enable_backface_culling()\n\n    def _draw_mac_reference_speed_shell(self,choice) -> None:\n        from hud_style import FRAMES\n        accent=FRAMES[choice][2]\n        def line(ax,ay,bx,by,thick,alpha,rgb=accent):\n            rl.draw_line_ex(rl.Vector2(ax,ay),rl.Vector2(bx,by),thick,rl_color(rgb,alpha))\n        # Open instruments in the reference, not a bottom-left rectangular box.\n        if choice==\"ar\":\n            for y in (106.,112.,366.,372.):\n                line(24,y,350,y,1.,76)\n            line(24,130,24,344,2.,122)\n        elif choice==\"oem\":\n            line(110,102,48,215,3.,180)\n            line(48,215,34,286,3.,180)\n            line(34,286,68,360,2.,90)\n        elif choice in (\"minimal\",\"tesla\"):\n            line(240,166,240,288,1.,130)\n        elif choice==\"bmw\":\n            for inset,thick,alpha in ((0,10.,180),(18,5.,115),(35,2.,75)):\n                line(86+inset,99,22+inset,232,thick,alpha)\n                line(22+inset,232,85+inset,365,thick,alpha)\n                line(85+inset,365,352,365,thick*.45,alpha,(246,149,48))\n            line(86,99,340,99,2.,95)\n        elif choice==\"hyundai\":\n            for k in range(4):\n                for i in range(20):\n                    a,b=i/20.,(i+1)/20.\n                    line(24+350*a,125-32*a**.5+k*4,\n                         24+350*b,125-32*b**.5+k*4,1.6,150-k*25)\n                    line(24+350*a,345+28*a**.5-k*4,\n                         24+350*b,345+28*b**.5-k*4,1.6,150-k*25)\n\n    def _draw_mac_reference_route(self,state,choice) -> bool:\n        from hud_style import FRAMES,reference_card\n        navi=state.navi_live\n        g=navi.current if navi is not None else None\n        # Keep a real live map if one is available; no empty placeholder map\n        # in a guidance-only session. The explicit native map layouts remain.\n        if g is None or self._navi_map_frame_present(state.navi_dashboard):\n            return False\n        theme=self._current_theme()\n        radius,border,accent,_=FRAMES[choice]\n        w,h=reference_card(choice)\n        px=self._information_panel_x(NAVI_LIVE_PANEL_X)\n        x=px+NAVI_LIVE_PANEL_W-w-22.\n        y=(DESIGN_HEIGHT-h)*.5\n        def line(ax,ay,bx,by,width=1.5,alpha=130,rgb=accent):\n            rl.draw_line_ex(rl.Vector2(x+ax,y+ay),rl.Vector2(x+bx,y+by),width,rl_color(rgb,alpha))\n        if choice==\"minimal\":\n            line(0,0,0,h,1.5,170)\n        elif choice==\"bmw\":\n            self._rounded_rect(x+18,y,w-18,h,3.,(*theme.panel_bg[:3],180),None,0.)\n            line(0,h,42,0,4.,210,(246,149,48))\n            line(42,0,w,0,2.,160)\n            line(0,h,w*.65,h,3.,180,(246,149,48))\n        elif choice==\"ar\":\n            self._rounded_rect(x,y,w,h,16.,(*theme.panel_bg[:3],186),accent,2.)\n            line(0,0,76,0,3.,225)\n        else:\n            self._rounded_rect(x,y,w,h,24. if choice==\"hyundai\" else 16.,\n                               (*theme.panel_bg[:3],222),theme.faint,1.5)\n        self._draw_navi_turn_icon(g.turn_type,x+59.,y+54.,76.)\n        self._draw_text(self._format_navi_distance(g.distance_m),x+116.,y+33.,44.,theme.text)\n        wording=self._readable_navi_text(g.main_text,g.road_name,g.near_direction)\n        road=str(g.road_name or \"\").strip()\n        if road and road not in wording:\n            wording=wording+\" \"+road\n        self._draw_text(self._ellipsize_text(wording,23.,w-142.),x+116.,y+78.,23.,theme.text)\n        line(22,108,w-22,108)\n        route=navi.route\n        if route is not None:\n            summary=self._format_navi_distance(route.remaining_distance_m)\n            if route.remaining_time_s>0:\n                summary+=f\"  /  {max(1,round(route.remaining_time_s/60.))} min\"\n            self._draw_text(summary,x+28.,y+h-25.,23.,theme.text)\n        return True\n\n    def _draw_mac_ribbon(self, strip: MeshStrip, layer: str, accent: tuple) -> None:\n"),
    ("        scene = self._mac_road_material(scene, state, theme)\n        self._scene_cache_key = cache_key\n",
     "        scene = self._mac_road_material(scene, state, theme)\n        scene = self._mac_reference_camera(scene,state)\n        self._scene_cache_key = cache_key\n"),
    ("            self._draw_mac_theme_surface(scene.road_surface)\n            for strip in scene.highlight_lanes:\n",
     "            self._draw_mac_theme_surface(scene.road_surface)\n            from hud_style import HUD_THEME\n            if self._mac_reference_layout(state) and len(state.model_path)>=2:\n                path_theme=self._current_theme()\n                for path_strip in scene.planned_path:\n                    if path_strip.color==path_theme.path_shadow:\n                        self._draw_mac_path_art(path_strip,HUD_THEME,path_theme.path_body)\n            for strip in scene.highlight_lanes:\n"),
    ("        speed_font_size *= scale\n        self._draw_speed_panel_bg()\n",
     "        speed_font_size *= scale\n        reference_layout=self._mac_reference_layout(state)\n        if reference_layout:\n            from hud_style import reference_speed\n            speed_x,speed_y,cruise_x,cruise_y,limit_x,limit_y=reference_speed(HUD_THEME)\n            speed_font_size*=1.28\n            self._draw_mac_reference_speed_shell(HUD_THEME)\n        else:\n            limit_x,limit_y=SPEED_LIMIT_SIGN_CENTER_X,SPEED_LIMIT_SIGN_CENTER_Y\n            self._draw_speed_panel_bg()\n"),
    ("        if HUD_THEME != \"original\":\n            self._draw_text(\"km/h\" if self.is_metric else \"mph\", speed_x,\n                            SPEED_PANEL_Y+SPEED_PANEL_H+11.,16.,theme.text,anchor=\"center\")\n",
     "        if HUD_THEME != \"original\":\n            self._draw_text(\"km/h\" if self.is_metric else \"mph\", speed_x,\n                            speed_y+65. if reference_layout else SPEED_PANEL_Y+SPEED_PANEL_H+11.,\n                            20. if reference_layout else 16.,theme.text,anchor=\"center\")\n            if reference_layout and self._cruise_set_visible(state):\n                self._draw_text(\"SET\",cruise_x-65.,cruise_y,24.,cruise_color,anchor=\"center\")\n"),
    ("            center = rl.Vector2(SPEED_LIMIT_SIGN_CENTER_X, SPEED_LIMIT_SIGN_CENTER_Y)\n",
     "            center = rl.Vector2(limit_x, limit_y)\n"),
    ("                SPEED_LIMIT_SIGN_CENTER_X,\n                SPEED_LIMIT_SIGN_CENTER_Y,\n                limit_font_size,\n",
     "                limit_x,\n                limit_y,\n                limit_font_size,\n"),
    ("        if HUD_THEME in (\"ar\",\"oem\",\"minimal\",\"tesla\",\"bmw\",\"hyundai\"):\n            self._draw_mac_route_card(state, HUD_THEME)\n",
     "        if HUD_THEME in (\"ar\",\"oem\",\"minimal\",\"tesla\",\"bmw\",\"hyundai\"):\n            if self._mac_reference_layout(state) and self._draw_mac_reference_route(state,HUD_THEME):\n                return\n            self._draw_mac_route_card(state, HUD_THEME)\n"),
    ("        signal_x, signal_y = 750.0 + offset, 14.0\n",
     "        signal_x, signal_y = 750.0 + offset, 14.0\n        if self._mac_reference_layout(state):\n            # Clear of the central projected lead-vehicle label.\n            signal_x,signal_y=970.+offset,12.\n            camera_x,camera_y=28.+offset,388.\n"),
)

GUIDE_ART_HOOKS = (
    ("    def _draw_mac_path_art(self,strip: MeshStrip,choice: str,accent) -> None:\n",
     "    def _draw_mac_guide_chevrons(self,strip: MeshStrip,choice: str) -> None:\n        from hud_style import guide_art,arrow_spans\n        from cluster_scene import PATH_BODY_LAYER_M\n        from bisect import bisect_right\n        n=min(len(strip.left),len(strip.right))\n        if n<2:\n            return\n        ys=tuple((a.y+b.y)*.5 for a,b in zip(strip.left[:n],strip.right[:n]))\n        if any(not math.isfinite(v) for v in ys) or any(a>=b for a,b in zip(ys,ys[1:])):\n            return\n        width,_,accent,opacity=guide_art(choice)\n        def point(y,u):\n            i=min(n-2,max(0,bisect_right(ys,y)-1))\n            t=(y-ys[i])/(ys[i+1]-ys[i])\n            q=.5+(u-.5)*width\n            a,b=strip.left[i],strip.right[i]\n            c,d=strip.left[i+1],strip.right[i+1]\n            x0=a.x+(b.x-a.x)*q\n            x1=c.x+(d.x-c.x)*q\n            # interpolate BOTH axes, following the native curve\n            y0=a.y+(b.y-a.y)*q\n            y1=c.y+(d.y-c.y)*q\n            return Vec3(x0+(x1-x0)*t+strip.x_offset_m,y0+(y1-y0)*t,PATH_BODY_LAYER_M+.009)\n        # Draw below native path metrics, follow distance marker and highlights.\n        # These repeated chevrons decorate a current model path only; they never\n        # express turn/lane-change instructions or extend beyond its endpoint.\n        rl.rl_disable_backface_culling()\n        try:\n            rl.rl_begin(0x0004)\n            try:\n                for near,far in arrow_spans(ys[0],ys[-1]):\n                    middle=near+(far-near)*.43\n                    inner=near+(far-near)*.70\n                    shape=((near,.18),(middle,.5),(near,.82),(inner,.82),(far,.5),(inner,.18))\n                    p=tuple(point(y,u) for y,u in shape)\n                    for i in (0,1,5,1,4,5,1,2,3,1,3,4):\n                        rl.rl_color4ub(*accent,round(245*opacity))\n                        rl.rl_vertex3f(p[i].x,p[i].y,p[i].z)\n            finally:\n                rl.rl_end()\n        finally:\n            rl.rl_enable_backface_culling()\n\n    def _draw_mac_path_art(self,strip: MeshStrip,choice: str,accent) -> None:\n"),
    ("        from hud_style import reference_scene,path_art_opacity\n",
     "        from hud_style import guide_art,path_art_opacity\n"),
    ("        width=reference_scene(choice)[-1]\n        bands=(0.,.12,.38,.62,.88,1.)\n",
     "        width,tint,_,_=guide_art(choice)\n        bands=(0.,.07,.19,.5,.81,.93,1.)\n"),
    ("            rl.rl_color4ub(*accent[:3],path_art_opacity(choice,u,i/(n-1)))\n",
     "            # The luminous shoulders are part of the path artwork, not lanes.\n            glow=1.-abs(2.*u-1.)\n            rim=.19<=u<=.20 or .80<=u<=.81\n            color=tuple(min(255,c+(28 if rim else 0)) for c in tint)\n            alpha=path_art_opacity(choice,u,i/(n-1))\n            rl.rl_color4ub(*color,min(255,round(alpha*(1.18 if rim else 1.05))))\n"),
    ("                        self._draw_mac_path_art(path_strip,HUD_THEME,path_theme.path_body)\n",
     "                        self._draw_mac_path_art(path_strip,HUD_THEME,path_theme.path_body)\n                        from hud_style import valid_route\n                        if valid_route(state.navi_live,time.monotonic()):\n                            self._draw_mac_guide_chevrons(path_strip,HUD_THEME)\n"),
    ("        if HUD_THEME == \"ar\":\n            for j in range(5):\n",
     "        if HUD_THEME == \"ar\":\n            from hud_style import ar_grid_segments\n            # Clearly screen-space background decoration, not buildings,\n            # barriers or projected sensor objects. Keep the center uncluttered.\n            for ax,ay,bx,by,alpha in ar_grid_segments():\n                line(ax,ay,bx,by,1.,alpha)\n            for j in range(5):\n"),
)

LOCAL_APPEARANCE_HOOKS = (
    ("    def _draw_mac_guide_chevrons(self,strip: MeshStrip,choice: str) -> None:\n",
     "    def _draw_mac_hyundai_photo(self,w,h) -> None:\n        from hud_style import PHOTO_ENABLED,PHOTO_OPACITY,PHOTO_PATH,photo_box\n        if not PHOTO_ENABLED or not PHOTO_OPACITY:\n            return\n        if not getattr(self,\"_mac_photo_attempted\",False):\n            self._mac_photo_attempted=True\n            try:\n                if PHOTO_PATH.is_file():\n                    texture=rl.load_texture(str(PHOTO_PATH))\n                    if texture.id and texture.width>0 and texture.height>0:\n                        self._mac_photo_texture=texture\n            except (OSError,ValueError,RuntimeError):\n                pass\n        tex=getattr(self,\"_mac_photo_texture\",None)\n        if tex is None:\n            return\n        box=photo_box(w,h,tex.width,tex.height)\n        if box is not None:\n            rl.draw_texture_pro(tex,rl.Rectangle(0,0,tex.width,tex.height),\n                                rl.Rectangle(*box),rl.Vector2(0,0),0.,\n                                rl_color((150,174,192),round(255*PHOTO_OPACITY/100.)))\n\n    def _draw_mac_guide_chevrons(self,strip: MeshStrip,choice: str) -> None:\n"),
    ("        from hud_style import guide_art,arrow_spans\n",
     "        from hud_style import guide_art,visible_arrow_spans\n"),
    ("                for near,far in arrow_spans(ys[0],ys[-1]):\n",
     "                for near,far in visible_arrow_spans(ys[0],ys[-1],EGO_FORWARD_M):\n"),
    ("            alpha=path_art_opacity(choice,u,i/(n-1))\n",
     "            alpha=path_art_opacity(choice,u,i/(n-1))\n            if .19<=u<=.81 and 0<i<n-1:\n                alpha=min(235,round(alpha*1.24))\n"),
    ("            self._draw_mac_theme_surface(scene.road_surface)\n            from hud_style import HUD_THEME\n            if self._mac_reference_layout(state) and len(state.model_path)>=2:\n",
     "            self._draw_mac_theme_surface(scene.road_surface)\n            from hud_style import HUD_THEME,valid_route\n            if (self._mac_reference_layout(state) and len(state.model_path)>=2\n                    and valid_route(state.navi_live,time.monotonic())):\n"),
    ("        elif HUD_THEME == \"hyundai\":\n            # Sample smooth bezel curves; no road or hazard semantics.\n",
     "        elif HUD_THEME == \"hyundai\":\n            if self._mac_reference_layout(state):\n                self._draw_mac_hyundai_photo(w,h)\n            # Sample smooth bezel curves; no road or hazard semantics.\n"),
    ("        self.release_nv12_dmabuf_output()\n        if self._capture_target is not None:\n",
     "        self.release_nv12_dmabuf_output()\n        mac_photo=getattr(self,\"_mac_photo_texture\",None)\n        if mac_photo is not None:\n            rl.unload_texture(mac_photo)\n            self._mac_photo_texture=None\n        self._mac_photo_attempted=False\n        if self._capture_target is not None:\n"),
)

WEB_APPEARANCE_HOOKS = (
    ("    def _draw_mac_hyundai_photo(self,w,h) -> None:\n",
     "    def _draw_mac_ar_vehicle_outline(self,vehicle,state) -> None:\n        from hud_style import HUD_THEME,ar_outline_allowed\n        if HUD_THEME!=\"ar\" or not self._mac_reference_layout(state) or not ar_outline_allowed(vehicle):\n            return\n        # A subtle wireframe highlight on existing car dimensions, not an\n        # independent obstacle estimate. Native warning/object paint stays.\n        w=vehicle.width_m*.5\n        l=vehicle.length_m*.5\n        if not all(math.isfinite(v) and v>0 for v in (w,l,vehicle.height_m)):\n            return\n        def point(x,y,z):\n            return rl.Vector3(vehicle.center.x+vehicle.right_x*x+vehicle.forward_x*y,\n                              vehicle.center.y+vehicle.right_y*x+vehicle.forward_y*y,z)\n        bottom=tuple(point(x,y,.045) for x,y in ((-w,-l),(w,-l),(w,l),(-w,l)))\n        top=tuple(point(x,y,vehicle.height_m+.035) for x,y in ((-w,-l),(w,-l),(w,l),(-w,l)))\n        for i in range(4):\n            j=(i+1)%4\n            rl.draw_line_3d(bottom[i],bottom[j],rl_color((60,211,232),108))\n            rl.draw_line_3d(top[i],top[j],rl_color((88,235,249),150))\n            rl.draw_line_3d(bottom[i],top[i],rl_color((60,211,232),100))\n\n    def _draw_mac_hyundai_photo(self,w,h) -> None:\n"),
    ("        requested_screen_mode = getattr(self, \"screen_mode\", CLUSTER_SCREEN_MODE_DEFAULT)\n        from hud_style import HUD_PANEL, choose_panel\n",
     "        from hud_style import refresh_remote\n        refresh_remote()\n        requested_screen_mode = getattr(self, \"screen_mode\", CLUSTER_SCREEN_MODE_DEFAULT)\n        from hud_style import HUD_PANEL, choose_panel\n"),
    ("        cache_key = (*cluster_scene_state_key(state), highlight_lane_lit, theme)\n",
     "        from hud_style import HUD_THEME,HUD_PANEL\n        cache_key = (*cluster_scene_state_key(state), highlight_lane_lit, theme,HUD_THEME,HUD_PANEL,\n                     self._effective_screen_mode(state))\n"),
    ("                self._draw_vehicle(vehicle)\n",
     "                self._draw_vehicle(vehicle)\n                self._draw_mac_ar_vehicle_outline(vehicle,state)\n"),
)

POLISH_HOOKS = (
    ("    def _font_candidates(self) -> list[Path]:\n        # Prefer an installed CJK-capable face in Traditional Chinese mode.\n        # Do not package or redistribute system fonts.\n        cjk = [\n            Path(\"/System/Library/Fonts/PingFang.ttc\"),\n            Path(\"/System/Library/Fonts/Supplemental/Songti.ttc\"),\n            Path(\"/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc\"),\n            Path(\"/Library/Fonts/NotoSansCJKtc-Regular.otf\"),\n            Path.home() / \"Library/Fonts/NotoSansCJKtc-Regular.otf\",\n        ] if self.language == CLUSTER_LANGUAGE_ZH_TW else []\n        return cjk + [\n",
     "    def _font_candidates(self) -> list[Path]:\n        # Restore the pre-theme font order. A TTC can return a nonempty\n        # fallback texture while lacking the requested Traditional Chinese glyphs.\n        return [\n"),
    ("        from hud_style import ambient_color\n        # A continuous tiled vertex gradient, across the full physical panel.\n        # The viewport is flushed before the 3D scene is shifted.\n        cols,rows=8,6\n        for j in range(rows):\n            y0,y1=j/rows,(j+1)/rows\n            for i in range(cols):\n                x0,x1=i/cols,(i+1)/cols\n                rl.draw_rectangle_gradient_ex(rl.Rectangle(w*x0,h*y0,w*(x1-x0),h*(y1-y0)),\n                    rl_color(ambient_color(HUD_THEME,x0,y0)),rl_color(ambient_color(HUD_THEME,x0,y1)),\n                    rl_color(ambient_color(HUD_THEME,x1,y1)),rl_color(ambient_color(HUD_THEME,x1,y0)))\n",
     "        # A single native gradient has no adjacent tile seams.\n        rl.draw_rectangle_gradient_v(0,0,w,h,rl_color(top),rl_color(bottom))\n"),
    ("            rl.draw_texture_pro(tex,rl.Rectangle(0,0,tex.width,tex.height),\n                                rl.Rectangle(*box),rl.Vector2(0,0),0.,\n                                rl_color((150,174,192),round(255*PHOTO_OPACITY/100.)))\n",
     "            # Feather only the decorative texture; keep actual road and alert layers native.\n            from hud_style import photo_feather_mesh\n            x,y,bw,bh=box\n            rl.rl_set_texture(tex.id)\n            try:\n                rl.rl_begin(0x0007)  # RL_QUADS\n                try:\n                    for quad in photo_feather_mesh():\n                        for u,v,alpha in quad:\n                            rl.rl_color4ub(255,255,255,round(255*PHOTO_OPACITY/100.*alpha))\n                            rl.rl_tex_coord2f(u,v)\n                            rl.rl_vertex3f(x+bw*u,y+bh*v,0.)\n                finally:\n                    rl.rl_end()\n            finally:\n                rl.rl_set_texture(0)\n"),
)


# Additional reversible presentation layer; does not change control or source geometry.
POLISH_HOOKS += (
    ("        # Open instruments in the reference, not a bottom-left rectangular box.\n",
     "        from hud_style import instrument_segments\n        segments = instrument_segments(choice)\n        if segments:\n            for ax,ay,bx,by,thick,alpha in segments:\n                line(ax,ay,bx,by,thick,alpha)\n            return\n        # Open instruments in the reference, not a bottom-left rectangular box.\n"),
    ("        if HUD_THEME in (\"ar\",\"oem\",\"minimal\",\"tesla\",\"bmw\",\"hyundai\"):\n            if self._mac_reference_layout(state) and self._draw_mac_reference_route(state,HUD_THEME):\n",
     "        from hud_style import FRAMES\n        if HUD_THEME in FRAMES:\n            if self._mac_reference_layout(state) and self._draw_mac_reference_route(state,HUD_THEME):\n"),
    ("        self._rounded_rect(panel_x, panel_y, panel_w, panel_h, radius, theme.panel_bg, outline, border)\n",
     "        self._rounded_rect(panel_x, panel_y, panel_w, panel_h, radius, theme.panel_bg, outline, border)\n        from hud_style import NEW_THEMES\n        if HUD_THEME in NEW_THEMES:\n            # Non-semantic top and side trim; preserve every existing status value.\n            a = min(136., panel_w*.2)\n            rl.draw_line_ex(rl.Vector2(panel_x+16.,panel_y+3.),rl.Vector2(panel_x+16.+a,panel_y+3.),3.,rl_color(outline,210))\n            rl.draw_line_ex(rl.Vector2(panel_x+3.,panel_y+18.),rl.Vector2(panel_x+3.,panel_y+panel_h-18.),2.,rl_color(outline,105))\n"),
)

POLISH_HOOKS += (
    ("        self._profile_add(\"hud.push_scale\", profile_stage)\n        try:\n            screen_mode = self._effective_screen_mode(state)\n",
     "        self._profile_add(\"hud.push_scale\", profile_stage)\n        try:\n            screen_mode = self._effective_screen_mode(state)\n            from hud_style import HUD_THEME, MOTION_OPTIONS\n            if HUD_THEME in (\"ar\", \"technology\") and screen_mode in (CLUSTER_SCREEN_MODE_DEFAULT, CLUSTER_SCREEN_MODE_DEBUG_SYSTEM, CLUSTER_SCREEN_MODE_MAP_CARD):\n                from hud_motion_art import draw as draw_motion_art\n                draw_motion_art(rl,state,signal_lights,DESIGN_WIDTH,DESIGN_HEIGHT,**MOTION_OPTIONS)\n"),
)

# RemoteRoadCamera remembers its texture only after uploading the JPEG. Extend
# its actual cache key for either known receiver revision, retaining the
# receiver's original line for exact rollback. Other backends keep their legend.
# Bounded panel material, drawn before native labels and symbols.
POLISH_HOOKS += (
    ("        from hud_style import instrument_segments\n        segments = instrument_segments(choice)\n",
     "        from hud_style import instrument_segments\n        from hud_material import draw_material\n        theme=self._current_theme()\n        draw_material(rl,choice,\"instrument\",24.,100.,330.,265.,theme.panel_bg,accent)\n        segments = instrument_segments(choice)\n"),
    ("        self._draw_navi_turn_icon(g.turn_type,x+59.,y+54.,76.)\n",
     "        from hud_material import draw_material\n        draw_material(rl,choice,\"route\",x,y,w,h,theme.panel_bg,accent)\n        self._draw_navi_turn_icon(g.turn_type,x+59.,y+54.,76.)\n"),
)

# Check actual source cmap and returned glyphs; preserve native font for ASCII/Korean.
POLISH_HOOKS += (
    ("        if any(0x3400 <= ord(c) <= 0x9FFF for c in text):\n            known = self._known_font_codepoints\n            if self.language == CLUSTER_LANGUAGE_ZH_TW or any(0x3400 <= ord(c) <= 0x9FFF and ord(c) not in known for c in text):\n",
     "        from hud_cjk_font import han, candidates as cjk_candidates, glyphs_valid\n        if any(han(c) for c in text):\n            if True:  # Chinese coverage is independent of the Korean atlas.\n"),
    ("                    candidates[1:2] = sorted(candidates[1].glob(\"*.asset/AssetData/PingFang.ttc\"))[:2]\n                    for candidate in (*candidates, *self._font_candidates()):\n                        if not candidate.exists():\n                            continue\n                        try:\n                            glyphs = rl.ffi.new(\"int[]\", key)\n                            if candidate.suffix == \".ttc\":\n                                data = self._standalone_mac_font(candidate)\n                                font = rl.load_font_from_memory(\".otf\" if data[:4] == b\"OTTO\" else \".ttf\",\n                                                                rl.ffi.from_buffer(data), len(data),\n                                                                KOREAN_FONT_BASE_SIZE, glyphs, len(key))\n                            else:\n                                font = rl.load_font_ex(str(candidate), KOREAN_FONT_BASE_SIZE, glyphs, len(key))\n                        except Exception:\n                            continue\n                        if font.texture.id > 0 and font.texture.id != rl.get_font_default().texture.id:\n",
     "                    for candidate in cjk_candidates(self._font_candidates(),key):\n                        try:\n                            glyph_array = rl.ffi.new(\"int[]\", key)\n                            font = rl.load_font_ex(str(candidate), KOREAN_FONT_BASE_SIZE, rl.ffi.cast(\"int *\", glyph_array), len(key))\n                        except Exception:\n                            continue\n                        if not glyphs_valid(rl,font,key):\n                            if font.texture.id > 0 and font.texture.id != rl.get_font_default().texture.id:\n                                rl.unload_font(font)\n                            continue\n                        if font.texture.id != rl.get_font_default().texture.id:\n"),
)

CAMERA_KEY = "    key = (name, frame['frame'])\n"
CAPTURE_KEY = "    key = (name, frame['frame'], frame.get('capture_time', frame['time']))\n"
TIME_KIND = "'capture' if 'capture_time' in frame else 'preview'"
CAMERA_KEYS = (
    (CAMERA_KEY, "    key += (frame.get('capture_time', frame['time']), " + TIME_KIND + ")  # Mac Vision\n"),
    (CAPTURE_KEY, "    key += (" + TIME_KIND + ",)  # Mac Vision\n"),
)


def receiver_update(dest, remove):
    path = dest.parents[3] / "tools/jetlink/hud_camera.py" if len(dest.parents) >= 4 else None
    if path is None or not path.is_file():
        return None
    original = path.read_text()
    source = original
    for anchor, addition in CAMERA_KEYS:
        source = source.replace(anchor + addition, anchor)
    if not remove:
        for anchor, addition in CAMERA_KEYS:
            if source.count(anchor) == 1:
                source = source.replace(anchor, anchor + addition)
                break
    if original != source:
        compile(source, str(path), "exec")
        return path, source.encode()
    return None


FRAME_RESET = '        from mac_vision_overlay import begin_frame\n        begin_frame()\n'


def set_frame_reset(source, remove):
    source = source.replace(FRAME_RESET, '')
    if remove:
        return source
    # render() also runs for parking, graph and map views that bypass _render_world.
    # Insert after the installed docstring, which some localized helpers customize.
    renderer = next(node for node in ast.parse(source).body if isinstance(node, ast.ClassDef) and node.name == 'ClusterUiRenderer')
    render = next(node for node in renderer.body if isinstance(node, ast.FunctionDef) and node.name == 'render')
    first = render.body[0]
    index = first.end_lineno if ast.get_docstring(render) is not None else first.lineno - 1
    lines = source.splitlines(keepends=True)
    lines.insert(index, FRAME_RESET)
    return ''.join(lines)


def write_file(path, data):
    if path.exists() and path.read_bytes() == data:
        return
    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(data)
    new = Path(temp.name)
    if path.exists():
        shutil.copymode(path, new)
    new.replace(path)


def adapt_mode7_draw_hook(source, before, after):
    """Preserve the branch indentation in native navigation/map fallback."""
    if before != "                self._draw_mode7_map_card(state)\n":
        return before, after
    lines = set(source.splitlines(keepends=True))
    variants = [(before, after),
                ("    " + before, "".join("    " + line for line in after.splitlines(keepends=True)))]
    matches = [(old, new) for old, new in variants
               if old in lines or new.splitlines(keepends=True)[1] in lines]
    if len(matches) > 1:
        raise ValueError("Ambiguous native mode 7 map draw hook")
    return matches[0] if matches else (before, after)


def adapt_motion_hook(source, before, after):
    """Mode-7 overlay moves screen_mode outside the try block."""
    native = '        self._profile_add("hud.push_scale", profile_stage)\n        try:\n            screen_mode = self._effective_screen_mode(state)\n'
    if before != native:
        return before, after
    overlay = '        self._profile_add("hud.push_scale", profile_stage)\n        screen_mode = self._effective_screen_mode(state)\n        try:\n'
    # Only inspect the targeted method's distinctive prologue.
    if source.count(overlay) == 1 and source.count(native) == 0:
        return overlay, overlay + after[len(native):]
    return before, after


def adapt_cjk_hook(source,before,after):
    # The navigation text overlay extends the base Chinese glyph loader.
    variants=(
        ("        if any(0x3400 <= ord(c) <= 0x9FFF for c in text):\n            known = self._known_font_codepoints\n            if self.language == CLUSTER_LANGUAGE_ZH_TW or any(0x3400 <= ord(c) <= 0x9FFF and ord(c) not in known for c in text):\n","        if any(0x3400 <= ord(c) <= 0x9FFF for c in text):\n            known = self._known_font_codepoints\n            if any(0x3400 <= ord(c) <= 0x9FFF and ord(c) not in known for c in text):\n"),
        ("                    candidates[1:2] = sorted(candidates[1].glob(\"*.asset/AssetData/PingFang.ttc\"))[:2]\n                    for candidate in (*candidates, *self._font_candidates()):\n                        if not candidate.exists():\n                            continue\n                        try:\n                            glyphs = rl.ffi.new(\"int[]\", key)\n                            if candidate.suffix == \".ttc\":\n                                data = self._standalone_mac_font(candidate)\n                                font = rl.load_font_from_memory(\".otf\" if data[:4] == b\"OTTO\" else \".ttf\",\n                                                                rl.ffi.from_buffer(data), len(data),\n                                                                KOREAN_FONT_BASE_SIZE, glyphs, len(key))\n                            else:\n                                font = rl.load_font_ex(str(candidate), KOREAN_FONT_BASE_SIZE, glyphs, len(key))\n                        except Exception:\n                            continue\n                        if font.texture.id > 0 and font.texture.id != rl.get_font_default().texture.id:\n","                    for candidate in self._font_candidates():\n                        if not candidate.exists():\n                            continue\n                        try:\n                            font = rl.load_font_ex(str(candidate), KOREAN_FONT_BASE_SIZE, rl.ffi.new(\"int[]\", key), len(key))\n                        except Exception:\n                            continue\n                        if font.texture.id > 0:\n"),
    )
    for overlay,native in variants:
        if before==overlay and (source.count(native)==1 or (after in source and 'Path("/System/Library/AssetsV2/com_apple_MobileAsset_Font7")' not in source)):
            return native,after
    return before,after

def normalize_cjk_loader(source):
    # The pyray wrapper takes int*, not an owning CFFI array (which it
    # incorrectly converts to int(*)[]). Preserve old-helper upgrade/removal.
    prefix = "                    for candidate in cjk_candidates(self._font_candidates(),key):\n                        try:\n"
    old = '                            font = rl.load_font_ex(str(candidate), KOREAN_FONT_BASE_SIZE, rl.ffi.new("int[]", key), len(key))'
    new = '                            glyph_array = rl.ffi.new("int[]", key)\n                            font = rl.load_font_ex(str(candidate), KOREAN_FONT_BASE_SIZE, rl.ffi.cast("int *", glyph_array), len(key))'
    return source.replace(prefix + old + "\n", prefix + new + "\n")


def appearance_hook_groups(source, config):
    """Use the installed mode-7 spelling/order without changing its behavior."""
    groups = (HOOKS, LAYOUT_HOOKS, ART_HOOKS, FINISH_HOOKS, SCENE_FINISH_HOOKS, THEME_COMPONENT_HOOKS, RIBBON_HOOKS, REFERENCE_HOOKS, GUIDE_ART_HOOKS, LOCAL_APPEARANCE_HOOKS, WEB_APPEARANCE_HOOKS, POLISH_HOOKS)
    assignments = {node.targets[0].id: node.value.value
                   for node in ast.parse(config).body
                   if isinstance(node, ast.Assign) and len(node.targets) == 1
                   and isinstance(node.targets[0], ast.Name)
                   and isinstance(node.value, ast.Constant)}
    native = assignments.get("CLUSTER_SCREEN_MODE_NAV_MODEL") == 7
    card = assignments.get("CLUSTER_SCREEN_MODE_MAP_CARD") == 7
    groups = tuple(tuple(adapt_cjk_hook(source, *adapt_motion_hook(source, before, after)) for before, after in group) for group in groups)
    if card and not native:
        return groups
    if not native or card:
        raise ValueError("Unsupported or ambiguous HUD mode 7 constants")
    if "    CLUSTER_SCREEN_MODE_NAV_MODEL,\n" not in source:
        raise ValueError("Native HUD mode 7 renderer import missing")
    old = "CLUSTER_SCREEN_MODE_MAP_CARD"
    new = "CLUSTER_SCREEN_MODE_NAV_MODEL"
    first = "        if screen_mode in (\n            CLUSTER_SCREEN_MODE_NAV_MODEL,\n            CLUSTER_SCREEN_MODE_DEBUG,\n"
    last = ("        if screen_mode in (\n"
            "            CLUSTER_SCREEN_MODE_DEBUG,\n"
            "            CLUSTER_SCREEN_MODE_DEBUG_SYSTEM,\n"
            "            CLUSTER_SCREEN_MODE_DEBUG_GRAPH_RIGHT,\n"
            "            CLUSTER_SCREEN_MODE_TRIP_REPORT,\n"
            "            CLUSTER_SCREEN_MODE_NAV_MODEL,\n"
            "        ):\n"
            "            return NAVI_WORLD_VIEW_SHIFT_X * self.width / DESIGN_WIDTH\n")
    matches = [anchor for anchor in (first, last) if source.count(anchor) == 1]
    if len(matches) != 1:
        raise ValueError("Native HUD mode 7 world-view hook missing or ambiguous")
    anchor = matches[0]
    result = []
    for group in groups:
        adapted = []
        for before, after in group:
            before, after = before.replace(old, new), after.replace(old, new)
            if before == first:
                before, after = anchor, after.replace(first, anchor)
            adapted.append(adapt_mode7_draw_hook(source, before, after))
        result.append(tuple(adapted))
    return tuple(result)


def install(dest, remove, check_only=False):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        stage = root / REL
        stage.mkdir(parents=True)
        for name in FILES:
            shutil.copyfile(dest / name, stage / name)
        renderer = stage / "cluster_renderer.py"
        source = renderer.read_text().replace(
            '        from mac_vision_overlay import draw_crosswalk_notice\n'
            '        draw_crosswalk_notice()\n', '')
        source = normalize_cjk_loader(source)
        (hooks,
         layout_hooks,
         art_hooks,
         finish_hooks,
         scene_finish_hooks,
         theme_component_hooks,
         ribbon_hooks,
         reference_hooks,
         guide_art_hooks,
         local_appearance_hooks,
         web_appearance_hooks,
         polish_hooks) = appearance_hook_groups(
             source, (dest / "cluster_config.py").read_text())
        # Normalize the previous release's overlay call for upgrade and removal.
        source = source.replace("draw_mac_vision(self, state, scene.scene_shift_x_m, EGO_FORWARD_M)",
                                "draw_mac_vision(self, state, scene.scene_shift_x_m, EGO_FORWARD_M, scene.vehicles[1:])")
        source = source.replace(LEGACY_MODEL_LOOP, LOOP).replace(
            '            from mac_vision_overlay import draw as draw_mac_vision\n'
            '            draw_mac_vision(self, state, scene.scene_shift_x_m, EGO_FORWARD_M, scene.vehicles[1:])\n', '')
        marker, installed = LEGACY_CAR_MARKER
        source = source.replace(installed, marker)
        for before, after in reversed(polish_hooks):
            source = source.replace(after, before)
        for before, after in reversed(web_appearance_hooks):
            source = source.replace(after, before)
        for before, after in reversed(local_appearance_hooks):
            source = source.replace(after, before)
        for before, after in reversed(guide_art_hooks):
            source = source.replace(after, before)
        for before, after in reversed(reference_hooks):
            source = source.replace(after, before)
        for before, after in reversed(ribbon_hooks):
            source = source.replace(after, before)
        for before, after in reversed(theme_component_hooks):
            source = source.replace(after, before)
        for before, after in reversed(scene_finish_hooks):
            source = source.replace(after, before)
        for before, after in reversed(finish_hooks):
            source = source.replace(after, before)
        for before, after in reversed(art_hooks):
            source = source.replace(after, before)
        for before, after in reversed(layout_hooks):
            source = source.replace(after, before)
        for before, after in hooks:
            source = source.replace(after, before)
        renderer.write_text(source)
        patch = (SRC / "ego-lamps.patch").read_text()
        if "            gear_valid=gear_valid,\n" in (stage / "cluster_live.py").read_text():
            patch = patch.replace('             alert=self._live_cluster_alert(state.alert, onroad),\n',
                                  '             gear_valid=gear_valid,\n', 1)
        patch_path = root / "lamps.patch"
        patch_path.write_text(patch)
        cmd = ["git", "apply"]
        opposite = [] if remove else ["--reverse"]
        for layer in (patch_path, SRC / 'traffic-paint.patch'):
            if subprocess.run(cmd + opposite + ["--check", str(layer)], cwd=root,
                              capture_output=True).returncode:
                direction = ["--reverse"] if remove else []
                subprocess.run(cmd + direction + [str(layer)], cwd=root, check=True)
        for name, anchor, addition in ROAD_EDGE_HOOKS:
            path = stage / name
            data = path.read_text().replace(addition + anchor, anchor)
            if not remove:
                if data.count(anchor) != 1:
                    raise ValueError("HUD road-edge hook missing in " + name)
                data = data.replace(anchor, addition + anchor)
            path.write_text(data)
        source = renderer.read_text()
        writes = {}
        if not remove:
            for before, after in hooks:
                if source.count(before) != 1:
                    raise ValueError("HUD 版本不符，找不到唯一的繪圖位置：" + before.strip())
                source = source.replace(before, after)
            for before, after in layout_hooks:
                if source.count(before) != 1:
                    raise ValueError("HUD layout hook missing or ambiguous: " + before.strip())
                source = source.replace(before, after)
            for before, after in art_hooks:
                if source.count(before) != 1:
                    raise ValueError("HUD art hook missing or ambiguous: " + before.strip())
                source = source.replace(before, after)
            for before, after in finish_hooks:
                if source.count(before) != 1:
                    raise ValueError("HUD finish hook missing or ambiguous: " + before.strip())
                source = source.replace(before, after)
            for before, after in scene_finish_hooks:
                if source.count(before) != 1:
                    raise ValueError("HUD scene finish hook missing or ambiguous: " + before.strip())
                source = source.replace(before, after)
            for before, after in theme_component_hooks:
                if source.count(before) != 1:
                    raise ValueError("HUD theme component hook missing or ambiguous: " + before.strip())
                source = source.replace(before, after)
            for before, after in ribbon_hooks:
                if source.count(before) != 1:
                    raise ValueError("HUD ribbon hook missing or ambiguous: " + before.strip())
                source = source.replace(before, after)
            for before, after in reference_hooks:
                if source.count(before) != 1:
                    raise ValueError("HUD reference hook missing or ambiguous: " + before.strip())
                source = source.replace(before, after)
            for before, after in guide_art_hooks:
                if source.count(before) != 1:
                    raise ValueError("HUD guide art hook missing or ambiguous: " + before.strip())
                source = source.replace(before, after)
            for before, after in local_appearance_hooks:
                if source.count(before) != 1:
                    raise ValueError("HUD local appearance hook missing or ambiguous: " + before.strip())
                source = source.replace(before, after)
            for before, after in web_appearance_hooks:
                if source.count(before) != 1:
                    raise ValueError("HUD web appearance hook missing or ambiguous: " + before.strip())
                source = source.replace(before, after)
            for before, after in polish_hooks:
                if source.count(before) != 1:
                    raise ValueError("HUD polish hook missing or ambiguous: " + before.strip())
                source = source.replace(before, after)
            for name in MODULES:
                writes[name] = (SRC / name).read_bytes()
        try:
            renderer.write_text(set_frame_reset(source, remove))
        except SyntaxError as exc:
            lines = source.splitlines()
            line = exc.lineno or 1
            context = "\n".join(f"{i+1}: {lines[i]}" for i in range(max(0,line-7),min(len(lines),line+6)))
            raise ValueError(f"HUD staged renderer syntax error; no installed files changed:\n{context}") from exc
        for name in FILES:
            writes[name] = (stage / name).read_bytes()
        for name, data in writes.items():
            compile(data, name, "exec")
        camera = receiver_update(dest, remove)
        if check_only:
            print("HUD staged syntax and patch checks passed; no installed files changed.")
            return
        if camera is not None:
            write_file(*camera)
        for name, data in writes.items():
            write_file(dest / name, data)
        if remove:
            # Keep locally edited helpers; the renderer no longer imports them.
            for name in MODULES:
                path = dest / name
                if path.is_file() and path.read_bytes() == (SRC / name).read_bytes():
                    path.unlink()


if __name__ == "__main__":
    install(Path(sys.argv[1]), "--remove" in sys.argv[2:], "--check" in sys.argv[2:])
