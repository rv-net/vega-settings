#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Скачивает колёса для PyInstaller напрямую с PyPI и распаковывает их в build/pylib.

pip в этом окружении зависает на разрешении зависимостей (медленный индекс),
поэтому качаем конкретные wheel-файлы по JSON API и просто распаковываем.
"""
import json
import os
import sys
import time
import urllib.request
import zipfile

# Скрипт лежит в tools\, а build\ — в корне репозитория.
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)
WHEELS = os.path.join(HERE, 'build', 'wheels')
PYLIB = os.path.join(HERE, 'build', 'pylib')
os.makedirs(WHEELS, exist_ok=True)
os.makedirs(PYLIB, exist_ok=True)

PACKAGES = [
    'pyinstaller',
    'pyinstaller-hooks-contrib',
    'altgraph',
    'packaging',
    'pefile',
    'pywin32-ctypes',
    'setuptools',
]

BAD = ('manylinux', 'musllinux', 'macosx', 'aarch64', 'arm64', 'i686',
       'win32.whl', 'cp37', 'cp38', 'cp39', 'cp310', 'cp311', 'pp3')


def pick_wheel(files):
    """выбрать подходящий wheel: для Windows x64 / универсальный"""
    cands = []
    for f in files:
        name = f['filename']
        if not name.endswith('.whl'):
            continue
        if any(b in name for b in BAD):
            continue
        if not name.endswith(('none-any.whl', 'none-win_amd64.whl',
                              'py2.py3-none-any.whl', 'py3-none-any.whl')):
            # допускаем cp312-win_amd64
            if 'cp312' not in name or 'win_amd64' not in name:
                continue
        cands.append(f)
    if not cands:
        return None
    # предпочитаем win_amd64 с cp312, иначе universal
    cands.sort(key=lambda f: (0 if 'win_amd64' in f['filename'] else 1,
                              f['filename']))
    return cands[0]


def fetch(url, dst, tries=3):
    if os.path.exists(dst) and os.path.getsize(dst) > 0:
        return os.path.getsize(dst)
    for attempt in range(1, tries + 1):
        try:
            with urllib.request.urlopen(url, timeout=90) as r, open(dst, 'wb') as f:
                while True:
                    chunk = r.read(65536)
                    if not chunk:
                        break
                    f.write(chunk)
            return os.path.getsize(dst)
        except Exception as e:
            print(f'  attempt {attempt}: {e}', flush=True)
            time.sleep(2)
    raise RuntimeError(f'не удалось скачать {url}')


def main():
    for pkg in PACKAGES:
        print(f'[{pkg}] looking up PyPI...', flush=True)
        with urllib.request.urlopen(f'https://pypi.org/pypi/{pkg}/json', timeout=90) as r:
            meta = json.load(r)
        files = meta['urls'] or []
        if not files:
            ver = meta['info']['version']
            files = meta['releases'][ver]
        wheel = pick_wheel(files)
        if not wheel:
            print(f'  !! no wheel for {pkg} (version {meta["info"]["version"]})', flush=True)
            continue
        dst = os.path.join(WHEELS, wheel['filename'])
        size = fetch(wheel['url'], dst)
        print(f'  {wheel["filename"]}  {size / 1024:.0f} KB', flush=True)

    print('\nunpacking into build/pylib ...', flush=True)
    for name in sorted(os.listdir(WHEELS)):
        if not name.endswith('.whl'):
            continue
        with zipfile.ZipFile(os.path.join(WHEELS, name)) as z:
            z.extractall(PYLIB)
        print(f'  + {name}', flush=True)

    boot = os.path.join(PYLIB, 'PyInstaller', 'bootloader', 'Windows-64bit-intel')
    ok = os.path.isdir(boot) and os.path.exists(os.path.join(boot, 'run.exe'))
    print(f'\nbootloader present: {ok}')


if __name__ == '__main__':
    sys.exit(main())

