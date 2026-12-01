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
    return replace(dark_base, bg=bg, panel_bg=panel, road=road,
                   faint=border, gauge_bg=panel, route_panel_bg=panel,
                   route_video_bg=bg)



def load():
    data = read_config()
    style = data.get("style")
    return (style if style in STYLES else "factory",
            data.get("arrows") is True, data.get("limit") is not False)


STYLE, SHOW_ARROWS, SHOW_LIMIT = load()
HUD_THEME = theme_choice(read_config())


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
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=CONFIG.parent, delete=False) as output:
        data = read_config()
        data.update(style=STYLES[int(number)-1], arrows=arrows=="1", limit=limit=="1", hud_theme=THEMES[int(theme)-1])
        json.dump(data, output)
    Path(output.name).replace(CONFIG)
    print("已儲存，下次開啟 Jetlink／HUD helper 生效。")
