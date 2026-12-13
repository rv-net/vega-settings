# -*- coding: utf-8 -*-
"""Преобразование значения настройки в байты и обратно.

Общее для CLI и GUI, чтобы обе части понимали одинаковые типы:
    string — строка CP1251 + завершающий NUL
    int    — целое little-endian минимальной длины
    u8     — ровно один байт
    hex    — байты из hex-строки
    float  — IEEE-754 одинарной точности
"""
from __future__ import annotations

import struct

KINDS = ('string', 'int', 'u8', 'hex', 'float')


def encode(kind: str, text: str) -> bytes:
    """Строка -> байты. Бросает ValueError, если значение не разбирается."""
    if kind == 'string':
        return text.encode('cp1251', 'replace') + b'\x00'
    if kind == 'hex':
        s = text.replace(' ', '').replace('0x', '').replace(',', '')
        if len(s) % 2:
            raise ValueError('hex-строка должна иметь чётное число цифр')
        return bytes.fromhex(s)
    if kind == 'u8':
        v = int(text, 0)
        if not 0 <= v <= 0xFF:
            raise ValueError('значение не влезает в 1 байт (0…255)')
        return bytes([v])
    if kind == 'int':
        v = int(text, 0)
        if v < 0:
            raise ValueError('отрицательные числа — через тип hex или float')
        n = max(1, (v.bit_length() + 7) // 8)
        return v.to_bytes(n, 'little')
    if kind == 'float':
        return struct.pack('<f', float(text.replace(',', '.')))
    raise ValueError(f'неизвестный тип: {kind}')


def to_text(kind: str, data: bytes) -> str:
    """Байты -> строка для показа в редакторе."""
    if kind == 'string':
        # только первая строка: у структур дальше идут другие поля
        return data.split(b'\x00', 1)[0].decode('cp1251', 'replace')
    if kind == 'hex':
        return data.hex(' ')
    if kind == 'u8':
        return str(data[0]) if data else ''
    if kind == 'int':
        return str(int.from_bytes(data, 'little')) if data else ''
    if kind == 'float':
        if len(data) == 4:
            return f'{struct.unpack("<f", data)[0]:g}'
        return ''
    return data.hex(' ')

