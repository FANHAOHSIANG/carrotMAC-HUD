# FormosaPilot research display sources

The 1221 native HUD implementation adapts the sensor timing, matching tolerances, calibrated crop, first-visible-surface probabilities and uncertainty intervals from [TonyBinheWu/sunnypilot at cb020100](https://github.com/TonyBinheWu/sunnypilot/tree/cb020100de8350984eb463b12d7b65212c974fb8). Relevant files include `openpilot/selfdrive/ui/onroad/scene_objects.py`, `tools/carrot_mapping/cockpit_occupancy.py` and `openpilot/selfdrive/carrot/web/src/features/drive/contents/vision/occupancy_grid.js`. Native raylib geometry, camera view and palette are adapted for the existing HUD. No Tesla logos, 3D assets or dashboard firmware are included.

The optional [FORMOSA front occupancy model](https://github.com/TonyBinheWu/sunnypilot/releases/tag/formosa-front-occupancy-research-v1) is downloaded separately for noncommercial research only. The original output head was trained on KITTI data provided by Andreas Geiger, Philip Lenz, Christoph Stiller and Raquel Urtasun and is provided under [CC BY-NC-SA 3.0](https://creativecommons.org/licenses/by-nc-sa/3.0/). Depth Anything V2 Small outdoor backbone by Yang et al., Apache 2.0. The model is unmodified. See the linked release for its license files and [the validation limitations](https://github.com/TonyBinheWu/sunnypilot/blob/cb020100de8350984eb463b12d7b65212c974fb8/docs/FRONT_OCCUPANCY.zh-TW.md).

## Upstream source license

Copyright (c) 2018, Comma.ai, Inc.

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
