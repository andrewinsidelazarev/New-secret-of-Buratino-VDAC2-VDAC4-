"""End-to-end live verification of Build/Buratino_VDAC2_4.spg inside headless Unreal-NG (TSL-VDAC2 & TSL-VDAC4,
and TSL-VDAC2 with every mix of YM2203 and General Sound cards)."""
import base64
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from PIL import Image, ImageChops

EXE = Path(os.environ.get('UNREAL_NG', r'E:\zx\unreal-ng\build-win\bin\unreal-qt.exe'))
SPG = Path('Build/Buratino_VDAC2_4.spg').resolve()
OUT = Path('Build/unreal_ng')
OUT.mkdir(parents=True, exist_ok=True)
SYM = {k: int(v, 16) for k, v in (s.split(': EQU ') for s in Path('Build/game.sym').read_text().splitlines() if ': EQU ' in s)}
PORT = int(os.environ.get('UNREAL_NG_TEST_PORT', '8190'))
BASE = f'http://127.0.0.1:{PORT}/api/v1'


def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={'Content-Type': 'application/json'} if data else {})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def mem_read(eid, name, length):
    addr = SYM[name]
    r = api('GET', f'/emulator/{eid}/memory/read/{addr}?length={length}')
    if 'bytes' in r:
        return bytes(r['bytes'])
    if 'data' in r:
        raw = r['data']
        return bytes.fromhex(raw.replace(' ', '')) if isinstance(raw, str) else bytes(raw)
    if 'hex' in r:
        return bytes.fromhex(r['hex'].replace(' ', ''))
    if 'hexdump' in r:
        parts = r['hexdump'].split(':', 1)[1].split('|', 1)[0].split()
        return bytes(int(x, 16) for x in parts[:length])
    raise RuntimeError(f'Unexpected memory/read response: {r}')


def mem_u8(eid, name):
    return mem_read(eid, name, 1)[0]


def mem_u16(eid, name):
    b = mem_read(eid, name, 2)
    return b[0] | (b[1] << 8)


def run_frames(eid, n):
    return api('POST', f'/emulator/{eid}/run_frames', {'frames': n})


def tap_joy(eid, state, hold=3, settle=3):
    api('POST', f'/emulator/{eid}/joystick/set', {'state': state})
    run_frames(eid, hold)
    api('POST', f'/emulator/{eid}/joystick/set', {'state': 0})
    run_frames(eid, settle)


def tap_key(eid, key, hold=3, settle=3):
    api('POST', f'/emulator/{eid}/keyboard/press', {'key': key})
    run_frames(eid, hold)
    api('POST', f'/emulator/{eid}/keyboard/release', {'key': key})
    run_frames(eid, settle)


def capture(eid, path):
    d = api('GET', f'/emulator/{eid}/capture/screen?format=png')
    raw = base64.b64decode(d['data'])
    path.write_bytes(raw)
    return d['width'], d['height']


def test_model(model):
    print(f'=== Testing {model} ===', flush=True)
    # A TurboSound of two AY and no General Sound, whatever the model's INI
    # fits (by default TurboSound FM and NeoGS, which select the FM music).
    res = api('POST', '/emulator/start', {
        'model': model,
        'ram_power_on': 'zero',
        'symbolic_id': f'buratino-{model.lower()}',
        'slots': {'ay-socket': 'ts'},
    })
    eid = res['id']
    try:
        try:
            api('PUT', f'/emulator/{eid}/vdac2/metrics', {'measure_always': True})
        except Exception:
            pass
        try:
            api('POST', f'/emulator/{eid}/pause', {})
        except Exception:
            pass
        load_res = api('POST', f'/emulator/{eid}/snapshot/load', {
            'path': str(SPG),
            'switch_model': False,
        })
        if isinstance(load_res, dict) and load_res.get('emulator_id') and load_res['emulator_id'] != eid:
            eid = load_res['emulator_id']
        # Boot + FT_DELAY 25 + 64-page RAM_G SPI upload (~100-140 frames).
        w = h = 0
        for step in range(25):
            run_frames(eid, 20)
            if mem_u8(eid, 'tick') < 4:
                continue
            try:
                w, h = capture(eid, OUT / f'{model}_title.png')
            except urllib.error.HTTPError as e:
                if e.code == 409:
                    continue
                raise
            if (w, h) == (1024, 768):
                break
        assert (w, h) == (1024, 768), (model, w, h)
        assert mem_u8(eid, 'mode') == 0, (model, 'expected mode 0 on title')
        # Neither YM2203 nor General Sound in this machine: music and effects stay on AY.
        assert mem_u8(eid, 'fmCard') == 0 and mem_u8(eid, 'gsOn') == 0 and mem_read(eid, 'hudSound', 4) == b'AYAY', model
        # Sample TurboSound 2xAY on music0 and verify that BOTH chips sound. The
        # second chip plays the octave copies of narrow pulses and the noise
        # percussion on channel C. Unreal-NG numbers the chips in the opposite
        # order to the select value.
        def sounding(chip):
            return any((ch['tone_enabled'] and ch['period'] > 0 or ch['noise_enabled']) and ch['volume'] > 0
                       for ch in chip['channels'])
        seen_ay0 = seen_ay1 = False
        for _ in range(300):
            ay0 = api('GET', f'/emulator/{eid}/state/audio/ay/0')
            ay1 = api('GET', f'/emulator/{eid}/state/audio/ay/1')
            seen_ay0 |= sounding(ay0)
            seen_ay1 |= sounding(ay1)
            if seen_ay0 and seen_ay1:
                break
            run_frames(eid, 1)
        assert seen_ay0 and seen_ay1, (model, seen_ay0, seen_ay1, ay0, ay1)
        # Key M: every AY voice falls silent, key M again: the music plays.
        tap_key(eid, 'm')
        assert mem_u8(eid, 'musicOff') == 1
        for _ in range(30):
            run_frames(eid, 1)
            assert not sounding(api('GET', f'/emulator/{eid}/state/audio/ay/0')) and not sounding(api('GET', f'/emulator/{eid}/state/audio/ay/1')), model
        tap_key(eid, 'm')
        assert mem_u8(eid, 'musicOff') == 0
        for _ in range(300):
            if sounding(api('GET', f'/emulator/{eid}/state/audio/ay/0')):
                break
            run_frames(eid, 1)
        else:
            raise AssertionError((model, 'no music after key M'))
        metrics = api('GET', f'/emulator/{eid}/vdac2/metrics')
        print(f'  Title booted: {w}x{h}, tick={mem_u8(eid, "tick")}, AY0+AY1 active, vdac2={json.dumps(metrics)[:200]}', flush=True)

        # Test both input paths. The original bitmap remains Russian in R8.
        tap_joy(eid,1)
        assert mem_u8(eid, 'language')==1
        capture(eid, OUT / f'{model}_choose_en.png')
        tap_key(eid,'o')
        assert mem_u8(eid, 'language')==0
        capture(eid, OUT / f'{model}_choose_ru.png')
        # Title -> About via ZX key 'i' -> page 2 via '0' (Sinclair fire) -> Title via 'space'.
        tap_key(eid, 'i')
        assert mem_u8(eid, 'mode') == 5 and mem_u8(eid, 'track') == 8, (model, mem_u8(eid, 'mode'), mem_u8(eid, 'track'))
        capture(eid, OUT / f'{model}_about.png')
        tap_key(eid, '0')
        assert mem_u8(eid, 'mode') == 5
        tap_key(eid, 'space')
        assert mem_u8(eid, 'mode') == 0

        # Title -> Prologue p0 via Kempston Fire -> p1 -> skip via b6 -> Gameplay at Theatre Molniya.
        tap_joy(eid, 16)
        assert mem_u8(eid, 'mode') == 2
        msg0 = mem_u16(eid, 'message')
        assert msg0 == SYM['textPrologue'], (hex(msg0), hex(SYM['textPrologue']))
        capture(eid, OUT / f'{model}_intro.png')
        tap_joy(eid, 16)
        msg1 = mem_u16(eid, 'message')
        assert mem_u8(eid, 'mode') == 2 and msg1 > msg0, (hex(msg0), hex(msg1))
        tap_joy(eid, 64)
        assert mem_u8(eid, 'mode') == 1 and mem_u8(eid, 'street') == 31 and mem_u8(eid, 'column') == 18
        capture(eid, OUT / f'{model}_theatre.png')

        # A host frame in run_frames need not equal a display swap.
        # Measure the actual number of input polls on each machine.
        start_tick=mem_u8(eid,'tick')
        api('POST', f'/emulator/{eid}/joystick/set', {'state': 1})
        polls=0
        for _ in range(12):
            run_frames(eid,1)
            polls=(mem_u8(eid,'tick')-start_tick)&255
            if polls>=7:break
        api('POST', f'/emulator/{eid}/joystick/set', {'state': 0})
        # The hero moves 4 tiles/s on every poll: 17.332224 units per refresh.
        run_frames(eid, 5)
        x=mem_u8(eid,'heroX')
        print(f'  {model} stopped at X=18+{x}/256 after {polls} right polls',flush=True)
        assert 7<=polls<=8 and x==round(polls*1024*1344*806/64e6) and mem_u8(eid,'direction')==0,(model,x,polls)
        # Quick Save with 's' at (31, 18), dismiss confirmation, climb up with 'q' to (30, 18), then Quick Load with 'l'!
        tap_key(eid, 's')
        assert mem_u8(eid, 'hasSave') == 2 and mem_u8(eid, 'mode') == 2
        tap_key(eid, 'space')
        assert mem_u8(eid, 'mode') == 1
        api('POST', f'/emulator/{eid}/keyboard/press', {'key': 'q'})
        run_frames(eid, 10)
        api('POST', f'/emulator/{eid}/keyboard/release', {'key': 'q'})
        # Unity vertical climb completes smoothly over ~30 frames (~0.5s at 2.0 tiles/sec).
        run_frames(eid, 28)
        assert mem_u8(eid, 'street') == 30 and mem_u8(eid, 'direction') == 0, (model, mem_u8(eid, 'street'), mem_u8(eid, 'direction'))
        tap_key(eid, 'l')
        assert mem_u8(eid, 'mode') == 2 and mem_u8(eid, 'street') == 31 and mem_u8(eid, 'column') == 18
        tap_key(eid, 'space')
        assert mem_u8(eid, 'mode') == 1

        # Walk left with Kempston joystick and verify the stop and idle pose.
        p0 = mem_u16(eid, 'heroX')
        api('POST', f'/emulator/{eid}/joystick/set', {'state': 2})
        run_frames(eid, 20)
        api('POST', f'/emulator/{eid}/joystick/set', {'state': 0})
        run_frames(eid, 5)
        col = mem_u8(eid, 'column')
        assert col < 18 and mem_u8(eid, 'facing') == 2 and mem_u8(eid, 'direction') == 0, (col, mem_u8(eid, 'facing'), mem_u8(eid, 'direction'))
        # The cursor key reaches the matrix as Caps Shift + 8. It must walk at
        # the joystick's normal speed, not at the doubled running speed.
        p1 = mem_u16(eid, 'heroX')
        api('POST', f'/emulator/{eid}/keyboard/press', {'key': 'right'})
        run_frames(eid, 20)
        api('POST', f'/emulator/{eid}/keyboard/release', {'key': 'right'})
        run_frames(eid, 5)
        p2 = mem_u16(eid, 'heroX')
        print(f'  {model} 20 frames: joystick {p0 - p1} units, cursor key {p2 - p1} units', flush=True)
        assert 0 < p0 - p1 and abs((p2 - p1) - (p0 - p1)) * 4 <= p0 - p1, (model, p0, p1, p2)

        # Open Inventory (b6) and capture.
        tap_joy(eid, 64)
        assert mem_u8(eid, 'mode') == 3
        capture(eid, OUT / f'{model}_inventory.png')
        tap_joy(eid, 64)
        assert mem_u8(eid, 'mode') == 1

        # Compare Unreal-NG FT812 frame against bt8xxemu reference (dialog area for animated scenes).
        for name, box in (('title', None), ('choose_en',None), ('choose_ru',None), ('about', None), ('intro', None)):
            ref = Image.open(f'Build/{name}.png').convert('RGB')
            got = Image.open(OUT / f'{model}_{name}.png').convert('RGB')
            if box:
                ref = ref.crop(box)
                got = got.crop(box)
            diff = ImageChops.difference(ref, got)
            md = max(hi for lo, hi in diff.getextrema())
            print(f'  {model} {name:9s} vs bt8xxemu max_channel_diff={md}', flush=True)
            assert md <= 2, (model, name, md)
        m2 = api('GET', f'/emulator/{eid}/vdac2/metrics')
        assert m2['valid'] and m2['hard_budget']==1344 and m2['lines_over_hard']==0, (model,m2)
        print(f'  {model} PASSED (save/load+climb+kbd+joy OK, col={col}, worst_clocks={m2.get("worst_clocks")}/{m2.get("hard_budget")})', flush=True)
    finally:
        try:
            api('DELETE', f'/emulator/{eid}')
        except Exception:
            pass


# Sound card sets and what the game must find in each: YM2203 on the AY ports
# (FM music) and General Sound (effects as samples), each on its own. The pair
# TurboSound FM + NeoGS is what Unreal-NG fits by default.
CARDS = {
    'ZX-MultiSound': ({'zxbus.1': 'multisound', 'zxbus.1.dip': 'ym,saa,gs'}, True, True),
    'TurboSound FM + NeoGS': ({'ay-socket': 'tsfm', 'zxbus.1': 'neogs'}, True, True),
    'TurboSound + NeoGS': ({'ay-socket': 'ts', 'zxbus.1': 'neogs'}, False, True),
    'TurboSound FM': ({'ay-socket': 'tsfm'}, True, False),
    'One AY': ({'ay-socket': 'ay'}, False, False),
}
ONE_AY = {'One AY'}         # no TurboSound: the three-voice streams on the only chip


def card_state(eid, name):
    """-> FM channels sounding per chip, FM part on, General Sound DAC
    samples of the four channels (two left, two right), SSG volumes of the
    two chips (A, B, C each)."""
    _, fm, gs = CARDS[name]
    if name == 'ZX-MultiSound':
        ms = api('GET', f'/emulator/{eid}/state/audio/multisound')
        assert ms['ym']['master_clock_hz'] == 3500000
        chips = [c['fm'] for c in ms['ym']['chips']]
        assert all(c['prescaler'] == 6 for c in chips)
        return ([c['sounding_channels'] for c in chips], not ms['logic']['fm_muted'], [c['sample'] for c in ms['dac']],
                [[ch['volume'] for ch in c['ssg']['channels']] for c in ms['ym']['chips']])
    sounding, fm_on = [0, 0], False
    if fm:
        board = api('GET', f'/emulator/{eid}/state/audio/fm')
        assert all(c['prescaler'] == 6 for c in board['chips'])
        sounding, fm_on = [c['sounding_channels'] for c in board['chips']], board['board']['fm_enabled']
    dac = [c['sample'] for c in api('GET', f'/emulator/{eid}/state/audio/gs')['channels'][:4]] if gs else [128] * 4
    ssg = [[ch['volume'] for ch in api('GET', f'/emulator/{eid}/state/audio/ay/{i}')['channels']] for i in ((0,) if name in ONE_AY else (0, 1))]
    return sounding, fm_on, dac, ssg


def test_cards(name):
    """The same SPG on a TS-Conf with a set of sound cards."""
    slots, fm, gs = CARDS[name]
    print(f'=== Testing TSL-VDAC2 with {name} ===', flush=True)
    res = api('POST', '/emulator/start', {
        'model': 'TSL-VDAC2',
        'ram_power_on': 'zero',
        'symbolic_id': 'buratino-cards',
        'slots': slots,
    })
    eid = res['id']
    try:
        api('POST', f'/emulator/{eid}/pause', {})
        load_res = api('POST', f'/emulator/{eid}/snapshot/load', {'path': str(SPG), 'switch_model': False})
        if isinstance(load_res, dict) and load_res.get('emulator_id') and load_res['emulator_id'] != eid:
            eid = load_res['emulator_id']
        for _ in range(40):
            run_frames(eid, 20)
            if mem_u8(eid, 'tick') >= 4:
                break
        assert mem_u8(eid, 'mode') == 0 and mem_u8(eid, 'track') == 0
        one = name in ONE_AY
        assert mem_u8(eid, 'fmCard') == int(fm) and mem_u8(eid, 'gsOn') == int(gs) and mem_u8(eid, 'ayOne') == int(one), name
        assert mem_read(eid, 'hudSound', 4) == (b'A1A1' if one else (b'FM' if fm else b'AY') + (b'GS' if gs else b'AY'))
        if gs:
            assert mem_read(eid, 'gsHandles', 5) == bytes(range(1, 6)) and mem_u8(eid, 'gsLost') == 0

        def music(frames=400):
            # The title theme: FM channels of both chips, or the voices of both AY
            # (of the only AY on a machine with one).
            seen = [0, 0]
            for _ in range(frames):
                sounding, fm_on, _, ssg = card_state(eid, name)
                assert fm_on == fm, (name, fm_on)
                now = sounding if fm else [sum(v > 0 for v in chip) for chip in ssg]
                seen = [max(a, b) for a, b in zip(seen, now)]
                if min(seen) >= (2 if fm else 1):
                    break
                run_frames(eid, 1)
            return seen

        seen = music()
        assert mem_u8(eid, 'fmOn') == int(fm) and min(seen) >= (2 if fm else 1), (name, seen)
        # Key M: the music stops, key M again: it plays.
        tap_key(eid, 'm')
        assert mem_u8(eid, 'musicOff') == 1
        for _ in range(30):
            run_frames(eid, 1)
            sounding, _, _, ssg = card_state(eid, name)
            assert not any(sounding) and not any(v for chip in ssg for v in chip), (name, sounding, ssg)
        tap_key(eid, 'm')
        assert mem_u8(eid, 'musicOff') == 0
        again = music()
        assert min(again) >= (2 if fm else 1), (name, again)
        # About: the menu tick, with General Sound in a left and a right
        # channel; the barrel organ is an AY stream on the same chips, with
        # the FM part muted by the AY chip selects.
        api('POST', f'/emulator/{eid}/keyboard/press', {'key': 'i'})
        left = right = organ = False
        for i in range(60):
            run_frames(eid, 1)
            if i == 3:
                api('POST', f'/emulator/{eid}/keyboard/release', {'key': 'i'})
            sounding, fm_on, dac, ssg = card_state(eid, name)
            left |= dac[0] != 128 or dac[1] != 128
            right |= dac[2] != 128 or dac[3] != 128
            organ |= any(v for chip in ssg for v in chip)
        assert mem_u8(eid, 'mode') == 5 and mem_u8(eid, 'track') == 8 and mem_u8(eid, 'fmOn') == 0
        assert left == right == gs and organ and not fm_on and not any(sounding), (name, left, right, organ, fm_on, sounding)
        tap_key(eid, '0')               # the second page of About
        assert mem_u8(eid, 'mode') == 5
        tap_key(eid, 'space')
        assert mem_u8(eid, 'mode') == 0 and mem_u8(eid, 'track') == 0
        again = music()
        assert mem_u8(eid, 'fmOn') == int(fm) and min(again) >= (2 if fm else 1), (name, again)
        effect = 'General Sound effect left+right' if gs else 'no General Sound'
        if fm and not gs:
            # An effect during an FM track: saving plays the pickup sound on
            # SSG channel C of the chip whose SSG part the music leaves silent.
            tap_joy(eid, 16)
            tap_joy(eid, 64)
            assert mem_u8(eid, 'mode') == 1 and mem_u8(eid, 'fmOn') == 1
            idle = [0, 0]
            for _ in range(90):
                run_frames(eid, 1)
                idle = [max(a, max(chip)) for a, chip in zip(idle, card_state(eid, name)[3])]
            assert min(idle) == 0, (name, idle)
            chip = idle.index(0)
            api('POST', f'/emulator/{eid}/keyboard/press', {'key': 's'})
            heard = 0
            for i in range(40):
                run_frames(eid, 1)
                if i == 3:
                    api('POST', f'/emulator/{eid}/keyboard/release', {'key': 's'})
                sounding, fm_on, _, ssg = card_state(eid, name)
                assert fm_on and not ssg[chip][0] and not ssg[chip][1], (name, ssg)
                heard = max(heard, ssg[chip][2])
            assert heard and mem_u8(eid, 'hasSave') == 2 and mem_u8(eid, 'fmOn') == 1, (name, heard)
            effect = 'effect on SSG channel C during an FM track'
        assert not gs or mem_u8(eid, 'gsLost') == 0
        if one:
            # Three voices on the only chip at some point of the title theme.
            most = 0
            for _ in range(240):
                run_frames(eid, 1)
                most = max(most, sum(v > 0 for v in card_state(eid, name)[3][0]))
            assert most == 3, (name, most)
            effect = 'three voices on the only AY'
        print(f'  {name} PASSED ({"FM channels" if fm else "AY voices"} sounding {seen}, key M, {effect}, barrel organ on AY)', flush=True)
    finally:
        try:
            api('DELETE', f'/emulator/{eid}')
        except Exception:
            pass


def main():
    env = os.environ.copy()
    env['UNREAL_WEBAPI_PORT'] = str(PORT)
    env['UNREAL_CLI_PORT'] = str(PORT + 1)
    env['UNREAL_MCP_PORT'] = str(PORT + 2)
    proc = subprocess.Popen(
        [str(EXE), '--headless'],
        cwd=str(EXE.parent),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(60):
            try:
                api('GET', '/emulator/models')
                break
            except Exception:
                time.sleep(0.25)
        else:
            raise RuntimeError('Unreal-NG WebAPI did not start')
        for model in () if sys.argv[1:] == ['cards'] else ('TSL-VDAC2', 'TSL-VDAC4'):
            test_model(model)
        for name in CARDS:
            test_cards(name)
    finally:
        proc.terminate()
        try:
            proc.wait(5)
        except Exception:
            proc.kill()


if __name__ == '__main__':
    main()
