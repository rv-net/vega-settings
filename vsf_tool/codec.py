#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Кодек файлов настроек телематики Vega (*.vsf).

Формат (установлен экспериментально, подтверждён отладочными строками
Vega MT Configurator — «setting id / subid / size / data»):

    смещение  размер  содержимое
    0         8       подпись: TEA-CBC-MAC по всем байтам начиная с 8-го
    8         8       ASCII "SETTINGS"
    16        8       u64, в исследованных файлах = 92 (версия формата)
    24        ...     записи до конца файла

    запись:
    0         2       u16 id      — номер настройки
    2         2       u16 subid   — номер экземпляра настройки
    4         2       u16 size    — длина данных
    6         size    data        — данные (строки — CP1251 с завершающим NUL)

Алгоритм подписи восстановлен (см. signature.py) — она **пересчитывается**
при сохранении, поэтому изменённые файлы остаются валидными.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Iterable

from . import signature

MAGIC = b'SETTINGS'
HEADER_SIZE = 24
REC_HEADER = 6
DEFAULT_VERSION = 92
MAX_FIELD = 0xFFFF


class VsfError(Exception):
    """Ошибка формата или данных."""


@dataclass
class HeaderPolicy:
    """Как поступить с 8-байтовой подписью при записи файла."""
    RECOMPUTE = 'recompute'    # посчитать заново (по умолчанию)
    PRESERVE = 'preserve'      # взять из исходного файла как есть
    ZERO = 'zero'              # обнулить
    EXPLICIT = 'explicit'      # задать вручную

    mode: str = RECOMPUTE
    value: bytes = b''

    @classmethod
    def zero(cls):
        return cls(cls.ZERO)

    @classmethod
    def preserve(cls):
        return cls(cls.PRESERVE)

    @classmethod
    def explicit(cls, value: bytes):
        if len(value) != 8:
            raise VsfError('подпись должна быть ровно 8 байт')
        return cls(cls.EXPLICIT, value)


@dataclass
class Record:
    """Одна запись файла — значение одной настройки."""
    id: int
    subid: int
    data: bytes

    @property
    def size(self) -> int:
        return len(self.data)

    def __post_init__(self):
        if not (0 <= self.id <= MAX_FIELD):
            raise VsfError(f'id вне диапазона u16: {self.id}')
        if not (0 <= self.subid <= MAX_FIELD):
            raise VsfError(f'subid вне диапазона u16: {self.subid}')
        if not isinstance(self.data, (bytes, bytearray)):
            raise VsfError('data должна быть bytes')
        self.data = bytes(self.data)

    # --- удобные представления -------------------------------------------
    @property
    def is_empty(self) -> bool:
        return not any(self.data)

    def as_int(self):
        """целое little-endian без знака (1/2/4/8 байт)"""
        n = len(self.data)
        if n in (1, 2, 4, 8):
            return int.from_bytes(self.data, 'little')
        return None

    def as_float(self):
        if len(self.data) == 4:
            v = struct.unpack('<f', self.data)[0]
            if v == v and abs(v) < 1e12:
                return v
        return None

    def as_str(self, encoding='cp1251'):
        """строка, если данные — одна CP1251-строка, добитая нулями"""
        body = self.data.rstrip(b'\x00')
        if not body:
            return None
        if all(0x20 <= c < 0x7f or 0xc0 <= c <= 0xff or c in (0x09, 0x0a, 0x0d) for c in body):
            return body.decode(encoding, 'replace')
        return None

    def strings(self, minlen=4):
        """все CP1251-строки внутри данных, завершённые нулём"""
        out, cur = [], bytearray()
        for c in self.data:
            if 0x20 <= c < 0x7f or 0xc0 <= c <= 0xff:
                cur.append(c)
                continue
            if c == 0x00 and len(cur) >= minlen:
                out.append(cur.decode('cp1251', 'replace'))
            cur.clear()
        return out

    def __repr__(self):
        return f'Record(id={self.id}, subid={self.subid}, size={self.size})'


class VsfFile:
    """Файл настроек: заголовок + упорядоченный набор записей."""

    def __init__(self, records: Iterable[Record] = (), signature: bytes = b'\0' * 8,
                 version: int = DEFAULT_VERSION, magic: bytes = MAGIC,
                 trailing: bytes = b''):
        self.signature = bytes(signature).ljust(8, b'\0')[:8]
        self.version = version
        self.magic = magic
        self._records: list[Record] = []
        self.trailing = trailing
        # Порядок записей сохраняем как есть: конфигуратор пишет их не всегда
        # по возрастанию id (после 3010 может идти 3002), и пересортировка
        # ломает побайтовое совпадение и подпись.
        for r in records:
            self._records.append(r)

    # ------------------------------------------------------------------ разбор
    @classmethod
    def from_bytes(cls, data: bytes) -> 'VsfFile':
        if len(data) < HEADER_SIZE:
            raise VsfError(f'файл слишком короткий: {len(data)} байт')
        signature = data[0:8]
        magic = data[8:16]
        if magic != MAGIC:
            raise VsfError(f'нет метки {MAGIC!r} по смещению 8: {magic!r}')
        version = struct.unpack_from('<Q', data, 16)[0]

        records: list[Record] = []
        off = HEADER_SIZE
        while off + REC_HEADER <= len(data):
            rid, sub, size = struct.unpack_from('<HHH', data, off)
            end = off + REC_HEADER + size
            if end > len(data):
                raise VsfError(
                    f'запись по смещению {off} выходит за файл: '
                    f'id={rid} subid={sub} size={size}, осталось {len(data) - off - REC_HEADER}')
            if size == 0:
                raise VsfError(f'нулевая длина записи id={rid} subid={sub} по смещению {off}')
            records.append(Record(rid, sub, data[off + REC_HEADER:end]))
            off = end
        return cls(records, signature, version, magic, trailing=data[off:])

    @classmethod
    def load(cls, path: str) -> 'VsfFile':
        with open(path, 'rb') as f:
            return cls.from_bytes(f.read())

    # ------------------------------------------------------------------ запись
    def to_bytes(self, header: HeaderPolicy | None = None) -> bytes:
        """Собрать файл. Подпись по умолчанию считается заново."""
        header = header or HeaderPolicy()

        body = bytearray()
        body += self.magic
        body += struct.pack('<Q', self.version)
        for r in self._records:
            if r.size > MAX_FIELD:
                raise VsfError(f'запись id={r.id} subid={r.subid} слишком велика: {r.size}')
            body += struct.pack('<HHH', r.id, r.subid, r.size)
            body += r.data
        body += self.trailing
        body = bytes(body)

        if header.mode == HeaderPolicy.RECOMPUTE:
            sig = signature.certify(body)
        elif header.mode == HeaderPolicy.PRESERVE:
            sig = self.signature
        elif header.mode == HeaderPolicy.ZERO:
            sig = b'\0' * 8
        else:
            sig = header.value
        return sig + body

    def body_bytes(self) -> bytes:
        """Содержимое файла без первых 8 байт (по нему считается подпись)."""
        return self.to_bytes(HeaderPolicy.preserve())[8:]

    def signature_ok(self) -> bool:
        """Совпадает ли сохранённая подпись с расчётной."""
        return self.signature == signature.certify(self.body_bytes())

    def signature_expected(self) -> bytes:
        """Подпись, которая должна быть у текущего содержимого."""
        return signature.certify(self.body_bytes())

    def save(self, path: str, header: HeaderPolicy | None = None):
        """Записать файл. После записи модель считает себя соответствующей ему."""
        blob = self.to_bytes(header)
        with open(path, 'wb') as f:
            f.write(blob)
        self.signature = blob[:8]

    # --------------------------------------------------------------- доступ
    @property
    def records(self) -> list[Record]:
        return self._records

    def add(self, record: Record):
        """Добавить запись.

        Существующая запись с тем же id/subid заменяется на месте.
        Новая — вставляется в порядке (id, subid), как в файлах от устройства.
        """
        for i, r in enumerate(self._records):
            if r.id == record.id and r.subid == record.subid:
                self._records[i] = record
                return
        key = (record.id, record.subid)
        for i, r in enumerate(self._records):
            if (r.id, r.subid) > key:
                self._records.insert(i, record)
                return
        self._records.append(record)

    def get(self, rid: int, subid: int = 0) -> Record | None:
        for r in self._records:
            if r.id == rid and r.subid == subid:
                return r
        return None

    def find(self, rid: int) -> list[Record]:
        return [r for r in self._records if r.id == rid]

    def remove(self, rid: int, subid: int | None = None) -> int:
        before = len(self._records)
        self._records = [r for r in self._records
                         if not (r.id == rid and (subid is None or r.subid == subid))]
        return before - len(self._records)

    def blocks(self) -> dict[int, list[Record]]:
        """{id: [записи]} в порядке появления"""
        out: dict[int, list[Record]] = {}
        for r in self._records:
            out.setdefault(r.id, []).append(r)
        return out

    # --------------------------------------------------------------- проверки
    def duplicates(self) -> list[tuple[int, int]]:
        seen, dup = set(), []
        for r in self._records:
            k = (r.id, r.subid)
            if k in seen:
                dup.append(k)
            seen.add(k)
        return dup

    def validate(self) -> list[str]:
        problems = []
        if len(self.signature) != 8:
            problems.append('подпись не 8 байт')
        elif not self.signature_ok():
            problems.append('подпись не совпадает с содержимым')
        if self.magic != MAGIC:
            problems.append(f'метка не {MAGIC!r}')
        if not (0 <= self.version < 2 ** 64):
            problems.append('версия вне u64')
        for k in self.duplicates():
            problems.append(f'дубликат записи id={k[0]} subid={k[1]}')
        for r in self._records:
            if r.size > MAX_FIELD:
                problems.append(f'слишком большая запись id={r.id} subid={r.subid}')
        if self.trailing:
            problems.append(f'после последней записи {len(self.trailing)} лишних байт')
        return problems

    def stats(self) -> dict:
        return {
            'records': len(self._records),
            'blocks': len(self.blocks()),
            'bytes_in_records': sum(r.size for r in self._records),
            'non_empty': sum(1 for r in self._records if not r.is_empty),
            'version': self.version,
            'signature': self.signature.hex(),
            'signature_ok': self.signature_ok(),
            'trailing': len(self.trailing),
        }
