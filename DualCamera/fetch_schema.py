"""Download public, pinned schema files only; no credentials or private logs."""
import argparse
from pathlib import Path
import urllib.request

REVISION = '665a0d6e3ee26c92e7939bc136e2d048a35189e7'
FILES = {'log.capnp':'openpilot/cereal/log.capnp',
         'custom.capnp':'openpilot/cereal/custom.capnp',
         'deprecated.capnp':'openpilot/cereal/deprecated.capnp',
         'car.capnp':'opendbc_repo/opendbc/car/car.capnp',
         'include/c++.capnp':'openpilot/cereal/include/c++.capnp'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True);args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    for name,remote in FILES.items():
        url=f'https://raw.githubusercontent.com/FANHAOHSIANG/openpilot-carrot/{REVISION}/{remote}'
        with urllib.request.urlopen(url,timeout=30) as response:data=response.read(1_000_001)
        if len(data)>1_000_000:raise ValueError('oversize schema')
        path=args.out/name;path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('xb') as out:out.write(data)


if __name__=='__main__':main()
