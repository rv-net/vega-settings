#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Генерирует build\\version_info.txt — ресурс версии для PyInstaller.

Чтобы в свойствах exe были «Версия файла» и «Продукт», а не пустота.
"""
import os
import sys

# Скрипт лежит в tools\, а build\ и пакет — в корне репозитория.
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)

from vsf_tool.version import APP_NAME, __version__, COPYRIGHT  # noqa: E402

parts = [int(p) for p in __version__.split('.')]
while len(parts) < 4:
    parts.append(0)
v = tuple(parts[:4])

TEMPLATE = f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={v},
    prodvers={v},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable(
        '040904B0',
        [StringStruct('CompanyName', '{APP_NAME}'),
         StringStruct('FileDescription', '{APP_NAME} — просмотр и правка файлов настроек Vega (*.vsf)'),
         StringStruct('FileVersion', '{__version__}'),
         StringStruct('InternalName', 'VegaSettings'),
         StringStruct('LegalCopyright', '{COPYRIGHT}'),
         StringStruct('OriginalFilename', 'VegaSettings.exe'),
         StringStruct('ProductName', '{APP_NAME}'),
         StringStruct('ProductVersion', '{__version__}')])
    ]),
    VarFileInfo([VarStruct('Translation', [0x0409, 1200])])
  ]
)
"""

out = os.path.join(HERE, 'build', 'version_info.txt')
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, 'w', encoding='utf-8') as f:
    f.write(TEMPLATE)
print(f'{out} - version {__version__}')

