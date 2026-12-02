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
           "hud_object_icons.py", "mac_vision_icons.py")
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

# RemoteRoadCamera remembers its texture only after uploading the JPEG. Extend
# its actual cache key for either known receiver revision, retaining the
# receiver's original line for exact rollback. Other backends keep their legend.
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


def install(dest, remove):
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
        # Normalize the previous release's overlay call for upgrade and removal.
        source = source.replace("draw_mac_vision(self, state, scene.scene_shift_x_m, EGO_FORWARD_M)",
                                "draw_mac_vision(self, state, scene.scene_shift_x_m, EGO_FORWARD_M, scene.vehicles[1:])")
        source = source.replace(LEGACY_MODEL_LOOP, LOOP).replace(
            '            from mac_vision_overlay import draw as draw_mac_vision\n'
            '            draw_mac_vision(self, state, scene.scene_shift_x_m, EGO_FORWARD_M, scene.vehicles[1:])\n', '')
        marker, installed = LEGACY_CAR_MARKER
        source = source.replace(installed, marker)
        for before, after in reversed(LAYOUT_HOOKS):
            source = source.replace(after, before)
        for before, after in HOOKS:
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
            for before, after in HOOKS:
                if source.count(before) != 1:
                    raise ValueError("HUD 版本不符，找不到唯一的繪圖位置：" + before.strip())
                source = source.replace(before, after)
            for before, after in LAYOUT_HOOKS:
                if source.count(before) != 1:
                    raise ValueError("HUD layout hook missing or ambiguous: " + before.strip())
                source = source.replace(before, after)
            for name in MODULES:
                writes[name] = (SRC / name).read_bytes()
        renderer.write_text(set_frame_reset(source, remove))
        for name in FILES:
            writes[name] = (stage / name).read_bytes()
        for name, data in writes.items():
            compile(data, name, "exec")
        camera = receiver_update(dest, remove)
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
    install(Path(sys.argv[1]), "--remove" in sys.argv[2:])
