#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Генерирует vsf_names.py из id_names.txt (id -> имя настройки).

Помечает «уверенные» имена (константа id найдена рядом со строкой в функции
fillSettingsNames, расстояние <= 30 байт) и «предположительные» (дальше).
"""

import os
import sys

# Скрипт лежит в tools/, а id_names.txt и пакет — в корне репозитория.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
# Ручные уточнения там, где содержимое файла подтверждает конкретное имя
# (строки «Адрес сервера %1», «APN для СИМ-карты %1» в exe есть, но константа
#  id рядом с ними в коде не попала под эвристику).
OVERRIDES = {
    3001: 'Адрес сервера',
    3002: 'APN для СИМ-карты',
    3004: 'Настройки передачи датчиков',
}

# Имена, снятые точно — из CSystemDataObj::fillSettingsNames() в Android-сборке
# (вызовы addSettingName с явными id; см. signature_tests/fillnames.py).
EXACT = {
    3003: 'Коды запроса баланса СИМ-карт',
    3005: 'Серийные номера устройств (для протокола NDTP)',
    3006: 'Флаги использования PIN-кодов серверов',
    3007: 'PIN-коды авторизации на серверах',
    3253: 'Авторизованные телефоны',
    3254: 'Авторизованные ключи',
    3301: 'Геозоны',
    3351: 'Импульсные входы',
    3352: 'Частотные входы',
    3354: 'Датчики уровня топлива',
    3356: 'Датчики температуры',
    3357: 'Датчики зажигания',
    3367: 'Цифровые входы',
    3371: 'Мультифункциональные входы',
    4001: 'Сценарии',
}

rows = []
with open(os.path.join('tools', 'id_names.txt'), encoding='utf-8') as f:
    for line in f:
        parts = line.rstrip('\n').split('\t')
        if len(parts) < 3:
            continue
        rid, dist, name = int(parts[0]), int(parts[1]), parts[2]
        if rid in EXACT:
            dist, name = 0, EXACT[rid]
        elif rid in OVERRIDES:
            dist, name = 0, OVERRIDES[rid]
        rows.append((rid, dist, name))

present = {r for r, _, _ in rows}
for rid, nm in list(EXACT.items()) + list(OVERRIDES.items()):
    if rid not in present:
        rows.append((rid, 0, nm))
rows.sort()

lines = ['# -*- coding: utf-8 -*-',
         '"""Восстановленная таблица «id настройки -> человеческое имя».',
         '',
         'Источник: строки в Vega Configurator 1.28.46 x64.exe, функция',
         'CSystemDataObj::fillSettingsNames() (0x2afb20..0x2be02e), рядом с которыми',
         'в коде стоит константа id. Восстановлено эвристически (xref на строку +',
         'ближайшая константа 3000..6000), поэтому часть имён приблизительна.',
         '',
         'CONFIDENT — id, для которых имя подтверждено близким расположением',
         'константы (<= 30 байт) либо содержимым файла; остальные — предположительные.',
         '"""',
         '',
         'NAMES = {']
for rid, dist, name in rows:
    safe = name.replace('\\', '\\\\').replace('"', '\\"')
    lines.append(f'    {rid}: "{safe}",')
lines.append('}')
lines.append('')
conf = [rid for rid, dist, _ in rows if dist <= 30]
lines.append('CONFIDENT = {')
for i in range(0, len(conf), 12):
    lines.append('    ' + ', '.join(str(x) for x in conf[i:i + 12]) + ',')
lines.append('}')
lines.append('')
lines.append('')
lines.append('def name(rid, with_mark=False):')
lines.append('    """Имя настройки или пустая строка."""')
lines.append('    n = NAMES.get(rid, "")')
lines.append('    if n and with_mark and rid not in CONFIDENT:')
lines.append('        return n + " (?)"')
lines.append('    return n')

open('vsf_tool/names.py', 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
print(f'{len(rows)} names, {len(conf)} confident -> vsf_tool/names.py')


