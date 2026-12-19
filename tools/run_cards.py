"""Open Build/Buratino_VDAC2_4.spg in Unreal-NG, in a window and with sound, on a TS-Conf
with a chosen set of sound cards. The game finds the cards by itself; key D
shows what it found (FMGS, AYGS, FMAY, AYAY, A1A1).

    py tools/run_cards.py ay      two AY, no General Sound          music AY, effects AY
    py tools/run_cards.py ay1     one AY, no TurboSound             three-voice music, effects on its channel C
    py tools/run_cards.py aygs    two AY and NeoGS                  music AY, effects General Sound
    py tools/run_cards.py fm      TurboSound FM, no General Sound   music FM, effects on its SSG part
    py tools/run_cards.py fmgs    TurboSound FM and NeoGS           music FM, effects General Sound
    py tools/run_cards.py ms      ZX-MultiSound                     music FM, effects General Sound

A second argument vdac4 selects TSL-VDAC4. The emulator stays open. A second
call reuses the open emulator and replaces its machine.
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXE = Path(os.environ.get('UNREAL_NG', r'E:\zx\unreal-ng\build-win\bin\unreal-qt.exe'))
SPG = ROOT / 'Build' / 'Buratino_VDAC2_4.spg'
PORT = 8205
BASE = f'http://127.0.0.1:{PORT}/api/v1'
CARDS = {
    'ay': {'ay-socket': 'ts'},
    'ay1': {'ay-socket': 'ay'},
    'aygs': {'ay-socket': 'ts', 'zxbus.1': 'neogs'},
    'fm': {'ay-socket': 'tsfm'},
    'fmgs': {'ay-socket': 'tsfm', 'zxbus.1': 'neogs'},
    'ms': {'zxbus.1': 'multisound', 'zxbus.1.dip': 'ym,saa,gs'},
}


def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={'Content-Type': 'application/json'} if data else {})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def up():
    try:
        api('GET', '/emulator/models')
        return True
    except (urllib.error.URLError, OSError):
        return False


def main():
    if len(sys.argv) < 2 or sys.argv[1].lower() not in CARDS:
        sys.exit(__doc__)
    cards = sys.argv[1].lower()
    model = 'TSL-VDAC4' if sys.argv[2:3] == ['vdac4'] else 'TSL-VDAC2'
    assert SPG.exists(), f'{SPG} not found: run tools/build.py first'
    if not up():
        env = os.environ.copy()
        env['UNREAL_WEBAPI_PORT'] = str(PORT)
        env['UNREAL_CLI_PORT'] = str(PORT + 1)
        env['UNREAL_MCP_PORT'] = str(PORT + 2)
        subprocess.Popen([str(EXE)], cwd=str(EXE.parent), env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
        for _ in range(120):
            if up():
                break
            time.sleep(0.25)
        else:
            sys.exit('Unreal-NG did not start its web API')
    old = [e['id'] for e in api('GET', '/emulator').get('emulators', [])]
    eid = api('POST', '/emulator/start', {'model': model, 'slots': CARDS[cards], 'select': True})['id']
    res = api('POST', f'/emulator/{eid}/snapshot/load', {'path': str(SPG), 'switch_model': False})
    eid = res.get('emulator_id') or eid if isinstance(res, dict) else eid
    for other in old:
        if other != eid:
            api('DELETE', f'/emulator/{other}')
    print(f'{SPG.name} runs on {model} with {CARDS[cards]}')


if __name__ == '__main__':
    main()
