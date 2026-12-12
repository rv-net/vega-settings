#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Обновляет docs/NAMES.md — таблицу расшифрованных id из vsf_tool/names.py."""
import os
import sys

# Скрипт лежит в tools\, а пакет и docs\ — в корне репозитория.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
from vsf_tool import names as N  # noqa: E402

dst = os.path.join('docs', 'NAMES.md')
lines = ['# Расшифровка id настроек', '',
         f'Всего: **{len(N.NAMES)}** id, из них уверенно — {len(N.CONFIDENT)}.', '',
         'Источник: `CSystemDataObj::fillSettingsNames()` из конфигураторов Vega.',
         'Часть имён снята точно (по вызовам `addSettingName` с явными id в',
         'Android-сборке), часть — эвристикой по Windows-сборке и помечена «(?)».', '',
         '| id | настройка | уверенность |', '|---:|---|---|']
for rid in sorted(N.NAMES):
    mark = 'да' if rid in N.CONFIDENT else 'предположительно'
    lines.append(f'| {rid} | {N.NAMES[rid]} | {mark} |')
open(dst, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
print(f'{len(N.NAMES)} rows -> {os.path.abspath(dst)}')


