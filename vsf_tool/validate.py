# -*- coding: utf-8 -*-
"""Проверка корректности значений перед записью в файл.

Правила взяты из самого конфигуратора — из
``SaveFileSettingsVerificator::internalVerify()`` (Android-сборка,
смещение 0x109b04). Там для каждой настройки перед записью выполняются
проверки, и их тексты уцелели в бинарнике:

  * «Неправильный формат адреса сервера, например: 127.0.0.1:1234 или
    localhost:1234» — вместе с регуляркой ``([-a-zA-Z0-9.]+)(:)([0-9]{1,5})``;
  * «Некорректная настройка используемых навигационных систем. Должна быть
    включена хотя бы одна система позиционирования.»;
  * «…QZSS и SBASS могут быть включены только совместно с GPS.»;
  * «…Нельзя одновременно использовать системы Glonass и BeiDou.»;
  * «…"Minimum Elevation for a GNSS satellite to be used in NAV, deg" должна
    быть меньше или равна 90 градусам.»;
  * «…"Number of satellites required to have C/N0 above cnoThresh…" должна быть
    меньше или равна 16.»;
  * «…"Satellite Elevation Mask, deg" должна быть меньше или равна 90 градусам.»;
  * «…"Minimum SNR threshold of used satellites, dBHz". Допустимые значения:
    0, 9-37.».

Ожидаемые размеры записей тоже оттуда: перед обращением к настройке код грузит
``mov w1, #id`` и ``mov w4, #size`` (3001 -> 35, 3006 -> 1, 3108 -> 1 × 6,
3109 -> 1 и 2).

Проверки не блокируют работу: файл можно собрать и с замечаниями — это
предупреждения, а не запрет.
"""
from __future__ import annotations

import re

from .codec import Record
from .sizes import SIZES_BY_ID, SIZES_BY_KEY, FILES as SIZE_SOURCES

# id -> (допустимые размеры, человеческое имя для сообщения)
SIZES: dict[int, tuple[tuple[int, ...], str]] = {
    3001: ((35,), 'адрес сервера'),
    3005: ((4,), 'идентификатор терминала'),
    3251: ((5,), 'PIN-код доступа'),
    3253: ((14,), 'авторизованный телефон'),
    3301: ((12,), 'геозона'),
    3006: ((1,), 'признак использования PIN'),
    3007: ((5,), 'PIN-код сервера'),
    3004: ((4,), 'настройки передачи датчиков'),
    3108: ((1,), 'флаги навигационных систем'),
    3255: ((18,), 'PIN-код доступа'),
    4001: ((50,), 'параметр сценария'),
    5500: ((84,), 'параметр CAN'),
}

# 6 подряд идущих флагов GNSS: subid 0..5
GNSS_FIRST, GNSS_LAST = 3108, 3108
GNSS_SYSTEMS = ['GPS', 'Glonass', 'Galileo', 'BeiDou', 'QZSS', 'SBASS']

# Регулярка из Windows-сборки конфигуратора:
#   ([-a-zA-Z0-9.]+)(:)([0-9]{1,5})(&sim[1-2])
# последняя группа — необязательный выбор СИМ-карты.
SERVER_RE = re.compile(r'^([-a-zA-Z0-9.]+):([0-9]{1,5})(&sim[12])?$')

# 3109: диапазоны из сообщений верификатора. Сопоставление subid -> поле пока
# не подтверждено (в дампах 3109 — это набор из 1- и 2-байтовых полей),
# поэтому здесь только справка, проверка не выполняется.
GNSS_FILTER_LIMITS = {
    'угол места, град': (0, 90),
    'спутников для fix': (0, 16),
    'маска возвышения, град': (0, 90),
    'SNR, dBHz': (9, 37),          # либо 0
}


def _check_3001(rec: Record) -> list[str]:
    out = []
    # адреса занимают первые 32 байта; дальше период (u16) и протокол (u8)
    body = rec.data[:32] if rec.size >= 35 else rec.data
    for part in body.split(b'\x00'):
        if not part:
            continue
        text = part.decode('cp1251', 'replace')
        m = SERVER_RE.match(text)
        if not m:
            out.append(f'адрес сервера {text!r}: ожидается «хост:порт», '
                       f'например 127.0.0.1:1234 или localhost:1234 '
                       f'(можно с &sim1/&sim2 на конце)')
            continue
        port = int(m.group(2))
        if not 1 <= port <= 65535:
            out.append(f'адрес сервера {text!r}: порт {port} вне 1..65535')
    return out


def _check_3108(flags: dict[int, int]) -> list[str]:
    """Правила GNSS: хотя бы одна система, QZSS/SBASS только с GPS,
    Glonass и BeiDou не вместе."""
    out = []
    on = {name: bool(flags.get(i, 0)) for i, name in enumerate(GNSS_SYSTEMS)}
    if not any(on[s] for s in ('GPS', 'Glonass', 'Galileo', 'BeiDou')):
        out.append('должна быть включена хотя бы одна система позиционирования '
                   '(GPS, Glonass, Galileo или BeiDou)')
    if on['QZSS'] and not on['GPS']:
        out.append('QZSS может быть включена только совместно с GPS')
    if on['SBASS'] and not on['GPS']:
        out.append('SBASS может быть включена только совместно с GPS')
    if on['Glonass'] and on['BeiDou']:
        out.append('нельзя одновременно использовать Glonass и BeiDou')
    return out


def check_records(records: list[Record]) -> list[str]:
    """Проверить набор записей; вернуть список замечаний."""
    out: list[str] = []

    gnss: dict[int, int] = {}
    for rec in records:
        # размер: сначала по правилам, вытащенным из кода
        rule = SIZES.get(rec.id)
        known = False
        if rule:
            allowed, what = rule
            known = True
            if rec.size not in allowed:
                out.append(f'id {rec.id} ({what}), subid {rec.subid}: '
                           f'размер {rec.size}, ожидается {" или ".join(map(str, allowed))}')
        # затем по наблюдениям: проверяем только те настройки, у которых размер
        # во всех файлах одинаковый; переменную длину (имена, списки) не трогаем
        if not known:
            seen = SIZES_BY_ID.get(rec.id)
            if seen and len(seen) == 1 and rec.size not in seen:
                out.append(f'id {rec.id}, subid {rec.subid}: размер {rec.size}, '
                           f'а в наблюдавшихся файлах всегда '
                           f'{next(iter(seen))}')

        # содержимое
        if rec.id == 3001:
            out.extend(f'id 3001 subid {rec.subid}: {m}' for m in _check_3001(rec))
        elif rec.id == 3108 and rec.size >= 1:
            gnss[rec.subid] = rec.data[0]
    if gnss:
        out.extend(_check_3108(gnss))
    return out


def check_edit(vsf, rid: int, subid: int, data: bytes) -> list[str]:
    """Замечания по значению, которое собираются записать.

    Проверяется весь набор записей с подменой редактируемой — иначе правила,
    которым нужен контекст (флаги GNSS), не увидят соседей.
    """
    records = [r for r in (getattr(vsf, 'records', None) or [])
               if not (r.id == rid and r.subid == subid)]
    records.append(Record(rid, subid, data))
    return check_records(records)


def expected_size(rid: int) -> int | None:
    """Ожидаемый размер записи, если он известен."""
    rule = SIZES.get(rid)
    return rule[0][0] if rule else None


def summarize(problems: list[str], limit: int = 5) -> str:
    """Короткая строка для сообщения пользователю."""
    if not problems:
        return ''
    head = '; '.join(problems[:limit])
    if len(problems) > limit:
        head += f' … ещё {len(problems) - limit}'
    return head


