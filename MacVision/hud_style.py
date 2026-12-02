"""Mac-specific HUD appearance, loaded once when the HUD helper starts."""
import json
from dataclasses import replace
from pathlib import Path
from tempfile import NamedTemporaryFile

CONFIG = Path.home() / "Library/Application Support/CarrotMacVision/appearance.json"
STYLES = ("factory", "night", "large")
# Keep semantic colors, vehicle geometry, labels, path and alert rendering native.
PALETTES = {
    "ar": ((4, 10, 16), (12, 30, 42), (43, 60, 72), (61, 97, 113)),
    "oem": ((6, 9, 13), (21, 29, 38), (37, 44, 53), (67, 83, 99)),
    "minimal": ((0, 0, 0), (12, 14, 17), (24, 27, 30), (63, 70, 78)),
    "tesla": ((10, 11, 14), (24, 26, 30), (49, 53, 59), (69, 77, 89)),
    "bmw": ((6, 9, 18), (19, 27, 48), (35, 42, 59), (76, 94, 125)),
    "hyundai": ((4, 12, 15), (15, 30, 34), (31, 46, 49), (60, 92, 96)),
}
THEMES = ("original", *PALETTES)
PANEL_MODES = ("legacy", "auto", "monitor", "navigation")
# Radius, border width, non-semantic accent, speed text scale.
FRAMES = {
    "ar": (16., 2.5, (67,213,233), 1.0),
    "oem": (12., 1.5, (154,188,211), 1.0),
    "minimal": (2., 1., (125,145,155), .94),
    "tesla": (22., 1., (110,155,220), 1.02),
    "bmw": (4., 3., (111,169,247), 1.0),
    "hyundai": (18., 2., (92,203,190), .98),
}
# Decorative backing only: preserve lane body, risk colors and path metrics.
ROAD_ACCENTS = {
    "ar": ((74,185,207),(27,117,145,180),(10,37,51,196),(12,100,141,100)),
    "oem": ((142,165,181),(12,20,27,205),(9,15,22,196),(0,0,0,110)),
    "minimal": ((122,135,147),(3,6,10,205),(4,8,12,196),(0,0,0,110)),
    "tesla": ((133,151,173),(18,31,48,170),(8,15,24,196),(20,49,83,90)),
    "bmw": ((119,160,225),(25,51,99,190),(12,23,49,196),(24,66,140,100)),
    "hyundai": ((116,188,183),(17,67,66,180),(8,28,31,196),(11,70,68,90)),
}

def transition(previous, mode, now, duration=.24):
    """New content is immediate; only the border accent decays."""
    if previous is None:
        return (mode, now-duration), 0.
    old_mode, started = previous
    if old_mode != mode or now < started:
        started = now
    phase = max(0., min(1., 1.-(now-started)/duration))
    return (mode, started), phase*phase

def panel_choice(data):
    mode = data.get("hud_panel")
    return mode if isinstance(mode, str) and mode in PANEL_MODES else ("legacy" if theme_choice(data) == "original" else "auto")

def frame_style(choice, radius, border, outline):
    if choice not in FRAMES:
        return radius, border, outline
    r, w, accent, _ = FRAMES[choice]
    return r, w, accent

def speed_scale(choice):
    return FRAMES[choice][3] if choice in FRAMES else 1.0

def fresh(item, now, ttl):
    try:
        age = now - item.meta.received_mono_s
        return 0 <= age < ttl
    except (AttributeError, TypeError, ValueError):
        return False

def valid_route(navi, now):
    status = getattr(navi, "status", None)
    route = getattr(navi, "route", None)
    return bool(fresh(status, now, 10.) and status.guidance_active
                and status.route_present and not status.off_route
                and (fresh(route, now, 30.) or fresh(getattr(navi, "current", None), now, 6.)))

def choose_panel(mode, requested, default, monitor, map_card, navi, now):
    # Respect explicit legacy layouts such as fullscreen, graph, trip and nav.
    if mode == "legacy" or requested not in (default, monitor, map_card):
        return requested
    if mode == "monitor":
        return monitor
    if mode == "navigation":
        return map_card
    if mode == "auto":
        return map_card if valid_route(navi, now) else monitor
    return requested

def sanitized_navigation(state, now):
    navi = getattr(state, "navi_live", None)
    if not valid_route(navi, now):
        return replace(state, navi_live=None, navi_dashboard=None)
    # Stale geometry and guidance must never leak into the new map panel.
    navi = replace(navi, route=navi.route if fresh(navi.route, now, 30.) else None,
                   current=navi.current if fresh(navi.current, now, 6.) else None)
    return replace(state, navi_live=navi)


def read_config():
    try:
        data = json.loads(CONFIG.read_text())
    except (OSError, ValueError):
        data = {}
    return data if isinstance(data, dict) else {}

def theme_choice(data):
    choice = data.get("hud_theme")
    return choice if isinstance(choice, str) and choice in THEMES else "original"

def apply_palette(base, dark_base, choice):
    if choice not in PALETTES:
        return base
    bg, panel, road, border = PALETTES[choice]
    edge, lane_border, edge_back, path_shadow = ROAD_ACCENTS[choice]
    return replace(dark_base, bg=bg, panel_bg=panel, road=road,
                   faint=border, gauge_bg=panel, route_panel_bg=panel,
                   route_video_bg=bg, road_edge=edge, lane_marking_border=lane_border,
                   road_edge_backing=edge_back, path_shadow=path_shadow)



def load():
    data = read_config()
    style = data.get("style")
    return (style if style in STYLES else "factory",
            data.get("arrows") is True, data.get("limit") is not False)


STYLE, SHOW_ARROWS, SHOW_LIMIT = load()
HUD_THEME = theme_choice(read_config())
HUD_PANEL = panel_choice(read_config())


if __name__ == "__main__":
    def select(prompt, choices, current):
        while True:
            answer = input(f"{prompt} [Enter 保留 {current}]：").strip() or current
            if answer in choices:
                return answer
            print("請輸入選項中的數字。")

    number = select("車模  1 原廠像素  2 夜間黑鑽  3 大燈號", ("1", "2", "3"), str(STYLES.index(STYLE) + 1))
    arrows = select("懸浮方向箭頭  1 顯示  0 隱藏", ("0", "1"), str(int(SHOW_ARROWS)))
    limit = select("速限圓牌  1 顯示  0 隱藏", ("0", "1"), str(int(SHOW_LIMIT)))
    theme = select("HUD 配色  1 現行  2 科技 AR  3 原廠  4 極簡  5 類 Tesla  6 類 BMW  7 類 Hyundai", tuple(str(n) for n in range(1, 8)), str(THEMES.index(HUD_THEME) + 1))
    panel = select("右側資訊  1 沿用原版  2 自動  3 固定監控  4 固定導航", ("1","2","3","4"), str(PANEL_MODES.index(HUD_PANEL)+1) if HUD_THEME == THEMES[int(theme)-1] else ("1" if int(theme)==1 else "2"))
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=CONFIG.parent, delete=False) as output:
        data = read_config()
        data.update(style=STYLES[int(number)-1], arrows=arrows=="1", limit=limit=="1", hud_theme=THEMES[int(theme)-1], hud_panel=PANEL_MODES[int(panel)-1])
        json.dump(data, output)
    Path(output.name).replace(CONFIG)
    print("已儲存，下次開啟 Jetlink／HUD helper 生效。")
