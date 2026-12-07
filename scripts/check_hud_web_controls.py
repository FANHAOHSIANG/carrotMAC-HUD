"""Verify the actual patched host adapter with synthetic display snapshots."""
import base64
from pathlib import Path
import sys
from unittest.mock import patch


def encoded(value):
    return base64.b64encode(str(value).encode()).decode()


def check(root):
    sys.path.insert(0, str(root / 'tools/jetlink'))
    import hud

    clock = [10.]
    snapshot = [None]

    def feed(**params):
        snapshot[0] = (clock[0], {'params': {k: encoded(v) for k, v in params.items()}})
        clock[0] += .2

    with patch.object(hud, 'MAC', True), patch.object(hud, 'read_snapshot', lambda: snapshot[0]), patch.object(hud.time, 'monotonic', lambda: clock[0]):
        settings = hud.DisplayParams()
        # No data must not start a display on its own: original ignition gate still applies.
        assert settings.get_int('ClusterHud') == 1
        assert not settings.get_bool('IsOnroad')
        feed(ClusterHud=0, IsOnroad=1, LanguageSetting='zh-CHT')
        assert settings.get_int('ClusterHud') == 1  # old C4 sends no independent setting
        assert settings.get('LanguageSetting') == b'zh-CHT'
        assert settings.get_bool('IsOnroad')
        feed(ClusterHud=1, ClusterMacHudEnabled=0, ClusterMacHudLanguage=2, LanguageSetting='zh-CHT', IsOnroad=1)
        assert settings.get_int('ClusterHud') == 0
        assert settings.get('LanguageSetting') == b'en'
        snapshot[0] = None
        clock[0] += 2.
        assert settings.get_int('ClusterHud') == 0
        assert settings.get('LanguageSetting') == b'en'
        feed(ClusterHud=0, ClusterMacHudEnabled=1, ClusterMacHudLanguage=3, LanguageSetting='zh-CHT', IsOnroad=0)
        assert settings.get_int('ClusterHud') == 1
        assert settings.get('LanguageSetting') == b'ko'
        assert not settings.get_bool('IsOnroad')
        feed(ClusterHud=1, ClusterMacHudEnabled=1, ClusterMacHudLanguage=1, LanguageSetting='ko')
        assert settings.get('LanguageSetting') == b'zh-CHT'
        feed(ClusterMacHudEnabled=99, ClusterMacHudLanguage=99, LanguageSetting='ko')
        assert settings.get_int('ClusterHud') == 1
        assert settings.get('LanguageSetting') == b'ko'
        snapshot[0] = (clock[0], {'params': {'ClusterMacHudEnabled': '!!!!', 'ClusterMacHudLanguage': '%%%%', 'LanguageSetting': encoded('ko')}})
        clock[0] += .2
        assert settings.get_int('ClusterHud') == 1
        assert settings.get('LanguageSetting') == b'ko'
        feed(ClusterMacHudEnabled=0, ClusterMacHudLanguage=1, LanguageSetting='en')
        with patch.object(hud, 'MAC', False):
            assert settings.get_int('ClusterHud') == 1
            assert settings.get('LanguageSetting') == b'en'
        # Returning to old C4 or explicitly choosing follow-device has legacy behavior.
        feed(ClusterHud=0, ClusterMacHudEnabled=1, ClusterMacHudLanguage=0, LanguageSetting='ko')
        assert settings.get('LanguageSetting') == b'ko'
        assert settings.get_int('ClusterHud') == 1
    print('PASS actual patched helper: independent enable/language, old C4, invalid/stale snapshots, unchanged Jetson')


if __name__ == '__main__':
    check(Path(sys.argv[1]).resolve())
