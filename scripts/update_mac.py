from datetime import datetime
import fcntl
import json
from pathlib import Path
import subprocess
import sys
import shutil

from prepare_upstream import prepare
from mac_install import run, revision


def publish_bench(base, stage, app, launcher):
    """Publish an isolated pair. Preserve existing releases and their rollback state."""
    target = base / 'px-446-bench'
    marker = '.carrot-px446-bench'
    if target.is_symlink() or (target.exists() and not (target / marker).is_file()):
        raise ValueError('台架目錄不符，保留現有檔案。')
    stage.mkdir(mode=0o700)
    run('ditto', app, stage / 'Jetlink.app')
    run('codesign', '--verify', '--deep', '--strict', stage / 'Jetlink.app')
    shutil.copyfile(launcher, stage / 'launcher.command')
    (stage / 'launcher.command').chmod(0o700)
    (stage / marker).touch()
    backup = None
    if target.exists():
        backup = base / ('px-446-bench-previous-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
        target.rename(backup)
    try:
        stage.rename(target)
    except OSError:
        if backup:
            backup.rename(target)
        raise
    return target


def main():
    if len(sys.argv) != 1:
        raise ValueError('此工具只建置獨立台架 App。請勿用於還原其他版本。')
    if sys.platform != 'darwin':
        raise ValueError('請在 Mac 執行更新／還原。')
    root = Path(__file__).resolve().parents[1]
    base = Path.home() / 'CarrotMacHUD'
    state = base / 'update'
    state.mkdir(parents=True, exist_ok=True)
    with (state / 'update.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if subprocess.run(['pgrep', '-x', 'Jetlink'], stdout=subprocess.DEVNULL).returncode != 1:
            raise ValueError('請先退出 Jetlink App。')
        app = base / 'jetlink/macos/build/Jetlink.app'
        helper = base / 'carrot/tools/jetlink/mac_hud_supervisor.py'
        versions = json.loads((root / 'versions.json').read_text())
        print(f"建置獨立台架版 JetLink {versions['jetlink_version']}，protocol {versions['protocol']}。"
              "只配對標準 Springbock PX V4.4.6。", flush=True)
        if revision(base / 'carrot') != versions['carrot_revision']:
            raise ValueError('Carrot helper 原始碼版本不符，保留舊 App。')
        if not app.is_dir():
            raise ValueError('請先完成 v1 安裝。')
        candidate = root.parent / 'candidate-jetlink'
        resolved = prepare(root, candidate, versions['jetlink_revision'])
        if resolved['jetlink_revision'] != versions['jetlink_revision'] or resolved['jetlink_version'] != '0.11.2':
            raise ValueError('台架版需要固定的 JetLink 0.11.2。')
        run(sys.executable, root / 'scripts/check_nav_contract.py', candidate)
        if not helper.is_file():
            raise ValueError('需要已安裝的 CarrotMacHUD 顯示服務。')
        compile(helper.read_text(), str(helper), 'exec')
        import os
        env = dict(os.environ, CARROT_HUD_DIR=str(root.parent / 'test-hud-runtime'),
                   JETLINK_VERSION=versions['jetlink_version'])
        run('swift', 'test', '--package-path', candidate / 'JetlinkKit', '--filter', 'CarrotHUDTests', env=env)
        for suite in ('SpecTests', 'ProtocolTests', 'ServerTests/', 'ServerHooksTests'):
            run('swift', 'test', '--package-path', candidate / 'JetlinkKit', '--filter', suite, env=env)
        run('make', '-C', candidate / 'macos', 'app', env=env)
        new_app = candidate / 'macos/build/Jetlink.app'
        run('codesign', '--verify', '--deep', '--strict', new_app)
        target = publish_bench(base, root.parent / 'staged-bench', new_app, root / '06-Parallax-Mac.command')
        print(f"已建立獨立台架版 {target / 'Jetlink.app'}，未啟動 App。")


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError, KeyError) as error:
        print(f'更新／還原停止：{error}', file=sys.stderr)
        sys.exit(1)
