"""Local macOS appearance dialog; no network listener or car writes."""
import json, subprocess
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

def main():
    data=read_config()
    names=list(THEME_NAMES)
    t=THEMES[ask("HUD 風格",names,names[THEMES.index(theme_choice(data))])]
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
            for key,label in (("motion_accel","速度與加減速光流"),("motion_turn","方向燈周邊光效"),
                              ("motion_hazard","雙黃燈同步光效"),("motion_night","保守亮度（非自動感光）")):
                data[key]=bool(ask(label,yes,yes[int(data.get(key,True) is True)]))
    data.update(hud_theme=t,hud_panel=panel,style=car,arrows=arrows,limit=limit,
                hyundai_background=photo,hyundai_background_opacity=opacity)
    CONFIG.parent.mkdir(parents=True,exist_ok=True)
    with NamedTemporaryFile("w",dir=CONFIG.parent,delete=False) as fp:
        json.dump(data,fp); temp=Path(fp.name)
    temp.replace(CONFIG)
    subprocess.run(["osascript","-e",'display dialog "已儲存。停車後重新開啟 JetLink／HUD helper 套用。" buttons {"完成"} default button 1'],check=False)
if __name__=="__main__":
    main()
