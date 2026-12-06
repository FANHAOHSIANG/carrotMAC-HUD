"""Entry point for the preserved installer plus reversible signature ornaments.
The core is byte-identical to b9b1577; only explicit display hooks extend it.
"""
import install_base as _base

_base.MODULES += ("hud_signature.py",)
# Added last, reversed first by the original install/remove transaction.
_base.POLISH_HOOKS += (('    def _draw_mac_reference_speed_shell(self,choice) -> None:\n', '    def _draw_mac_reference_speed_shell(self,choice) -> None:\n        from hud_signature import draw_instrument\n        if draw_instrument(rl,choice):\n            return\n'), ('        self._rounded_rect(panel_x, panel_y, panel_w, panel_h, radius, theme.panel_bg, outline, border)\n', '        self._rounded_rect(panel_x, panel_y, panel_w, panel_h, radius, theme.panel_bg, outline, border)\n        from hud_signature import draw_panel\n        draw_panel(rl,HUD_THEME,panel_x,panel_y,panel_w,panel_h)\n'), ('            if HUD_THEME in ("ar", "technology") and screen_mode in (CLUSTER_SCREEN_MODE_DEFAULT, CLUSTER_SCREEN_MODE_DEBUG_SYSTEM, CLUSTER_SCREEN_MODE_MAP_CARD):\n', '            if HUD_THEME in ("ar", "technology", "premium", "bmw", "hyundai", "tesla", "fusion") and screen_mode in (CLUSTER_SCREEN_MODE_DEFAULT, CLUSTER_SCREEN_MODE_DEBUG_SYSTEM, CLUSTER_SCREEN_MODE_MAP_CARD):\n'), ('                draw_motion_art(rl,state,signal_lights,DESIGN_WIDTH,DESIGN_HEIGHT,**MOTION_OPTIONS)\n', '                draw_motion_art(rl,state,signal_lights,DESIGN_WIDTH,DESIGN_HEIGHT,theme=HUD_THEME,**MOTION_OPTIONS)\n'), ('        from hud_style import HUD_THEME, apply_palette\n', '        from hud_signature import configure_style\n        configure_style()\n        from hud_style import HUD_THEME, apply_palette\n'))

# Preserve the existing CLI and import contract for installer regression tests.
from install_base import *

if __name__ == "__main__":
    install(Path(sys.argv[1]), "--remove" in sys.argv[2:], "--check" in sys.argv[2:])
