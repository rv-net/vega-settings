#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Человекочитаемое декодирование записей .vsf.

Общие правила (проверены на реальных файлах):
  * строки — CP1251 с завершающим NUL;
  * одиночный байт — флаг/перечисление;
  * 1/2/4/8 байт — целое little-endian, 4 байта могут быть float.

Отдельные декодеры для блоков, устройство которых удалось установить:
  3001 — адреса серверов: char[34] («хост:порт» через NUL) + u8 тип сервера
  3002 — APN
  3004 — настройки передачи датчиков: [включено][период][поле 2][флаг]
  4001 — параметр сценария: u16 id, f32 коэффициент, u8 флаг, u8 номер
  5001…5150 — однобайтовые флаги/типы (МФВ и т. п.)
  5070 — BLE имя
  5499 — наименование группы CAN-датчиков
  5500 — параметр CAN: тип, u16 id, имя CP1251, int32 и f32 в хвосте

Разметка 3001/3004/4001/5500 получена двумя независимыми способами:
дизассемблированием конфигуратора (структура SettingData_t, проверка
size == 0x54 для 5500) и байтовой картой по 384 записям реальных дампов —
всегда нулевые смещения считаются резервом, остальные несут данные.
"""
from __future__ import annotations

import struct
from typing import Any

from .codec import Record
from . import names as _names
from . import canframes
from . import sensormeta
from . import sensors


def setting_name(rid: int, marked: bool = True) -> str:
    return _names.name(rid, marked)


# ---------------------------------------------------------------- блоки
# Номера протоколов обмена — из списка конфигуратора Vega MT Configurator
# 1.28.46 (порядок строк в его таблице; VEGA=3 и WIALON COMBINE=5 совпали
# с тем, что видно в файле, сохранённом самим конфигуратором).
PROTOCOLS = {
    0: 'Выключен',
    1: 'EGTS',
    2: 'WIALON IPS',
    3: 'VEGA',
    4: 'NDTP',
    5: 'WIALON COMBINE',
    6: 'UDP WIALON COMBINE',
    7: 'TACHO ARM',
    8: 'NAVIS-TRACK',
    9: 'EGTS LIGHT 1',
    10: 'EGTS LIGHT 2',
    11: 'SMART_FLEET_V2',
    12: 'CTRACK',
}


PIN_STATES = {1: 'PIN не используется', 2: 'PIN используется'}


def _decode_3005(rec: Record) -> list[dict]:
    """4 байта: идентификатор терминала на сервере (u32)."""
    d = rec.data
    if len(d) < 4:
        return []
    return [{'name': 'идентификатор терминала',
             'value': struct.unpack_from('<I', d, 0)[0],
             'note': 'отдельный для каждого сервера'}]


def _decode_3006(rec: Record) -> list[dict]:
    """1 байт: состояние PIN для сервера.

    По файлам конфигуратора: 1 — галочка «Использовать PIN» снята,
    2 — установлена (и тогда в 3007 лежит сам PIN).
    """
    if not rec.data:
        return []
    v = rec.data[0]
    return [{'name': 'PIN', 'value': v, 'note': PIN_STATES.get(v, 'неизвестное состояние')}]


def _decode_3007(rec: Record) -> list[dict]:
    """PIN-код авторизации на сервере — строка с завершающим NUL."""
    d = rec.data
    pin = d.split(b'\x00', 1)[0].decode('cp1251', 'replace')
    return [{'name': 'PIN-код', 'value': pin,
             'note': 'задан' if pin else 'не задан'}]


def _decode_3301(rec: Record) -> list[dict]:
    """12 байт: широта и долгота (f32) и радиус в метрах (u32).

    Проверено на геозоне из файла конфигуратора: координаты попадают в
    допустимые диапазоны, радиус целый.
    """
    d = rec.data
    if len(d) < 12:
        return []
    lat, lon, radius = struct.unpack_from('<ffI', d, 0)
    fields = [
        {'name': 'широта', 'value': round(lat, 6), 'note': 'градусы'},
        {'name': 'долгота', 'value': round(lon, 6), 'note': 'градусы'},
        {'name': 'радиус', 'value': radius, 'note': 'метры'},
    ]
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        fields.append({'name': 'внимание', 'value': 'координаты вне диапазона',
                       'note': 'возможно, не geozone'})
    return fields


def _decode_3251(rec: Record) -> list[dict]:
    """PIN-код доступа к устройству — строка с завершающим NUL."""
    pin = rec.data.split(b'\x00', 1)[0].decode('cp1251', 'replace')
    return [{'name': 'PIN-код', 'value': pin, 'note': 'задан' if pin else 'не задан'}]


def _decode_3253(rec: Record) -> list[dict]:
    """Авторизованный телефон — строка до 14 байт с завершающим NUL."""
    phone = rec.data.split(b'\x00', 1)[0].decode('cp1251', 'replace')
    return [{'name': 'телефон', 'value': phone,
             'note': 'пусто — слот свободен' if not phone else ''}]


def _delay_ms(header: int) -> int:
    """Задержка кадра из заголовка строки: биты 2..11, шаг 10 мс."""
    return ((header >> 2) & 0x3FF) * 10


def can_script_rows(data: bytes) -> list[dict]:
    """Четыре строки CAN-скрипта: разметка 5502.

    Запись: имя (16 байт), байт 16 — тип фрейма и «запустить следующий»,
    четыре строки по 15 байт с 17-го, байт 77 — количество повторов.

    Строка: u16 заголовок (биты 0..1 — интерфейс, 2..11 — задержка/10,
    12..15 — DLC), u32 CAN ID, u8 количество, 8 байт данных.
    """
    rows = []
    for i in range(4):
        base = 17 + i * 15
        if base + 15 > len(data):
            break
        header = int.from_bytes(data[base:base + 2], 'little')
        can_id = int.from_bytes(data[base + 2:base + 6], 'little')
        rows.append({
            'bus': (header & 3) + 1,
            'delay': _delay_ms(header),
            'dlc': header >> 12,
            'can_id': can_id,
            'count': data[base + 6],
            'data': data[base + 7:base + 15],
        })
    return rows


def decode_can_script(data: bytes) -> dict:
    """Имя, тип фрейма, повторы и строки CAN-скрипта."""
    head = data[16] if len(data) > 16 else 0
    return {
        'name': data[:16].split(b'\x00')[0].decode('cp1251', 'replace').strip(),
        'frame_type': (head >> 5) & 3,
        'chain_next': bool(head & 0x80),
        'repeat': data[77] if len(data) > 77 else 0,
        'rows': can_script_rows(data),
    }


def _decode_5502(rec: Record) -> list[dict]:
    """CAN-скрипт: имя, тип фрейма, повторы и четыре кадра."""
    script = decode_can_script(rec.data)
    types = {1: 'Standard', 2: 'Extended'}
    fields = [
        {'name': 'скрипт', 'value': script['name'] or '—', 'note': ''},
        {'name': 'повторов', 'value': script['repeat'], 'note': ''},
        {'name': 'тип фрейма', 'value': types.get(script['frame_type'], str(script['frame_type'])),
         'note': 'запустить следующий' if script['chain_next'] else ''},
    ]
    for i, row in enumerate(script['rows'], 1):
        if not row['can_id'] and not any(row['data']) and not row['count']:
            continue
        meaning = canframes.explain(row['can_id'], row['data'])
        note = row['data'].hex(' ')
        if meaning:
            note = f'{note}   — {meaning}'
        fields.append({
            'name': f'кадр {i}',
            'value': (f'CAN{row["bus"]}, ID {row["can_id"]:03X}, '
                      f'{row["delay"]} мс, DLC {row["dlc"]}, ×{row["count"]}'),
            'note': note,
        })
    summary = canframes.summarize(script['rows'])
    if summary:
        fields.append({'name': 'что делает', 'value': summary, 'note': ''})
    return fields


def _decode_3001(rec: Record) -> list[dict]:
    """35 байт: адреса (до 32 байт), период связи u16 и протокол.

    Разметка уточнена по файлу, сохранённому самим конфигуратором
    (conn.vsf): в интерфейсе выставили «период 9» и протокол
    WIALON COMBINE — в файле это байты 32..33 (09 00) и байт 34 (05)
    у первого сервера, у остальных 00 00 и 03 (VEGA).
    """
    d = rec.data
    if len(d) < 2:
        return []
    body = d[:32] if len(d) >= 35 else d[:-1]
    strings = [p.decode('cp1251', 'replace') for p in body.split(b'\x00') if p]
    fields = [
        {'name': 'адрес 1', 'value': strings[0] if strings else '',
         'note': '«хост:порт»'},
    ]
    if len(strings) > 1:
        fields.append({'name': 'адрес 2', 'value': strings[1],
                       'note': 'резервный «хост:порт»'})
    for i, extra in enumerate(strings[2:], start=3):
        fields.append({'name': f'адрес {i}', 'value': extra, 'note': ''})
    if len(d) >= 35:
        period = struct.unpack_from('<H', d, 32)[0]
        proto = d[34]
        fields.append({'name': 'период связи, мин', 'value': period,
                       'note': '0 — не выходить на связь по таймеру'})
        fields.append({'name': 'протокол', 'value': proto,
                       'note': PROTOCOLS.get(proto, 'неизвестный')})
    return fields


def _decode_3004(rec: Record) -> list[dict]:
    """4 байта: [включено][период][поле 2][флаг].

    subid — номер датчика из таблицы конфигуратора (см. vsf_tool/sensors.py).
    """
    d = rec.data
    fields = []
    rus = sensors.name(rec.subid)
    eng = sensors.english(rec.subid)
    if rus or eng:
        title = rus or eng
        note = eng if rus and eng != rus else ''
        meta = sensormeta.describe(rec.subid)
        if meta:
            note = (note + '   ' if note else '') + f'по профилю vega-ha: {meta}'
        fields.append({'name': 'датчик', 'value': title, 'note': note})
    if len(d) < 4:
        return fields
    fields += [
        {'name': 'включено', 'value': d[0], 'note': '0/1'},
        {'name': 'период', 'value': d[1], 'note': '0, 200, 231'},
        {'name': 'поле 2', 'value': d[2], 'note': '0 или 3'},
        {'name': 'флаг 2', 'value': d[3], 'note': '0/1'},
    ]
    return fields


SCENARIO_COMPARISONS = {0: 'стали меньше', 1: 'стали больше',
                         2: 'изменились', 3: 'стали равны'}


def decode_scenario(data: bytes) -> dict:
    """Разметка 4001: два условия, режим «все/любое», действия и скрипт.

    Условие (8 байт): u16 номер датчика, f32 порог, u8 сравнение.
    Байт 7 — бит 0 «выполнять все условия». Действия: 42 выход включить,
    43 секунды, 44 выход выключить, 45 секунды. Байт 49: старшие биты —
    номер CAN-скрипта (1…8), младшие — флаги.
    """
    out = {'conditions': [], 'match': 'any', 'on': 0, 'on_s': 0,
           'off': 0, 'off_s': 0, 'slot': None, 'flags': 0}
    if len(data) < 50:
        return out
    for off in (0, 8):
        sid, value, cmp_code = struct.unpack_from('<HfB', data, off)
        out['conditions'].append({'sensor': sid, 'value': round(value, 6),
                                  'comparison': cmp_code} if sid else None)
    out['match'] = 'all' if data[7] & 1 else 'any'
    out['flags'] = data[7] & ~1
    out['on'], out['on_s'] = data[42], data[43]
    out['off'], out['off_s'] = data[44], data[45]
    selector = data[49] >> 2
    out['slot'] = selector - 1 if selector else None
    return out


def _decode_4001(rec: Record) -> list[dict]:
    """Сценарий: условия, режим, действия и CAN-скрипт."""
    sc = decode_scenario(rec.data)
    fields = []
    for i, cond in enumerate(sc['conditions'], 1):
        if cond is None:
            continue
        name = sensors.name(cond['sensor']) or sensors.english(cond['sensor'])
        title = name or f'датчик {cond["sensor"]}'
        fields.append({
            'name': f'условие {i}',
            'value': f'{title} {SCENARIO_COMPARISONS.get(cond["comparison"], cond["comparison"])} '
                     f'{cond["value"]:g}',
            'note': '',
        })
    if len(sc['conditions']) > 1 and any(sc['conditions']):
        fields.append({'name': 'режим', 'value': 'все условия' if sc['match'] == 'all'
                       else 'любое условие', 'note': ''})
    if sc['on'] or sc['on_s']:
        fields.append({'name': 'выход включить',
                       'value': f'№{sc["on"]}' + (f' на {sc["on_s"]} с' if sc['on_s'] else ''),
                       'note': ''})
    if sc['off'] or sc['off_s']:
        fields.append({'name': 'выход выключить',
                       'value': f'№{sc["off"]}' + (f' на {sc["off_s"]} с' if sc['off_s'] else ''),
                       'note': ''})
    if sc['slot'] is not None:
        fields.append({'name': 'CAN-скрипт', 'value': f'слот {sc["slot"] + 1}', 'note': ''})
    if sc['flags']:
        fields.append({'name': 'прочие флаги', 'value': sc['flags'], 'note': ''})
    return fields


def _decode_5500(rec: Record) -> list[dict]:
    """84 байта: тип записи, id параметра CAN, имя, коэффициент.

    Разметка снята по байтовой карте 384 записей: смещения, которые всегда
    нулевые, — это резерв, остальные несут данные.
    """
    d = rec.data
    if len(d) < 12:
        return []
    pid = struct.unpack_from('<H', d, 9)[0]
    nul = d.find(b'\x00', 11)
    end = nul if nul > 0 else min(len(d), 41)
    nm = d[11:end].decode('cp1251', 'replace')
    fields = [
        {'name': 'тип записи', 'value': d[0], 'note': '8 или 9'},
        {'name': 'включено', 'value': d[1], 'note': '0/1'},
        {'name': 'id параметра', 'value': pid, 'note': '2800, 2805, 2913 …'},
        {'name': 'имя', 'value': nm, 'note': 'CP1251, до 30 байт'},
    ]
    if len(d) >= 9:
        fields.insert(2, {'name': 'тип данных', 'value': d[8], 'note': '1..8'})
    if len(d) >= 69:
        fields.append({'name': 'int32 @65', 'value': struct.unpack_from('<i', d, 65)[0],
                       'note': '-1, 3, 7'})
    if len(d) >= 77:
        f = struct.unpack_from('<f', d, 73)[0]
        fields.append({'name': 'коэффициент', 'value': round(f, 6),
                       'note': '0.1, 1.0'})
    return fields


def _decode_3255(rec: Record) -> list[dict]:
    """18 байт: строка PIN-кода (до 17 байт с NUL) + u8 флаг."""
    d = rec.data
    if len(d) < 2:
        return []
    nul = d.find(b'\x00')
    end = nul if nul > 0 else max(len(d) - 1, 1)
    pin = d[:end].decode('cp1251', 'replace')
    fields = [{'name': 'PIN-код', 'value': pin, 'note': 'строка до 17 байт'}]
    if len(d) >= 18:
        fields.append({'name': 'флаг', 'value': d[17], 'note': 'в наблюдавшихся 1'})
    return fields


def _decode_5504(rec: Record) -> list[dict]:
    """Настройки обходчика иммобилайзера: 17 байт.

    Тип и 14 символов идентификатора автомобиля — это VIN без первых трёх
    знаков (WMI), записанный двумя половинами по 7 символов в обратном
    порядке: VIN WVWZZZ1JZXW000001 даёт «W000001ZZZ1JZX». Обходчику нужен VIN,
    чтобы представляться автомобилю ключом. Последние два байта пока без
    назначения.
    """
    d = rec.data
    if len(d) < 2:
        return []
    kind = d[0]
    body = d[1:15] if len(d) >= 15 else d[1:]
    text = body.decode('cp1251', 'replace')
    fields = [
        {'name': 'тип', 'value': kind, 'note': 'у наблюдавшихся = 3'},
        {'name': 'идентификатор', 'value': text, 'note': f'{len(body)} символов'},
    ]
    halves = (text[:7], text[7:14])
    if len(text) >= 14 and all(ch.isalnum() for ch in text[:14]):
        joined = halves[1] + halves[0]
        fields.append({
            'name': 'похоже на VIN',
            'value': joined,
            'note': 'VIN без первых трёх знаков; половины в записи переставлены',
        })
    if len(d) > 15:
        tail = d[15:]
        fields.append({'name': 'хвост', 'value': tail.hex(' '),
                       'note': f'u16 = {int.from_bytes(tail, "little")}'})
    return fields


SPECIAL = {
    3001: _decode_3001,
    3004: _decode_3004,
    3005: _decode_3005,
    3006: _decode_3006,
    3007: _decode_3007,
    3251: _decode_3251,
    3253: _decode_3253,
    3255: _decode_3255,
    3301: _decode_3301,
    4001: _decode_4001,
    5500: _decode_5500,
    5502: _decode_5502,
    5504: _decode_5504,
}


def describe(rec: Record) -> dict[str, Any]:
    """Полное описание записи для GUI/JSON."""
    info: dict[str, Any] = {
        'id': rec.id,
        'subid': rec.subid,
        'name': setting_name(rec.id),
        'size': rec.size,
        'hex': rec.data.hex(' '),
        'fields': [],
        'kind': 'binary',
        'value': None,
    }

    fn = SPECIAL.get(rec.id)
    if fn:
        info['fields'] = fn(rec)
        info['kind'] = 'structured'
        return info

    # однобайтовые флаги (5001…5150 и прочие одиночные)
    if rec.size == 1:
        info['kind'] = 'byte'
        info['value'] = rec.data[0]
        info['fields'] = [{'name': 'значение', 'value': rec.data[0], 'note': ''}]
        return info

    s = rec.as_str()
    if s is not None:
        info['kind'] = 'string'
        info['value'] = s
        info['fields'] = [{'name': 'строка', 'value': s, 'note': 'CP1251'}]
        return info

    i = rec.as_int()
    if i is not None:
        f = rec.as_float()
        info['kind'] = 'int'
        info['value'] = i
        info['fields'] = [{'name': f'u{rec.size * 8}', 'value': i, 'note': ''}]
        if f is not None:
            info['fields'].append({'name': 'f32', 'value': round(f, 6), 'note': ''})
        return info

    strings = rec.strings()
    info['value'] = rec.data.hex(' ')
    return info


def one_line(rec: Record, width: int = 60) -> str:
    """Краткое описание для списков."""
    info = describe(rec)
    if info['kind'] == 'structured':
        parts = []
        for f in info['fields']:
            v = f['value']
            if isinstance(v, list):
                v = ', '.join(v)
            parts.append(f"{f['name']}={v}")
        txt = '; '.join(parts)
    elif info['kind'] == 'string':
        txt = repr(info['value'])
    elif info['kind'] == 'byte':
        txt = str(info['value'])
    elif info['kind'] == 'int':
        txt = str(info['value'])
    else:
        txt = '<двоичные данные>'
    if len(txt) > width:
        txt = txt[:width - 1] + '…'
    return txt


def hexdump(data: bytes, width: int = 16) -> list[str]:
    out = []
    for o in range(0, len(data), width):
        chunk = data[o:o + width]
        asc = ''.join(chr(c) if 32 <= c < 127 else
                      (chr(c) if 0xc0 <= c <= 0xff else '.') for c in chunk)
        out.append(f'{o:04x}  {chunk.hex(" "):<{width * 3 - 1}}  |{asc}|')
    return out





