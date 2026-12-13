#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Командный интерфейс vsf_tool.

    python -m vsf_tool info    FILE
    python -m vsf_tool blocks  FILE
    python -m vsf_tool list    FILE [--id N] [--nonempty]
    python -m vsf_tool dump    FILE --id N [--sub M]
    python -m vsf_tool decode  FILE [--out out.json]
    python -m vsf_tool encode  MODEL.json --out FILE.vsf
    python -m vsf_tool set     FILE --id N [--sub M] --value V --out NEW.vsf
    python -m vsf_tool diff    A.vsf B.vsf
    python -m vsf_tool verify  FILE
    python -m vsf_tool params  FILE
    python -m vsf_tool gui     [FILE]
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import struct
import sys

from .codec import VsfFile, Record, HeaderPolicy, VsfError
from .decode import describe, one_line, hexdump, setting_name
from . import names as _names
from . import valuefmt
from .validate import check_records
from .version import __version__, APP_NAME


# --------------------------------------------------------------- помощники
def load(path: str) -> VsfFile:
    if not os.path.exists(path):
        die(f'нет файла: {path}')
    try:
        return VsfFile.load(path)
    except VsfError as e:
        die(f'не удалось разобрать {os.path.basename(path)}: {e}')


def die(msg: str, code: int = 2):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def emit(text: str, out: str | None):
    if out:
        with open(out, 'w', encoding='utf-8') as f:
            f.write(text if text.endswith('\n') else text + '\n')
        print(f'записано: {out}')
    else:
        print(text)


def parse_value(text: str, mode: str) -> bytes:
    """Разобрать значение из командной строки в байты."""
    kind = 'string' if mode == 'auto' else mode
    try:
        return valuefmt.encode(kind, text)
    except ValueError as e:
        die(f'не удалось разобрать значение {text!r} как {kind}: {e}')


# --------------------------------------------------------------- команды
def cmd_info(a):
    v = load(a.file)
    st = v.stats()
    problems = v.validate()
    size = len(v.to_bytes())
    lines = [
        f'Файл:            {os.path.basename(a.file)}',
        f'Размер:          {size} байт',
        f'Подпись:         {v.signature.hex(" ")}',
        f'Подпись верна:   {"да" if v.signature_ok() else "НЕТ (содержимое менялось без пересчёта)"}',
        f'Метка:           {v.magic!r}',
        f'Версия (u64 @16):{v.version}',
        f'Записей:         {st["records"]}',
        f'Блоков:          {st["blocks"]}',
        f'Непустых:        {st["non_empty"]}',
        f'Данные:          {st["bytes_in_records"]} байт',
        f'Служебный хвост: {st["trailing"]} байт',
        f'Проверка:        {"OK" if not problems else "; ".join(problems)}',
    ]
    emit('\n'.join(lines), a.out)


def cmd_blocks(a):
    v = load(a.file)
    lines = [f'{"id":>5} {"зап":>4} {"непусто":>7} {"subid":>11} {"size":>8}  название']
    lines.append('-' * 96)
    for rid, recs in v.blocks().items():
        sizes = sorted({r.size for r in recs})
        size_s = str(sizes[0]) if len(sizes) == 1 else f'{sizes[0]}..{sizes[-1]}'
        subs = [r.subid for r in recs]
        sub_s = f'{subs[0]}-{subs[-1]}' if len(subs) > 1 else str(subs[0])
        filled = [r for r in recs if not r.is_empty and not all(c == 0xff for c in r.data)]
        nm = setting_name(rid)
        tail = nm if nm else '→ ' + (one_line(filled[0], 46) if filled else '')
        lines.append(f'{rid:5d} {len(recs):4d} {len(filled):6d} {sub_s:>11} {size_s:>8}  {tail}')
    lines.append('-' * 96)
    lines.append(f'итого блоков: {len(v.blocks())}, записей: {len(v.records)}')
    emit('\n'.join(lines), a.out)


def cmd_list(a):
    v = load(a.file)
    ids = set(a.id) if a.id else None
    lines = [f'{"id":>5} {"sub":>4} {"size":>5}  значение']
    lines.append('-' * 92)
    n = 0
    for r in v.records:
        if ids and r.id not in ids:
            continue
        if a.nonempty and r.is_empty:
            continue
        nm = setting_name(r.id)
        label = f'{nm} | ' if nm else ''
        lines.append(f'{r.id:5d} {r.subid:4d} {r.size:5d}  {label}{one_line(r, 60)}')
        n += 1
    lines.append('-' * 92)
    lines.append(f'записей: {n}')
    emit('\n'.join(lines), a.out)


def cmd_dump(a):
    v = load(a.file)
    if not a.id:
        die('нужен --id N')
    subs = set(a.sub) if a.sub else None
    lines = []
    for r in v.records:
        if r.id not in a.id or (subs is not None and r.subid not in subs):
            continue
        lines.append(f'=== id {r.id}, subid {r.subid}, {r.size} байт ===')
        nm = setting_name(r.id)
        if nm:
            lines.append(f'  настройка: {nm}')
        info = describe(r)
        if info['fields']:
            for f in info['fields']:
                note = f'   ({f["note"]})' if f['note'] else ''
                lines.append(f'  {f["name"]}: {f["value"]}{note}')
        lines.append(f'  данные: {r.data.hex(" ")}')
        lines.extend('  ' + ln for ln in hexdump(r.data))
        lines.append('')
    emit('\n'.join(lines) if lines else f'записи с id {sorted(a.id)} не найдены', a.out)


def cmd_decode(a):
    """выгрузить файл в JSON-модель (для правки и обратной сборки)"""
    v = load(a.file)
    model = {
        'format': 'vega-vsf',
        'signature': v.signature.hex(),
        'version': v.version,
        'magic': v.magic.decode('latin-1'),
        'trailing': v.trailing.hex(),
        'records': [],
    }
    for r in v.records:
        info = describe(r)
        model['records'].append({
            'id': r.id,
            'subid': r.subid,
            'name': setting_name(r.id, marked=False),
            'size': r.size,
            'data_hex': r.data.hex(),
            'decoded': info['fields'],
        })
    text = json.dumps(model, ensure_ascii=False, indent=1)
    if not a.out:
        out = os.path.splitext(a.file)[0] + '.json'
        die(f'укажите --out FILE (например, --out "{out}")')
    emit(text, a.out)


def cmd_encode(a):
    """собрать .vsf из JSON-модели"""
    if not os.path.exists(a.file):
        die(f'нет файла: {a.file}')
    with open(a.file, encoding='utf-8') as f:
        model = json.load(f)
    try:
        sig = bytes.fromhex(model.get('signature', '00' * 8))
        version = int(model.get('version', 92))
        trailing = bytes.fromhex(model.get('trailing', ''))
        recs = [Record(int(r['id']), int(r['subid']), bytes.fromhex(r['data_hex']))
                for r in model['records']]
        v = VsfFile(recs, sig, version, trailing=trailing)
    except (KeyError, ValueError, VsfError) as e:
        die(f'модель некорректна: {e}')
    out = a.out or (os.path.splitext(a.file)[0] + '.vsf')
    v.save(out, _header_policy(a))
    print(f'записано: {out} ({len(v.to_bytes())} байт, {len(v.records)} записей)')


def _header_policy(a) -> HeaderPolicy:
    """--header: recompute (по умолчанию) | preserve | zero | 16 hex-цифр."""
    mode = (getattr(a, 'header', 'recompute') or 'recompute').strip().lower()
    if mode in ('recompute', 'auto', ''):
        return HeaderPolicy()                       # пересчитать
    if mode == 'preserve':
        return HeaderPolicy.preserve()
    if mode == 'zero':
        return HeaderPolicy.zero()
    hexs = mode.replace(' ', '').replace('0x', '')
    if len(hexs) == 16:
        try:
            return HeaderPolicy.explicit(bytes.fromhex(hexs))
        except ValueError:
            pass
    die(f'непонятный --header: {mode} (recompute | preserve | zero | 16 hex-цифр)')


def _print_notes(v, rid: int, sub: int):
    """Напечатать замечания валидатора по изменённой записи.

    Для 3108 проверка требует весь набор флагов GNSS, поэтому берём все записи
    этого id, а не только изменённую.
    """
    notes = check_records([r for r in v.records if r.id == rid])
    for n in notes:
        print(f'  замечание: {n}')


def cmd_add(a):
    """добавить новую запись (новый id или новый subid)"""
    v = load(a.file)
    sub = a.sub if a.sub is not None else 0
    if v.get(a.id, sub) is not None:
        die(f'запись id={a.id} subid={sub} уже есть — для изменения используйте set')
    data = parse_value(a.value, a.type)
    v.add(Record(a.id, sub, data))
    out = a.out or (os.path.splitext(a.file)[0] + '.new.vsf')
    v.save(out, _header_policy(a))

    nm = setting_name(a.id)
    print(f'добавлено: id={a.id} subid={sub}{" (" + nm + ")" if nm else ""}')
    if not nm:
        print('  внимание: такого id нет в таблице известных настроек —')
        print('  устройство/конфигуратор может его проигнорировать')
    print(f'  данные: {data.hex(" ")} ({len(data)} байт)')
    _print_notes(v, a.id, sub)
    print(f'записано: {out} ({len(v.to_bytes())} байт, {len(v.records)} записей)')
    ok = v.signature_ok()
    print(f'  подпись пересчитана: {"верна" if ok else "ОШИБКА"}')


def cmd_remove(a):
    """удалить запись по id (и, если указан, subid)"""
    v = load(a.file)
    sub = a.sub if a.sub is not None else None
    n = v.remove(a.id, sub)
    if not n:
        die(f'нечего удалять: id={a.id}' + (f' subid={sub}' if sub is not None else ''))
    out = a.out or (os.path.splitext(a.file)[0] + '.removed.vsf')
    v.save(out, _header_policy(a))
    nm = setting_name(a.id)
    what = f'id={a.id}' + (f' subid={sub}' if sub is not None else ' (все subid)')
    print(f'удалено записей: {n} — {what}{" (" + nm + ")" if nm else ""}')
    print(f'записано: {out} ({len(v.to_bytes())} байт, {len(v.records)} записей)')


def cmd_set(a):
    """изменить одну запись и сохранить результат"""
    v = load(a.file)
    sub = a.sub if a.sub is not None else 0
    data = parse_value(a.value, a.type)
    existing = v.get(a.id, sub)
    if existing is None and not a.add:
        die(f'записи id={a.id} subid={sub} нет в файле (добавьте --add)')
    v.add(Record(a.id, sub, data))
    out = a.out or (os.path.splitext(a.file)[0] + '.edited.vsf')
    v.save(out, _header_policy(a))
    nm = setting_name(a.id)
    print(f'изменено: id={a.id} subid={sub}{" (" + nm + ")" if nm else ""}')
    print(f'  было : {existing.data.hex(" ") if existing else "—"}')
    print(f'  стало: {data.hex(" ")}')
    _print_notes(v, a.id, sub)
    print(f'записано: {out} ({len(v.to_bytes())} байт)')
    print(f'  подпись пересчитана: {"верна" if v.signature_ok() else "ОШИБКА"}')


def cmd_diff(a):
    va, vb = load(a.file), load(a.file2)
    A = {(r.id, r.subid): r.data for r in va.records}
    B = {(r.id, r.subid): r.data for r in vb.records}
    ka, kb = set(A), set(B)
    only_a, only_b = sorted(ka - kb), sorted(kb - ka)
    both = sorted(ka & kb)
    changed = [k for k in both if A[k] != B[k]]
    lines = [f'A = {os.path.basename(a.file)}  ({len(A)} записей)',
             f'B = {os.path.basename(a.file2)}  ({len(B)} записей)',
             '',
             f'только в A: {len(only_a)}   только в B: {len(only_b)}   '
             f'общих: {len(both)}   изменено: {len(changed)}', '']

    def group(keys):
        g = {}
        for i, s in keys:
            g.setdefault(i, []).append(s)
        return g

    if only_a:
        lines.append('=== только в A ===')
        for i, subs in sorted(group(only_a).items()):
            lines.append(f'  {i} ({setting_name(i, False) or "?"}): {len(subs)} шт., '
                         f'subid {subs[:10]}{"…" if len(subs) > 10 else ""}')
        lines.append('')
    if only_b:
        lines.append('=== только в B ===')
        for i, subs in sorted(group(only_b).items()):
            lines.append(f'  {i} ({setting_name(i, False) or "?"}): {len(subs)} шт., '
                         f'subid {subs[:10]}{"…" if len(subs) > 10 else ""}')
        lines.append('')
    lines.append('=== изменённые значения ===')
    if not changed:
        lines.append('  нет')
    for i, s in changed:
        lines.append(f'[{i}] sub={s} {setting_name(i) or ""}')
        lines.append(f'   A: {A[(i, s)].hex(" ")}')
        lines.append(f'   B: {B[(i, s)].hex(" ")}')
    emit('\n'.join(lines), a.out)


def cmd_verify(a):
    v = load(a.file)
    problems = v.validate()
    out = [f'Файл: {os.path.basename(a.file)}']
    out.append(f'Записей: {len(v.records)}, блоков: {len(v.blocks())}')
    out.append(f'Подпись: {v.signature.hex(" ")}  '
               f'({"верна" if v.signature_ok() else "НЕ верна, ожидалась " + v.signature_expected().hex(" ")})')
    if problems:
        out.append('ПРОБЛЕМЫ:')
        out.extend('  - ' + p for p in problems)
    else:
        out.append('Структура корректна.')
    # проверка значений по правилам из конфигуратора
    notes = check_records(v.records)
    if notes:
        out.append(f'Замечания по значениям: {len(notes)}')
        out.extend('  - ' + p for p in notes[:20])
        if len(notes) > 20:
            out.append(f'  … ещё {len(notes) - 20}')
    else:
        out.append('Значения известных настроек корректны.')
    # проверка round-trip
    try:
        again = VsfFile.from_bytes(v.to_bytes())
        same = len(again.records) == len(v.records) and all(
            x.id == y.id and x.subid == y.subid and x.data == y.data
            for x, y in zip(v.records, again.records))
        out.append(f'Round-trip (разбор → сборка → разбор): {"OK" if same else "РАСХОЖДЕНИЕ"}')
    except VsfError as e:
        out.append(f'Round-trip не удался: {e}')
    emit('\n'.join(out), a.out)


def cmd_sensors(a):
    """Список датчиков из таблицы конфигуратора (номер = subid в 3004)."""
    from . import sensors as S

    needle = (a.find or '').lower()
    rows = [(num, rus, eng) for num, (rus, eng) in sorted(S.SENSORS.items())
            if not needle or needle in rus.lower() or needle in eng.lower()
            or needle == str(num)]
    lines = [f'{"номер":>6}  {"датчик":<34} английское имя', '-' * 78]
    for num, rus, eng in rows:
        lines.append(f'{num:6d}  {rus[:34]:<34} {eng}')
    lines.append('')
    lines.append(f'всего: {len(rows)} из {len(S.SENSORS)}')
    emit('\n'.join(lines), a.out)


def cmd_params(a):
    """Что и как передаётся: блок 3004 по датчикам и параметры CAN (5500)."""
    from . import sensors as S

    v = load(a.file)
    tx = [r for r in v.find(3004)]

    lines = ['Настройки передачи датчиков (3004): subid — номер датчика', '']
    lines.append(f'{"номер":>6}  {"вкл":>3}  {"период":>6}  датчик')
    lines.append('-' * 78)
    on_count = 0
    for r in sorted(tx, key=lambda x: x.subid):
        d = r.data
        if len(d) < 4:
            continue
        num = r.subid
        name = S.name(num) or S.english(num) or '—'
        mark = 'да' if d[0] else ''
        if d[0]:
            on_count += 1
        lines.append(f'{num:6d}  {mark:>3}  {d[1]:6d}  {name}')
    lines.append('-' * 78)
    lines.append(f'датчиков в файле: {len(tx)}, включено: {on_count}')

    can = [r for r in v.find(5500) if r.size >= 12]
    named = []
    for r in sorted(can, key=lambda x: x.subid):
        pid = struct.unpack_from('<H', r.data, 9)[0]
        nul = r.data.find(b'\x00', 11)
        name = r.data[11:nul if nul > 0 else len(r.data)].decode('cp1251', 'replace')
        if name:
            named.append((r.subid, pid, name))
    if named:
        lines += ['', 'Параметры CAN (5500):', '']
        lines.append(f'{"subid":>6}  {"id":>6}  имя')
        lines.append('-' * 78)
        for sub, pid, name in named:
            lines.append(f'{sub:6d}  {pid:6d}  {name}')
        lines.append('-' * 78)
        lines.append(f'именованных параметров: {len(named)}')

    emit('\n'.join(lines), a.out)


def cmd_csv(a):
    v = load(a.file)
    out = a.out or (os.path.splitext(a.file)[0] + '.csv')
    with open(out, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f, delimiter=';')
        w.writerow(['id', 'subid', 'name', 'size', 'hex', 'ascii', 'int', 'float', 'string'])
        for r in v.records:
            asc = ''.join(chr(c) if 32 <= c < 127 else '.' for c in r.data)
            w.writerow([r.id, r.subid, setting_name(r.id, False), r.size,
                        r.data.hex(' '), asc, r.as_int(), r.as_float(), r.as_str() or ''])
    print(f'CSV записан: {out} ({len(v.records)} строк)')


def cmd_find(a):
    v = load(a.file)
    needle = a.text.encode('cp1251', 'replace').lower()
    lines = []
    for r in v.records:
        if needle and needle in r.data.lower():
            lines.append(f'id {r.id}, subid {r.subid}: {one_line(r, 100)}')
    emit('\n'.join(lines) if lines else f'не найдено: {a.text}', a.out)


def cmd_gui(a):
    from .gui import run
    run(a.file)


# --------------------------------------------------------------- парсер
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog='vsf_tool',
        description=f'{APP_NAME} {__version__} — просмотр, декодирование и '
                    f'кодирование файлов настроек Vega (*.vsf)')
    p.add_argument('--version', action='version',
                   version=f'{APP_NAME} {__version__}')
    sub = p.add_subparsers(dest='cmd', required=True)

    def add(name, fn, help_):
        sp = sub.add_parser(name, help=help_)
        sp.set_defaults(func=fn)
        return sp

    sp = add('info', cmd_info, 'краткая информация и проверка файла')
    sp.add_argument('file')
    sp.add_argument('--out')

    sp = add('blocks', cmd_blocks, 'таблица блоков (настроек)')
    sp.add_argument('file')
    sp.add_argument('--out')

    sp = add('list', cmd_list, 'все записи с расшифровкой')
    sp.add_argument('file')
    sp.add_argument('--id', type=int, action='append')
    sp.add_argument('--nonempty', action='store_true')
    sp.add_argument('--out')

    sp = add('dump', cmd_dump, 'hex-дамп записей')
    sp.add_argument('file')
    sp.add_argument('--id', type=int, action='append', required=True)
    sp.add_argument('--sub', type=int, action='append')
    sp.add_argument('--out')

    sp = add('decode', cmd_decode, 'выгрузить в JSON-модель')
    sp.add_argument('file')
    sp.add_argument('--out')

    sp = add('json', cmd_decode, 'то же, что decode (совместимость)')
    sp.add_argument('file')
    sp.add_argument('--out')

    sp = add('encode', cmd_encode, 'собрать .vsf из JSON-модели')
    sp.add_argument('file', help='JSON-модель')
    sp.add_argument('--out')
    sp.add_argument('--header', default='recompute',
                    help='recompute | preserve | zero | 16 hex-цифр')

    sp = add('set', cmd_set, 'изменить одну настройку')
    sp.add_argument('file')
    sp.add_argument('--id', type=int, required=True)
    sp.add_argument('--sub', type=int)
    sp.add_argument('--value', required=True)
    sp.add_argument('--type', default='string',
                    choices=['auto', 'string', 'int', 'u8', 'hex', 'float'])
    sp.add_argument('--add', action='store_true', help='добавить, если записи нет')
    sp.add_argument('--out')
    sp.add_argument('--header', default='recompute',
                    help='recompute | preserve | zero | 16 hex-цифр')

    sp = add('add', cmd_add, 'добавить новую настройку или запись')
    sp.add_argument('file')
    sp.add_argument('--id', type=int, required=True)
    sp.add_argument('--sub', type=int, help='subid (по умолчанию 0)')
    sp.add_argument('--value', required=True)
    sp.add_argument('--type', default='string', choices=list(valuefmt.KINDS) + ['auto'])
    sp.add_argument('--out')
    sp.add_argument('--header', default='recompute',
                    help='recompute | preserve | zero | 16 hex-цифр')

    sp = add('remove', cmd_remove, 'удалить настройку (по id или id+subid)')
    sp.add_argument('file')
    sp.add_argument('--id', type=int, required=True)
    sp.add_argument('--sub', type=int, help='только этот subid (иначе — все)')
    sp.add_argument('--out')
    sp.add_argument('--header', default='recompute',
                    help='recompute | preserve | zero | 16 hex-цифр')

    sp = add('diff', cmd_diff, 'сравнить два файла')
    sp.add_argument('file')
    sp.add_argument('file2')
    sp.add_argument('--out')

    sp = add('verify', cmd_verify, 'проверить структуру и round-trip')
    sp.add_argument('file')
    sp.add_argument('--out')

    sp = add('params', cmd_params, 'параметры 5500 + режим передачи 3004')
    sp.add_argument('file')
    sp.add_argument('--out')

    sp = add('sensors', cmd_sensors, 'таблица датчиков из конфигуратора')
    sp.add_argument('--find', help='фильтр по имени или номеру')
    sp.add_argument('--out')

    sp = add('csv', cmd_csv, 'выгрузить в CSV')
    sp.add_argument('file')
    sp.add_argument('--out')

    sp = add('find', cmd_find, 'поиск по содержимому записей')
    sp.add_argument('file')
    sp.add_argument('--text', required=True)
    sp.add_argument('--out')

    sp = add('gui', cmd_gui, 'графический интерфейс')
    sp.add_argument('file', nargs='?')
    return p


def main(argv=None) -> int:
    # В консоли Python сам отдаёт Unicode (WriteConsoleW), трогать не нужно.
    # А при перенаправлении вывода локаль может быть cp1251 -> переключаем на UTF-8.
    for stream in (sys.stdout, sys.stderr):
        try:
            if not stream.isatty():
                stream.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass
    p = build_parser()
    a = p.parse_args(argv)
    try:
        a.func(a)
    except VsfError as e:
        die(f'ошибка формата: {e}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
