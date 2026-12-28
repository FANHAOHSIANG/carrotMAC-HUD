"""Offline transport test. No model files, live client or data from a real route."""
import hashlib
import json
from pathlib import Path
import shlex
import socket
import subprocess
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, sys.argv[1])
import mac_noo_link as link
from test_mac_noo_v8 import graphs
from test_mac_noo_link import export_samples


def worker():
    with socket.socket(fileno=0) as sock:
        link.serve(sock, link.LocalSession(*graphs()), preflight=True)


def capture(task):
    hashes = []
    predict = link.m.Navigation.predict
    def collect(nav, row):
        hashes.append(hashlib.sha256(row.tobytes()).digest())
        return predict(nav, row)
    with patch.object(link.m.Navigation, 'predict', collect):
        result = task()
    if result['ready_for_driving'] or result['usb_tested'] or len(hashes) != 81:
        raise RuntimeError('Invalid test profile')
    return hashes, result


def check_mismatch(relay, folder):
    # A wrong revision must fail before child startup, not only in Python.
    launcher = folder / 'must-not-run.command'
    launcher.write_text('#!/bin/bash\ntouch "$0.started"\n')
    launcher.chmod(0o700)
    offer = link.offer()
    pins = {'a2d28a0e936c8de01b6d3f56378ec3ac31a79638b6229abf8743269e46c067e4',
            '4e49f4939dae55b89e26fe1405ece6fd6cab50d66d7602eb0c2592d4e1f7a5ce'}
    pins.remove(offer['client'][link.CAP])
    offer['client'][link.CAP] = pins.pop()
    data = link.encode(offer)
    with link.local_pair() as (client, child):
        child.setblocking(True)
        client.sendall(link.HEADER.pack(link.HELLO, 1, len(data)) + data)
        proc = subprocess.run([relay, launcher], stdin=child, stderr=subprocess.PIPE, timeout=10)
        if proc.returncode != 1 or b'NOO replay failed: invalid' not in proc.stderr or Path(str(launcher)+'.started').exists():
            raise RuntimeError('Mismatched NOO weights reached the worker')


def check(relay):
    reference, _ = capture(lambda: link.loopback(*graphs()))
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        check_mismatch(relay, folder)
        command = [sys.executable, str(Path(__file__).resolve()), sys.argv[1], '--worker']
        launcher = folder / 'fixture.command'
        launcher.write_text('#!/bin/bash\nset -eu\n[[ "$1" == --app-worker ]]\nexec ' + shlex.join(command) + '\n')
        launcher.chmod(0o700)
        with link.local_pair() as (client, child):
            child.setblocking(True)
            proc = subprocess.Popen([relay, launcher], stdin=child)
            child.close()
            try:
                actual, result = capture(lambda: link.replay(client, link.m.pinned_spec(), models=True))
                if actual != reference or result['turn_calls'] != 81 or result['curb_calls'] != 20:
                    raise ValueError('Prediction changed in the relay')
                client.sendall(link.HEADER.pack(0, 0, 0))
                if proc.wait(timeout=10):
                    raise RuntimeError('Relay did not exit cleanly')
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        # Exercise SR108 via the regular model-free worker using synthetic pairs.
        export_samples(folder, [(1, 'paired', 20, .8), (1, 'paired', 24, .6), (1, 'fix', None, 0),
                                (2, 'paired', 10, .4), (2, 'paired', 15, .6), (2, 'arrived', None, 0)])
        nav = link.external(relay, None, None, sr108=folder)
        if (nav['heads_executed'] or nav['ready_for_driving'] or nav['map_frames'] != 4
                or nav['eligible_turn_frames'] != 2 or nav['no_map_frames'] != 2 or not nav['reconnect_checked']):
            raise ValueError('Invalid SR108 report')
        print(json.dumps(dict(fixtures_only=True, synthetic_stock=True, synthetic_heads=True,
                              capability=link.px.NOO_CAPABILITY, mismatched_revision_rejected=True,
                              discarded_warmup_frames=link.WARMUP_FRAMES,
                              identical_replies=len(actual), sr108_fixture_frames=nav['frames'],
                              turn_calls=result['turn_calls'], curb_calls=result['curb_calls'],
                              ready_for_driving=False, usb_tested=False)))


if __name__ == '__main__':
    if sys.argv[2] == '--worker':
        worker()
    else:
        check(Path(sys.argv[2]))
