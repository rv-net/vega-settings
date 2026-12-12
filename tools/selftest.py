#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Самопроверка: побайтовый round-trip, JSON-модель, правка значения.

    python selftest.py [file.vsf ...]

Без аргументов берёт все *.vsf из текущей папки, а если их нет — из родительской
(там обычно лежат дампы настроек).
"""
import glob
import json
import os
import struct
import sys
import tempfile

# Скрипт лежит в tools/, а пакет и данные — в корне репозитория.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from vsf_tool.codec import VsfFile, Record
from vsf_tool.cli import main as cli_main

ok = fail = 0


def check(name, cond, detail=''):
    global ok, fail
    if cond:
        ok += 1
        print(f'  OK   {name}')
    else:
        fail += 1
        print(f'  FAIL {name} {detail}')


def check_file(path):
    print(f'\n=== {os.path.basename(path)} ===')
    raw = open(path, 'rb').read()
    v = VsfFile.load(path)

    # 1. сборка из разобранной модели должна дать те же байты
    rebuilt = v.to_bytes()
    check('побайтовая пересборка', rebuilt == raw,
          f'(разница {len(rebuilt) - len(raw):+d} байт)')

    # 2. размеры сходятся аналитически
    calc = 24 + sum(6 + r.size for r in v.records)
    check('24 + Σ(6+size) == размер файла', calc == len(raw), f'({calc} vs {len(raw)})')

    # 3. повторный разбор даёт ту же модель
    v2 = VsfFile.from_bytes(rebuilt)
    check('повторный разбор', [(r.id, r.subid, r.data) for r in v.records] ==
          [(r.id, r.subid, r.data) for r in v2.records])

    # 4. через JSON-модель
    model = {
        'format': 'vega-vsf',
        'signature': v.signature.hex(),
        'version': v.version,
        'magic': v.magic.decode('latin-1'),
        'trailing': v.trailing.hex(),
        'records': [{'id': r.id, 'subid': r.subid, 'data_hex': r.data.hex()}
                    for r in v.records],
    }
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8') as f:
        json.dump(model, f, ensure_ascii=False)
        jpath = f.name
    out_vsf = jpath + '.vsf'
    cli_main(['encode', jpath, '--out', out_vsf])
    check('JSON → .vsf побайтово', open(out_vsf, 'rb').read() == raw)
    os.unlink(jpath)
    os.unlink(out_vsf)

    # 5. правка одной записи
    edited = jpath + '.edited.vsf'
    target = next((r for r in v.records if r.size == 1), v.records[0])
    new_val = bytes([(target.data[0] + 1) & 0xFF]) if target.size == 1 else b'X\x00'
    cli_main(['set', path, '--id', str(target.id), '--sub', str(target.subid),
              '--value', new_val.hex(), '--type', 'hex', '--out', edited])
    ve = VsfFile.load(edited)
    got = ve.get(target.id, target.subid)
    check('правка применилась', got is not None and got.data == new_val,
          f'(id={target.id} sub={target.subid})')
    check('число записей не изменилось', len(ve.records) == len(v.records))
    same_others = all(
        a.data == b.data for a, b in zip(v.records, ve.records)
        if (a.id, a.subid) != (target.id, target.subid))
    check('остальные записи не тронуты', same_others)
    check('подпись пересчитана', ve.signature != v.signature,
          '(должна измениться вместе с содержимым)')
    check('подпись правленого файла верна', ve.signature_ok(),
          f'(в файле {ve.signature.hex()} , ожидалась {ve.signature_expected().hex()})')
    check('размер файла тот же', os.path.getsize(edited) ==
          len(raw) - target.size + len(new_val))
    os.unlink(edited)

    # 6. подпись исходного файла сходится с расчётной
    check('подпись исходника верна', v.signature_ok(),
          f'(в файле {v.signature.hex()} , ожидалась {v.signature_expected().hex()})')


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            if not stream.isatty():
                stream.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass
    files = sys.argv[1:] or sorted(glob.glob('*.vsf'))
    if not files:
        files = sorted(glob.glob(os.path.join('..', '*.vsf')))
    if not files:
        print('нет .vsf файлов (ни в текущей, ни в родительской папке)')
        return 1
    for f in files:
        check_file(f)
    print(f'\nитого: OK {ok}, FAIL {fail}')
    return 0 if fail == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())

