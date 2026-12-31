"""Mac update workspace ownership, disk preflight and interactive maintenance."""
import argparse
from contextlib import contextmanager
from datetime import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

GIB = 1024 ** 3
MIN_FREE = 5 * GIB
KEEP = 2
MARKER = '.carrot-hud-backup'
BUILD_DIRS = ('JetlinkKit/.build', 'macos/build/DerivedData', 'macos/build/Jetlink.app',
              'macos/build/python', 'macos/build/downloads')


def directory(path):
    return not path.is_symlink() and path.is_dir() and not path.is_mount()


def real_path(base, path):
    return path.is_relative_to(base) and path.resolve() == path and path.stat().st_dev == base.stat().st_dev


@contextmanager
def exclusive(path):
    with path.open('a') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError('更新、還原或清理進行中，請稍後再試。') from exc
        yield


def build_paths(base):
    releases = base / 'overlay-releases'
    if not directory(releases):
        return
    for release in sorted(releases.iterdir()):
        if not re.fullmatch(r'update\.[A-Za-z0-9_-]{6,8}', release.name) or not directory(release):
            continue
        candidate = release / 'candidate-jetlink'
        if not (directory(candidate) and (release / 'overlay/scripts/update_mac.py').is_file()
                and (candidate / 'JetlinkKit/Package.swift').is_file()
                and (candidate / 'macos/Makefile').is_file()):
            continue
        for name in BUILD_DIRS:
            path = candidate / name
            if directory(path) and real_path(base, path):
                yield path


def valid_backup(base, path):
    app = path / 'Jetlink.app'
    try:
        datetime.strptime(path.name, '%Y%m%d-%H%M%S-%f')
    except ValueError:
        return False
    if not re.fullmatch(r'\d{8}-\d{6}-\d{6}', path.name) or not directory(path) or not real_path(base, path):
        return False
    if not directory(app) or not (app / 'Contents/Info.plist').is_file():
        return False
    for child in path.iterdir():
        if child == app:
            continue
        if child.name not in (MARKER, 'mac_hud_supervisor.py') or child.is_symlink() or not child.is_file():
            return False
    return True


def old_backups(base, manual):
    backups = base / 'backups'
    if not directory(backups):
        return []
    pointer = base / 'update/last-backup.json'
    try:
        if pointer.is_symlink():
            raise ValueError
        pinned = Path(json.loads(pointer.read_text())['backup'])
        if pinned.parent != backups or not valid_backup(base, pinned):
            raise ValueError
    except (OSError, KeyError, ValueError, TypeError):
        print('無法確認還原目標，保留所有備份。')
        return []
    valid = sorted((p for p in backups.iterdir() if valid_backup(base, p)), reverse=True)
    return [p for p in valid[KEEP:] if p != pinned and (manual or (p / MARKER).is_file())]


def plan(base):
    return {p: (p.stat().st_dev, p.stat().st_ino)
            for p in [*build_paths(base), *old_backups(base, manual=True)]}


def remove(base, path, identity):
    if not directory(path) or not real_path(base, path) or identity != (path.stat().st_dev, path.stat().st_ino):
        raise ValueError(f'路徑已改變，停止清理 {path}')
    shutil.rmtree(path)
    print(f'已移除 {path.relative_to(base)}')


def idle():
    if subprocess.run(['pgrep', '-x', 'Jetlink'], stdout=subprocess.DEVNULL).returncode != 1:
        raise ValueError('請先退出 JetLink，確認程序已結束。')


def cleanup(base, preview):
    with exclusive(base / 'update/update.lock'):
        if not preview:
            idle()
        selected = plan(base)
        if not selected:
            print('沒有符合清理條件的項目。')
            return
        total = 0
        for path in selected:
            size = int(subprocess.check_output(['du', '-sk', str(path)], text=True).split()[0]) * 1024
            total += size
            print(f'{size / GIB:7.2f} GiB  {path.relative_to(base)}')
        print(f'共 {len(selected)} 項，估計占用 {total / GIB:.2f} GiB。保留最新兩份完整備份及還原目標。')
        if preview or input('永久刪除以上項目？輸入 CLEAN 確認，直接按 Enter 取消：').strip() != 'CLEAN':
            print('未刪除任何項目。')
            return
        idle()
        if plan(base) != selected:
            raise ValueError('清單已改變，請重新預覽。')
        before = shutil.disk_usage(base).free
        for path, identity in selected.items():
            remove(base, path, identity)
        print(f'可用空間變化 {(shutil.disk_usage(base).free - before) / GIB:+.2f} GiB。')


def run_build(release, state):
    script = Path(__file__).with_name('run_mac_update.sh')
    tail = bytearray()
    try:
        with subprocess.Popen(['bash', str(script), str(release)], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT) as child:
            while chunk := child.stdout.read1(16384):
                tail.extend(chunk)
                del tail[:-512 * 1024]
                sys.stdout.buffer.write(chunk)
                sys.stdout.buffer.flush()
            if child.wait():
                raise subprocess.CalledProcessError(child.returncode, child.args)
    except (OSError, subprocess.CalledProcessError, KeyboardInterrupt) as error:
        log = state / 'last-failure.log'
        try:
            with tempfile.NamedTemporaryFile(dir=state, delete=False) as temp:
                temp.write(f'{datetime.now().isoformat()} {release.name} {error}\n'.encode())
                temp.write(tail)
            os.replace(temp.name, log)
            print(f'最近一次失敗紀錄 {log}')
        except OSError as exc:
            print(f'無法寫入紀錄，請保留終端機訊息 {exc}')
        raise


def update(base, *, preserve_backups=False):
    free = shutil.disk_usage(base).free
    print(f'可用空間 {free / GIB:.2f} GiB', flush=True)
    if free < MIN_FREE:
        raise ValueError('更新前至少需預留 5 GiB。請先執行 05-Cleanup.command 或釋放其他空間。')
    releases = base / 'overlay-releases'
    releases.mkdir(exist_ok=True)
    if not directory(releases) or not real_path(base, releases):
        raise ValueError('更新暫存目錄不符，未開始更新。')
    release = Path(tempfile.mkdtemp(dir=releases, prefix='update.'))
    identity = (release.stat().st_dev, release.stat().st_ino)
    run_build(release, base / 'update')
    # Both the app and HUD stages completed. Never sweep historical workspaces here.
    try:
        with exclusive(base / 'update/update.lock'):
            remove(base, release, identity)
            if not preserve_backups:
                for backup in old_backups(base, manual=False):
                    remove(base, backup, (backup.stat().st_dev, backup.stat().st_ino))
    except (ValueError, OSError) as exc:
        print(f'更新已完成，清理未完成。可稍後執行 05-Cleanup.command。{exc}')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('bench', 'cleanup'))
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    if sys.platform != 'darwin':
        raise ValueError('請在 Mac 執行。')
    base = Path.home().resolve() / 'CarrotMacHUD'
    if not directory(base):
        raise ValueError('找不到標準 CarrotMacHUD 安裝目錄，或目錄為連結。')
    state = base / 'update'
    state.mkdir(exist_ok=True)
    if not directory(state):
        raise ValueError('更新狀態目錄不符。')
    with exclusive(state / 'maintenance.lock'):
        if args.action == 'cleanup':
            cleanup(base, args.dry_run)
        elif not args.dry_run:
            update(base, preserve_backups=True)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, EOFError, subprocess.CalledProcessError, KeyboardInterrupt) as error:
        sys.exit(f'作業停止：{error}')
