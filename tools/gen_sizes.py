#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Собирает наблюдаемые размеры записей по всем дампам -> vsf_tool/sizes.py.

Размеры из конфигуратора статически не вытащить (таблица строится в рантайме),
зато по файлам видно: у большинства настроек размер один и тот же всегда, а у
некоторых зависит от subid. Это и есть эмпирическая проверка длины.
"""
import glob
import os
import re
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from vsf_tool.codec import VsfFile  # noqa: E402

SOURCES = sorted(glob.glob(os.path.join(os.path.dirname(ROOT), '*.vsf')))


def anon(name):
    """Убрать из имени файла длинные числа (IMEI и подобное)."""
    return re.sub(r'\d{6,}', 'ID', name)

by_key = defaultdict(set)      # (id, subid) -> {size}
by_id = defaultdict(set)       # id -> {size}
one_byte = defaultdict(set)    # id (всегда 1 байт) -> {значение}
files = []
for path in SOURCES:
    try:
        vsf = VsfFile.load(path)
    except Exception as e:      # noqa: BLE001
        print(f'пропуск {os.path.basename(path)}: {e}')
        continue
    files.append(os.path.basename(path))
    for rec in vsf.records:
        by_key[(rec.id, rec.subid)].add(rec.size)
        by_id[rec.id].add(rec.size)
        if rec.size == 1:
            one_byte[rec.id].add(rec.data[0])

# значения — только для настроек, которые всегда 1 байт
value_sets = {rid: tuple(sorted(vals)) for rid, vals in one_byte.items()
              if by_id[rid] == {1}}

lines = [
    '# -*- coding: utf-8 -*-',
    '"""Наблюдаемые размеры записей (сгенерировано tools/gen_sizes.py).',
    '',
    f'Источники ({len(files)} файлов, имена обезличены):',
]
for f in files:
    lines.append(f'  * {anon(f)}')
lines += [
    '',
    'SIZES_BY_ID — размеры, встречавшиеся у настройки: если набор из одного',
    'числа, значит во всех файлах размер одинаковый и его можно проверять.',
    'SIZES_BY_KEY — то же для пар (id, subid), где размер зависит от экземпляра',
    '(например, у 3109 поля по 1 и по 2 байта).',
    '"""',
    '',
    f'FILES = {[anon(x) for x in files]!r}',
    '',
    'SIZES_BY_ID = {',
]
for rid in sorted(by_id):
    sizes = tuple(sorted(by_id[rid]))
    lines.append(f'    {rid}: {sizes},')
lines += ['}', '', 'SIZES_BY_KEY = {']
for key in sorted(by_key):
    sizes = tuple(sorted(by_key[key]))
    lines.append(f'    {key}: {sizes},')
lines += ['}', '', '# значения, встречавшиеся у однобайтовых настроек', 'VALUE_SETS = {']
for rid in sorted(value_sets):
    lines.append(f'    {rid}: {value_sets[rid]!r},')
lines += ['}', '']

dst = os.path.join(ROOT, 'vsf_tool', 'sizes.py')
with open(dst, 'w', encoding='utf-8', newline='\n') as f:
    f.write('\n'.join(lines))

stable = sum(1 for v in by_id.values() if len(v) == 1)
print(f'файлов: {len(files)}, id: {len(by_id)}, с единственным размером: {stable}')
print(f'записано: {dst}')

print()
print('id с несколькими размерами (зависят от subid):')
for rid in sorted(by_id):
    if len(by_id[rid]) > 1:
        print(f'  {rid}: {sorted(by_id[rid])}')



