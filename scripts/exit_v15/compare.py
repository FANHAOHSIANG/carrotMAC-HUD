"""Compare pinned and candidate simulations for both C4 test branches."""
import json
from pathlib import Path

def load(name):
  return json.loads((Path('results') / name / 'metrics.json').read_text())


for d in ('hud','long'):
  base, after = load('base-' + d), load(d)
  assert len(base) == len(after) == 120
  gains = {300: [], 120: []}
  for a, b in zip(base, after, strict=True):
    assert {k:v for k,v in a.items() if k!='modes'} == {k:v for k,v in b.items() if k!='modes'}
    for mode in ('off','V1'):
      assert a['modes'][mode] == b['modes'][mode]
    old, new = a['modes']['V1.5'], b['modes']['V1.5']
    if a['radius']==1667 or a['profile'] in ('center','outward','mild'):
      assert new == old
    else:
      assert new['opposite_after_cm'] <= old['opposite_after_cm'] + 1e-6
      assert new['peak_in_cm'] <= old['peak_in_cm'] + .01, (a,b)
      if a['profile']=='inward':
        gain = old['steady_cm'] - new['steady_cm']
        assert gain > 0., (a,b)
        gains[a['radius']].append(gain)
    if a['profile']=='inward' and a['side']==1 and (a['delay'],a['omega'])==(2,1.25):
      print(d, a['radius'], 'mean cm, old and new', old['steady_cm'],new['steady_cm'])
  print(d, 'improvement range in cm', {k:(min(v),max(v)) for k,v in gains.items()})
assert load('hud') == load('long')
