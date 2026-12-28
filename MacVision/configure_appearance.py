"""Local macOS appearance dialog; no network listener or car writes."""
import json, subprocess, sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from hud_style import (CONFIG, PHOTO_PATH, THEMES, THEME_NAMES, PANEL_MODES, STYLES,
                       read_config, theme_choice, panel_choice, background_opacity)
from hud_warp import WARP_STYLES, WARP_STYLE_NAMES, warp_style_choice

def ask(prompt, labels, current):
    script = """on run argv
set promptText to item 1 of argv
set currentChoice to item 2 of argv
set choices to items 3 thru -1 of argv
set picked to choose from list choices with prompt promptText default items {currentChoice} with title "Carrot HUD 外觀設定"
if picked is false then return ""
return item 1 of picked
end run"""
    p=subprocess.run(["osascript","-e",script,prompt,current,*labels],capture_output=True,text=True)
    if p.returncode or p.stdout.strip() not in labels:
        raise SystemExit("已取消，設定未儲存。")
    return labels.index(p.stdout.strip())

def choose_warp_style(data):
    """Keep the saved choice while off; ask without enabling any other effect."""
    if data.get("motion_warp") is True:
        current = WARP_STYLE_NAMES[WARP_STYLES.index(warp_style_choice(data))]
        index = ask("快速加速背景樣式（兩種均保留，不疊加）",
                    list(WARP_STYLE_NAMES), current)
        data["motion_warp_style"] = WARP_STYLES[index]

def ask_number(prompt, current, minimum, maximum):
    """Collect a finite decimal through argv, never interpolate into AppleScript."""
    from hud_warp import finite
    script = """on run argv
set response to display dialog (item 1 of argv) default answer (item 2 of argv) with title "HUD 特效加速度" buttons {"取消", "確定"} default button "確定" cancel button "取消"
return text returned of response
end run"""
    error = ""
    while True:
        message = f"{prompt}\n範圍：{minimum:g}–{maximum:g}；只影響顯示特效，不會改變車輛加速。" + error
        try:
            result = subprocess.run(["osascript", "-e", script, message, f"{current:g}"],
                                    capture_output=True, text=True)
        except OSError as exc:
            raise SystemExit("無法開啟 macOS 設定視窗，設定未儲存。") from exc
        if result.returncode:
            raise SystemExit("已取消或視窗執行失敗，設定未儲存。")
        try:
            value = float(result.stdout.strip())
        except ValueError:
            value = float("nan")
        if finite(value) and minimum <= value <= maximum:
            return value
        error = "\n輸入無效，請使用範圍內的十進位數字（小數點使用 .）。"


def configure_warp_parameters(data):
    """Transactional candidate; cancel or error does not modify caller settings."""
    from hud_warp import (THRESHOLD_KEYS, DEFAULT_THRESHOLDS,
                          threshold_settings, validate_thresholds)
    candidate = dict(data)
    on, off, dwell = threshold_settings(data)
    choices = ["保留目前數值", "還原預設 1.8／1.2／0.35", "自訂門檻"]
    action = ask(f"啟動 {on:g} m/s²；退出 {off:g} m/s²；持續 {dwell:g} 秒", choices, choices[0])
    if action == 1:
        on, off, dwell = DEFAULT_THRESHOLDS
    elif action == 2:
        on = ask_number("啟動加速度（m/s²）：數值越低，越容易出現特效", on, .5, 4.)
        max_off = round(on - .1, 8)
        off = ask_number("退出加速度（m/s²）：必須低於啟動值，避免來回閃爍",
                         min(off, max_off), .1, max_off)
        dwell = ask_number("啟動前須持續達標的時間（秒）：過短尖峰不觸發", dwell, .30, 2.)
    candidate.update(zip(THRESHOLD_KEYS, (on, off, dwell)))
    validate_thresholds(candidate)
    return candidate


def save_config(data):
    """Atomic local save. Never enables effects or writes vehicle parameters."""
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with NamedTemporaryFile("w", encoding="utf-8", dir=CONFIG.parent, delete=False) as fp:
            temp = Path(fp.name)
            json.dump(data, fp, ensure_ascii=False, allow_nan=False)
        temp.replace(CONFIG)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def save_and_notify(data):
    save_config(data)
    subprocess.run(["osascript", "-e", 'display dialog "已儲存。僅設定特效，不會自動開啟。停車後重新開啟 HUD helper 套用。" buttons {"完成"} default button 1'], check=False)


def acceleration_only():
    # Change thresholds only; retain selected style, enabled/off and other options.
    save_and_notify(configure_warp_parameters(read_config()))


def main():
    data=read_config()
    names=list(THEME_NAMES)
    choice=ask("HUD 風格或診斷",names+["雷達診斷與自動記錄"],names[THEMES.index(theme_choice(data))])
    if choice == len(names):
        subprocess.run(["bash",str(Path(__file__).resolve().parents[1]/"06-Radar.command")],check=True)
        return
    t=THEMES[choice]
    modes=["沿用原版","自動（無導航監控／有導航導航）","固定監控","固定導航"]
    current=panel_choice(data) if t==theme_choice(data) else ("legacy" if t=="original" else "auto")
    panel=PANEL_MODES[ask("右側資訊",modes,modes[PANEL_MODES.index(current)])]
    cars=["原廠像素","夜間黑鑽","大燈號"]
    old=data.get("style","factory")
    car=STYLES[ask("車模",cars,cars[STYLES.index(old) if old in STYLES else 0])]
    yes=["關閉","開啟"]
    arrows=bool(ask("懸浮方向箭頭",yes,yes[int(data.get("arrows") is True)]))
    limit=bool(ask("速限圓牌",yes,yes[int(data.get("limit") is not False)]))
    photo=data.get("hyundai_background") is True
    opacity=background_opacity(data)
    if t=="hyundai":
        choices=["關閉照片","沿用本機照片","選擇新照片"]
        action=ask("Hyundai 裝飾照片（僅左側儀表區）",choices,choices[1 if photo and PHOTO_PATH.is_file() else 0])
        photo=action!=0
        if photo:
            opts=["10%","14%","18%"]
            opacity=int(opts[ask("照片透明度",opts,str(opacity)+"%" if opacity in (10,14,18) else "14%")][:-1])
        if action==2:
            q=subprocess.run(["osascript","-e",'POSIX path of (choose file of type {"public.image"} with prompt "選擇 Hyundai 背景照片")'],capture_output=True,text=True)
            if q.returncode or not q.stdout.strip():
                raise SystemExit("已取消，設定未儲存。")
            CONFIG.parent.mkdir(parents=True,exist_ok=True)
            with NamedTemporaryFile(suffix=".png",dir=CONFIG.parent,delete=False) as tmp:
                temp=Path(tmp.name)
            try:
                subprocess.run(["sips","-s","format","png","-Z","1280",q.stdout.strip(),"--out",str(temp)],check=True,capture_output=True)
                temp.replace(PHOTO_PATH)
            finally:
                temp.unlink(missing_ok=True)
        if photo and not PHOTO_PATH.is_file():
            raise SystemExit("尚未匯入照片，請選擇新照片。")
    if t in ("ar","technology","premium","bmw","hyundai","tesla","fusion"):
        levels=["off","low","medium"]
        labels=["關閉","低亮度","中亮度"]
        old=data.get("motion_level","off")
        data["motion_level"]=levels[ask("動態特效亮度（停車驗證後使用）",labels,labels[levels.index(old) if old in levels else 0])]
        if data["motion_level"]!="off":
            data["motion_warp"]=bool(ask("快速加速兩側背景流光（取代一般速度光流）",yes,yes[int(data.get("motion_warp") is True)]))
            choose_warp_style(data)
            if data["motion_warp"]:
                data=configure_warp_parameters(data)
            for key,label in (("motion_accel","速度與加減速光流"),("motion_turn","方向燈周邊光效"),
                              ("motion_hazard","雙黃燈同步光效"),("motion_night","保守亮度（非自動感光）")):
                data[key]=bool(ask(label,yes,yes[int(data.get(key,True) is True)]))
    data.update(hud_theme=t,hud_panel=panel,style=car,arrows=arrows,limit=limit,
                hyundai_background=photo,hyundai_background_opacity=opacity)
    save_and_notify(data)
if __name__=="__main__":
    if sys.argv[1:] == ["--acceleration-only"]:
        acceleration_only()
    else:
        main()
