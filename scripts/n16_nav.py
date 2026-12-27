"""Stage the HUD 1221 N16 ONNX, using the same object sources as Jetlink 0.11.2."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

SHA = '01effc679eb46d6036ce0302673a87fe2dcfcc95a679daeeb929679e53c3647a'
SIZE = 814591107
BUCKET = 'https://huggingface.co/buckets/commaai/openpilot-lfs/resolve/sha256/'
REPOS = ('https://gitlab.com/commaai/openpilot-lfs', 'https://huggingface.co/commaai/openpilot-lfs',
         'https://huggingface.co/commaai/openpilot_driving_models')


def addresses():
    yield BUCKET + SHA
    body = json.dumps({'operation': 'download', 'transfers': ['basic'], 'objects': [{'oid': SHA, 'size': SIZE}]}).encode()
    headers = {'Accept': 'application/vnd.git-lfs+json', 'Content-Type': 'application/vnd.git-lfs+json'}
    for repo in REPOS:
        request = Request(repo + '.git/info/lfs/objects/batch', data=body, headers=headers)
        try:
            with urlopen(request, timeout=30) as reply:
                item = json.loads(reply.read(1 << 20))['objects'][0]
            if item['oid'] == SHA and item.get('size', SIZE) == SIZE:
                href = item['actions']['download']['href']
                if isinstance(href, str) and urlsplit(href).scheme == 'https':
                    yield href
        except (OSError, ValueError, TypeError, KeyError, IndexError):
            continue


def verify(stream, output=None):
    digest = sha256()
    size = 0
    while True:
        chunk = stream.read(1 << 20)
        if not chunk:
            break
        size += len(chunk)
        if size > SIZE:
            raise ValueError('模型檔過大')
        digest.update(chunk)
        if output is not None:
            output.write(chunk)
            if size % (64 << 20) == 0:
                print(f'已下載 {size * 100 // SIZE}%', flush=True)
    if size != SIZE or digest.hexdigest() != SHA:
        raise ValueError('大小或 SHA-256 與 N16 Nav ONNX 不符')


def stage(folder):
    target = folder / 'N16-Nav-96244b1f.onnx'
    if target.exists():
        with target.open('rb') as stream:
            verify(stream)
        return target
    if shutil.disk_usage(folder).free < 2 * SIZE + (128 << 20):
        raise ValueError('下載與匯入請先保留至少 1.8 GB，建置引擎另外需要空間')
    for i, url in enumerate(addresses(), 1):
        print(f'正在嘗試 JetLink 來源 {i}，模型約 815 MB', flush=True)
        with NamedTemporaryFile(dir=folder, suffix='.part') as tmp:
            try:
                with urlopen(url, timeout=60) as response:
                    if urlsplit(response.geturl()).scheme != 'https':
                        continue
                    verify(response, tmp)
            except (OSError, ValueError):
                continue
            tmp.flush()
            os.fsync(tmp.fileno())
            os.link(tmp.name, target)  # Never replace an existing file.
            return target
    raise ValueError('來源無法提供已核對的 N16 ONNX。請確認網路或用 --check 核對已有的檔案。')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', type=Path, help='verify an existing ONNX without downloading')
    args = parser.parse_args()
    if args.check:
        target = args.check.resolve(strict=True)
        with target.open('rb') as stream:
            verify(stream)
    else:
        folder = Path.home() / 'Downloads'
        folder.mkdir(exist_ok=True)
        target = stage(folder)
    print(f'N16 Nav 驗證成功\n{target}\nSHA-256 {SHA}')
    print('停車並關閉點火後，開啟 HUD 1221 版 JetLink，從 Models → ＋ Add Model File… 加入 ONNX。')
    print('確認 SHA 後再選 Use Model，先執行離線 Benchmark。本工具沒有切換模型或啟用車控。')
    if sys.platform == 'darwin' and not args.check:
        subprocess.run(['open', '-R', str(target)], check=False)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError) as error:
        sys.exit(f'已停止，保留原有模型。{error}')
