"""Build just the pinned JetLink server + local replay, outside the installed App."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

from prepare_upstream import prepare

ROOT = Path(__file__).resolve().parents[1]
REVISION = 'c4261f1b319141aee654194625a6d95c15c33667'


def add_replay(kit):
    manifest = kit / 'Package.swift'
    src = manifest.read_text()
    for anchor, item in [
        ('  products: [\n', '    .executable(name: "noo-replay", targets: ["noo-replay"]),\n'),
        ('  targets: [\n', '    .executableTarget(name: "noo-replay", dependencies: ["JetlinkServer"]),\n'),
    ]:
        if src.count(anchor) != 1:
            raise ValueError('Unexpected JetlinkKit manifest')
        src = src.replace(anchor, anchor + item)
    entry = kit / 'Sources/noo-replay'
    entry.mkdir()
    shutil.copyfile(ROOT / 'scripts/noo/main.swift', entry / 'main.swift')
    shutil.copyfile(ROOT / 'scripts/noo/Replay.swift', kit / 'Sources/JetlinkServer/NOOReplay.swift')
    manifest.write_text(src)


def build(work):
    source = work / 'jetlink'
    if json.loads((ROOT / 'versions.json').read_text())['jetlink_revision'] != REVISION:
        raise ValueError('NOO bench requires the paired 0.11.2 revision')
    version = prepare(ROOT, source, REVISION)
    if (version['jetlink_revision'], version['jetlink_version'], version['protocol']) != (REVISION, '0.11.2', 3):
        raise ValueError('Unexpected JetlinkKit version')
    patch = ROOT / 'overlays/protocol3/jetlink-mac-px-app.patch'
    subprocess.run(['git', '-C', source, 'apply', '--check', patch], check=True)
    subprocess.run(['git', '-C', source, 'apply', patch], check=True)
    kit = source / 'JetlinkKit'
    add_replay(kit)
    args = ['swift', 'build', '--package-path', str(kit), '-c', 'release']
    subprocess.run([*args, '--product', 'noo-replay'], check=True)
    path = Path(subprocess.check_output([*args, '--show-bin-path'], text=True).strip())
    shutil.copy2(path / 'noo-replay', work / 'noo-replay')


if __name__ == '__main__':
    build(Path(sys.argv[1]).resolve())
