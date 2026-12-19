"""Measure horizontal scroll in Android R8's theatre walk against the SPG trace."""
import csv
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image


def strip(path):
    # The upper theatre wall is stationary in world space. Exclude the
    # protagonist, floor and HUD; use the green channel of 24 scanlines.
    with Image.open(path) as image:
        if image.size != (1024, 768) or image.mode != 'RGB':
            raise ValueError(path)
        return np.asarray(image)[16:300:12, :, 1].astype(float)


def track(first):
    # Always match against frame zero so rounding never accumulates.
    # Limit the search around the previous match to avoid repeated tiles.
    width = first.shape[1]
    spectrum = np.fft.rfft(first, 2 * width).conj()
    def energy(a):
        return np.r_[0, np.cumsum((a*a).sum(axis=0))]
    initial = energy(first)

    def displacement(current, previous):
        offsets = np.arange(max(previous-64, -864), min(previous+64, 864)+1)
        left = np.maximum(0, -offsets)
        right = width - np.maximum(0, offsets)
        sq = energy(current)
        cross = np.fft.irfft((np.fft.rfft(current, 2*width)*spectrum).sum(axis=0))
        sse = initial[right]-initial[left]+sq[right+offsets]-sq[left+offsets]-2*cross[offsets]
        mse = np.maximum(sse, 0) / ((right-left)*len(first))
        index = int(np.argmin(mse))
        shift = int(offsets[index])
        if abs(shift-previous) >= 64 or abs(shift) >= 864:
            raise ValueError('Theatre scroll reached the tracking window edge')
        return shift, round(float(np.sqrt(mse[index])), 3)
    return displacement


def measure_walk(folder, out):
    with (out/'walk.csv').open(newline='') as f:
        rows = list(csv.DictReader(f))
    with (folder/'events.csv').open(newline='') as f:
        events = list(csv.DictReader(f))
    with (folder/'frames.csv').open(newline='') as f:
        recorded = list(csv.DictReader(f))
    if [(r['android_png'],r['android_us']) for r in rows] != [(r['png'],r['time_us']) for r in recorded]:
        raise ValueError('The trace does not match the capture')
    find = track(strip(folder/rows[0]['android_png']))
    # Current builds include the odd physical pixel in the trace.
    def camera(row):
        if 'camera_px' in row:
            return int(row['camera_px'])
        return 2*((int(row['hero_x_256'])+2)//4)
    start = camera(rows[0])
    measured = []
    pos = 0
    for row in rows:
        pos, error = find(strip(folder/row['android_png']), pos)
        spg = start-camera(row)
        if len(measured)%60==0:
            if not measured:
                check=track(strip(out/'walk_00000.png'))
            rendered,_=check(strip(out/('walk_'+row['android_png'])),spg)
            assert rendered==spg,(row['android_png'],rendered,spg)
        measured.append([row['android_png'],int(row['android_us']),int(row['spg_frame']),
                         pos,spg,spg-pos,error])
    with (out/'scroll.csv').open('w',newline='') as f:
        log = csv.writer(f)
        log.writerow(['android_png','android_us','spg_frame','android_px','spg_px',
                      'spg_minus_android_px','green_rmse'])
        log.writerows(measured)
    first = next(item for item in measured if item[3])
    first_port = next(item for item in measured if item[4])
    result = dict(first_touch_us=int(events[0]['time_us']),
                  same_position_frames=sum(item[5]==0 for item in measured),
                  compared_frames=len(measured),
                  first_android_move_us=first[1],first_spg_move_sample_us=first_port[1],
                  max_match_rmse=max(item[6] for item in measured),
                  max_abs_px=max(abs(item[5]) for item in measured),
                  mean_abs_px=round(sum(abs(item[5]) for item in measured)/len(measured),3),
                  after_release=[])
    for i, event in enumerate(events):
        if int(event['down']):
            continue
        end = int(events[i+1]['time_us']) if i+1<len(events) else measured[-1][1]+1
        row = next(item for item in reversed(measured) if item[1] < end)
        result['after_release'].append(dict(button=event['button'],png=row[0],
                                            android_px=row[3],spg_px=row[4],delta_px=row[5]))
    (out/'scroll.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


if __name__ == '__main__':
    digest = hashlib.sha256(Path('Build/Buratino_VDAC2_4.spg').read_bytes()).hexdigest()
    for lang in ['ru','en']:
        out = Path('Build/frames/android_R8')/lang
        if json.loads((out/'comparison.json').read_text())['spg_sha256'] != digest:
            raise ValueError('Run compare_android.py for the current SPG first')
        print(lang, measure_walk(Path('assets/reference/android_R8')/lang/'11_walk',out))
