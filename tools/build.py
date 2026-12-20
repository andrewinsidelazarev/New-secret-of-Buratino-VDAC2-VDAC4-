"""Unified build and verification pipeline for Buratino: New Secret (TS-Conf + VDAC2/VDAC4)."""
import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PY = Path(r'C:\Users\andre\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe')
EXTRA_PYTHONPATH = [
    str(ROOT / '.deps'),
    r'E:\zx\R-Type VDAC2\Build\PythonDeps',
    r'E:\zx\R-Type VDAC2\Source\Tools',
]


def run_step(py, env, script):
    print(f'\n>>> {script}', flush=True)
    subprocess.run([py, str(ROOT / 'tools' / script)], cwd=ROOT, env=env, check=True)


def main():
    ap = argparse.ArgumentParser(description='Build and verify Buratino_VDAC2_4.spg')
    ap.add_argument('--fast', action='store_true', help='Skip slow Slot1 Verilator and Unreal-NG suites')
    ap.add_argument('--assets', action='store_true', help='Rebuild video.bin and music*.bin before story/assemble')
    ap.add_argument('--reference', type=Path, help='Compare the SPG with the PNG frames listed in this CSV')
    ap.add_argument('--android', action='store_true', help='Compare the built SPG with the timestamped RU and EN captures')
    ap.add_argument('--route', action='store_true', help='Find and replay a route using only Kempston input')
    args = ap.parse_args()

    py = str(DEFAULT_PY) if DEFAULT_PY.exists() else sys.executable
    env = os.environ.copy()
    env['PYTHONUTF8'] = '1'
    (ROOT / 'Build').mkdir(exist_ok=True)
    existing = [p for p in env.get('PYTHONPATH', '').split(os.pathsep) if p]
    env['PYTHONPATH'] = os.pathsep.join(EXTRA_PYTHONPATH + existing)

    steps = ['video.py', 'music.py', 'fm_music.py', 'effects.py']
    steps += ['story.py', 'assemble.py', 'verify.py', 'frames.py', 'sound_check.py', 'check.py', 'finale_check.py']
    if args.route:
        steps += ['playthrough.py', 'replay.py']
    if args.android:
        steps.append('compare_android.py')
    if not args.fast:
        steps += ['slot1.py', 'unreal_ng_test.py']

    for script in steps:
        run_step(py, env, script)
    if args.reference:
        subprocess.run([py, str(ROOT / 'tools' / 'frames.py'), '--reference', str(args.reference.resolve())],
                       cwd=ROOT, env=env, check=True)
    print('\nALL STEPS PASSED ->', ROOT / 'Build' / 'Buratino_VDAC2_4.spg')


if __name__ == '__main__':
    main()
