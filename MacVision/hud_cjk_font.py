"""Local CJK font discovery and validation. Never downloads or distributes fonts.
The optional fonttools dependency reads real Unicode cmaps and extracts one
locally installed collection face to a private user cache for raylib.
"""
from pathlib import Path
from functools import lru_cache
import os
import sys
from tempfile import NamedTemporaryFile

PROBE="繁體中文導航車道速限煞車電量剩餘距離資訊綜合右轉竹北交流道"
def han(c):
    return 0x3400<=ord(c)<=0x9fff or 0x20000<=ord(c)<=0x2fa1f

@lru_cache(maxsize=64)
def coverage(path):
    try:
        from fontTools.ttLib import TTFont
        with TTFont(str(path),lazy=True,fontNumber=0) as font:
            return frozenset(k for k,v in (font.getBestCmap() or {}).items() if v!=".notdef")
    except (ImportError,OSError,ValueError,KeyError,IndexError):
        return frozenset()
    except Exception:
        # Bad or unsupported local fonts are skipped, not fatal to the HUD.
        return frozenset()

def covers(path,key):
    supported=coverage(str(path))
    return all(k in supported for k in key if k>=32 and k!=0xFE0F)

def local_paths():
    return (
        Path.home()/"Library/Fonts/NotoSansCJKtc-Regular.otf",
        Path.home()/"Library/Fonts/NotoSansTC-Regular.ttf",
        Path("/Library/Fonts/NotoSansCJKtc-Regular.otf"),
        Path("/System/Library/Fonts/PingFang.ttc"),
        *sorted(Path("/System/Library/AssetsV2/com_apple_MobileAsset_Font7").glob("*.asset/AssetData/PingFang.ttc"))[:2],
        Path("/System/Library/Fonts/Supplemental/Songti.ttc"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
    )

def cache_dir():
    return (Path.home()/"Library/Application Support/CarrotMacVision/font-cache"
            if sys.platform=="darwin" else Path.home()/".cache/carrot-hud-fonts")

def prepare():
    """Offline startup step; choose a TC-capable face, not a blind TTC fallback."""
    from fontTools.ttLib import TTCollection, TTFont
    dest=cache_dir()
    dest.mkdir(parents=True,exist_ok=True)
    for source in local_paths():
        if not source.is_file():
            continue
        if source.suffix.lower() not in (".ttc",".otc"):
            if covers(source,tuple(map(ord,PROBE))):
                return source
            continue
        try:
            collection=TTCollection(str(source),lazy=True)
            try:
                scored=[]
                for i,face in enumerate(collection.fonts):
                    cmap=face.getBestCmap() or {}
                    if not all(ord(c) in cmap and cmap[ord(c)]!=".notdef" for c in PROBE):
                        continue
                    names=" ".join(face["name"].getDebugName(n) or "" for n in (1,2,4,6)).lower()
                    tc=any(token in names for token in ("traditional","pingfang tc","cjk tc","songti tc","zh-hant"))
                    regular="regular" in names
                    scored.append((not tc,not regular,i))
                if not scored:
                    continue
                i=min(scored)[-1]
                face=collection.fonts[i]
                suffix=".otf" if face.sfntVersion=="OTTO" else ".ttf"
                stat=source.stat()
                target=dest/(source.stem+"-"+str(i)+"-"+str(stat.st_mtime_ns)+suffix)
                if not target.exists():
                    with NamedTemporaryFile(dir=dest,suffix=suffix,delete=False) as f:
                        tmp=Path(f.name)
                    try:
                        face.save(str(tmp))
                        os.chmod(tmp,0o600)
                        tmp.replace(target)
                    finally:
                        tmp.unlink(missing_ok=True)
                if covers(target,tuple(map(ord,PROBE))):
                    return target
            finally:
                collection.close()
        except Exception as exc:
            print("HUD font preparation skipped:",source,type(exc).__name__)
    return None

def quadratic_face(path, key):
    """Build a private, small TrueType fallback for CFF faces rejected by stb."""
    import hashlib
    from fontTools.ttLib import TTFont
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.pens.cu2quPen import Cu2QuPen
    path = Path(path)
    with TTFont(str(path), lazy=True) as source:
        if "CFF " not in source and "CFF2" not in source:
            return None
        cmap = source.getBestCmap() or {}
        codes = sorted(set(k for k in key if k >= 32 and k != 0xFE0F))
        if not codes or not all(k in cmap for k in codes):
            return None
        stamp = repr((str(path), path.stat().st_mtime_ns, codes, "quadratic-v1"))
        dest = cache_dir() / "quadratic"
        dest.mkdir(parents=True, exist_ok=True)
        target = dest / (hashlib.sha256(stamp.encode()).hexdigest() + ".ttf")
        if target.is_file() and covers(target, codes):
            return target
        gs = source.getGlyphSet()
        mapping = {k: "uni%06X" % k for k in codes}
        order = [".notdef", *mapping.values()]
        units = source["head"].unitsPerEm
        glyphs, metrics = {}, {}
        for name, original in [(".notdef", ".notdef"), *((mapping[k], cmap[k]) for k in codes)]:
            pen = TTGlyphPen(None)
            gs[original].draw(Cu2QuPen(pen, max_err=units / 1000, reverse_direction=True))
            glyphs[name] = pen.glyph()
            metrics[name] = source["hmtx"].metrics[original]
        fb = FontBuilder(units, isTTF=True)
        fb.setupGlyphOrder(order)
        fb.setupCharacterMap(mapping)
        fb.setupGlyf(glyphs)
        fb.setupHorizontalMetrics(metrics)
        h = source["hhea"]
        fb.setupHorizontalHeader(ascent=h.ascent, descent=h.descent, lineGap=h.lineGap)
        fb.setupNameTable({"familyName": "Local HUD CJK", "styleName": "Regular"})
        fb.setupOS2(sTypoAscender=h.ascent, sTypoDescender=h.descent,
                    usWinAscent=max(0, h.ascent), usWinDescent=max(0, -h.descent))
        fb.setupPost()
        with NamedTemporaryFile(dir=dest, suffix=".ttf", delete=False) as f:
            tmp = Path(f.name)
        try:
            fb.save(str(tmp))
            os.chmod(tmp, 0o600)
            tmp.replace(target)
        finally:
            tmp.unlink(missing_ok=True)
        return target if covers(target, codes) else None

def candidates(native,key):
    # Only single faces: raylib's filename loader is not a TTC face selector.
    cached=sorted(cache_dir().glob("*.otf"))+sorted(cache_dir().glob("*.ttf"))
    paths=[p for p in (*local_paths(),*cached,*native) if p.suffix.lower() in (".ttf",".otf")]
    for p in dict.fromkeys(paths):
        if p.is_file() and covers(p,key):
            yield p
            try:
                fallback = quadratic_face(p, key)
                if fallback is not None:
                    yield fallback
            except Exception as exc:
                print("HUD quadratic font fallback skipped:", type(exc).__name__, str(exc))

def glyphs_valid(rl,font,key):
    if font.texture.id<=0:
        return False
    try:
        # Inspect the actual atlas entries rather than relying on the
        # binding's get_glyph_index wrapper or its fallback index.
        needed = {k for k in key if k >= 32 and k != 0xFE0F}
        count = int(font.glyphCount) if hasattr(font, "glyphCount") else len(font.glyphs)
        actual = {int(font.glyphs[i].value) for i in range(count)}
        missing = needed - actual
        if missing:
            print("HUD atlas missing:", ",".join("U+%04X" % k for k in sorted(missing)))
        return not missing
    except (AttributeError, IndexError, TypeError, ValueError) as exc:
        print("HUD atlas inspection failed:", type(exc).__name__, str(exc))
        return False

if __name__=="__main__":
    prepared=prepare()
    if prepared is None:
        print("HUD CJK font unavailable; install a local Traditional Chinese font and rerun.")
        raise SystemExit(1)
    print("HUD CJK face verified:",prepared)
