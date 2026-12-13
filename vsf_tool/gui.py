#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Графический интерфейс vsf_tool (Tkinter).

Запуск:  python -m vsf_tool gui [FILE]
     или python vsf_gui.pyw [FILE]
"""
from __future__ import annotations

import json
import os
import struct
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .codec import VsfFile, Record, HeaderPolicy, VsfError
from .decode import PROTOCOLS, describe, hexdump, setting_name, one_line
from . import valuefmt
from . import sensors
from .hints import hint_for, suggest_kind
from .validate import check_records, check_edit, expected_size
from .version import __version__, APP_NAME, HOMEPAGE

APP_TITLE = f'{APP_NAME} {__version__} — просмотр и правка *.vsf'


_PREFIX_NOW = 'Сейчас:'.ljust(len('будет записано: '))
_PREFIX_AFTER = 'будет записано: '


def _make_preview(parent, background: str):
    """Строка предпросмотра: умеет красить изменённые байты зелёным."""
    view = tk.Text(parent, height=2, width=60, wrap='word', font=('Consolas', 9),
                   foreground='#444', background=background,
                   relief='flat', borderwidth=0, highlightthickness=0)
    view.tag_configure('changed', foreground='#0a6b2d',
                        background='#d8f0dd')
    view.configure(state='disabled')
    return view


def _show_preview(view, prefix: str, data, tail: str = '', original: bytes = b''):
    """Показать предпросмотр, подсветив байты, отличные от исходных."""
    view.configure(state='normal')
    view.delete('1.0', 'end')
    view.insert('end', prefix)
    if data is not None:
        start_index = len(prefix)
        for i, byte in enumerate(data):
            text = f'{byte:02x}'
            offset = start_index + i * 3
            view.insert('end', text)
            if i >= len(original) or original[i] != byte:
                view.tag_add('changed', f'1.0+{offset}c', f'1.0+{offset + 2}c')
            if i != len(data) - 1:
                view.insert('end', ' ')
    view.insert('end', tail)
    # высота по содержимому: считаем по реальной ширине поля, иначе хвост
    # строки (размер в байтах) уезжает за нижнюю границу и не виден
    total = len(prefix) + (3 * len(data) if data else 0) + len(tail)
    per_line = max(20, int(view.cget('width')))
    lines = (total + per_line - 1) // per_line
    view.configure(height=max(1, min(9, lines)))
    view.configure(state='disabled')


class ValueDialog(tk.Toplevel):
    """Диалог правки значения одной записи.

    Для 3001 показывает отдельную форму (адрес, резервный адрес, тип сервера):
    это структура фиксированной длины, и редактировать её hex-строкой неудобно.
    Для остальных настроек — общий ввод с подсказкой и проверкой на лету.
    """

    def __init__(self, master, record: Record, vsf: VsfFile | None = None):
        super().__init__(master)
        self.title(f'Правка: id={record.id}, subid={record.subid}')
        self.resizable(True, False)
        self.result: bytes | None = None
        self.record = record
        self.vsf = vsf
        self.hint = hint_for(record.id, record.subid)
        self._notes: list[str] = []
        # '3001' — форма адреса сервера, 'geo' — форма геозоны, иначе общий ввод
        self.special = None
        if record.id == 3001 and record.size == 35:
            self.special = '3001'
        elif record.id == 3301 and record.size == 12:
            self.special = 'geo'
        elif record.id == 3004 and record.size == 4:
            self.special = '3004'
        elif record.id == 5500 and record.size == 84:
            self.special = 'can'
        elif record.id == 5502 and record.size == 82:
            self.special = 'can_script'
        elif record.id == 4001 and record.size == 50:
            self.special = 'scenario'
        elif record.id == 5504 and record.size == 17:
            self.special = 'bypass'

        self._undo_stack = []
        self._undo_prev = {}
        self._undo_guard = False
        self.bind('<Control-z>', lambda e: (self.undo(), 'break')[1])

        style = ttk.Style(self)
        style.configure('Changed.TEntry', foreground='#1a7f37')

        body = ttk.Frame(self, padding=12)
        body.pack(fill='both', expand=True)
        body.columnconfigure(1, weight=1)

        nm = setting_name(record.id, marked=False) or f'id {record.id}'
        ttk.Label(body, text=f'{nm}   ·   id {record.id}, subid {record.subid}',
                  font=('Segoe UI', 10, 'bold')).grid(
            row=0, column=0, columnspan=3, sticky='w', pady=(0, 6))

        if self.hint.text:
            ttk.Label(body, text=self.hint.text, foreground='#555', wraplength=470,
                      justify='left').grid(row=1, column=0, columnspan=3,
                                           sticky='w', pady=(0, 2))

        ttk.Label(body, text='Сейчас:', foreground='#777').grid(
            row=2, column=0, sticky='nw')
        self.current = _make_preview(body, self.cget('background'))
        self.current.grid(row=2, column=1, columnspan=2, sticky='w', padx=(8, 0))
        _show_preview(self.current, '', record.data,
                      f'   ({len(record.data)} байт)', record.data)

        if self.special == '3001':
            self._build_3001(body, 3)
        elif self.special == 'geo':
            self._build_3301(body, 3)
        elif self.special == '3004':
            self._build_3004(body, 3)
        elif self.special == 'can':
            self._build_5500(body, 3)
        elif self.special == 'can_script':
            self._build_5502(body, 3)
        elif self.special == 'scenario':
            self._build_4001(body, 3)
        elif self.special == 'bypass':
            self._build_5504(body, 3)
        else:
            self._build_generic(body, 3)

        self.status = ttk.Label(body, text='', foreground='#444', wraplength=520,
                                justify='left')
        self.status.grid(row=12, column=0, columnspan=3, sticky='w', pady=(10, 0))
        ttk.Label(body, text='будет записано:', foreground='#777').grid(
            row=13, column=0, sticky='nw', pady=(4, 0))
        self.preview = _make_preview(body, self.cget('background'))
        self.preview.grid(row=13, column=1, columnspan=2, sticky='w',
                          padx=(8, 0), pady=(4, 0))

        btns = ttk.Frame(body)
        btns.grid(row=14, column=0, columnspan=3, sticky='e', pady=(14, 0))
        ttk.Button(btns, text='Отмена', command=self.destroy).pack(side='right', padx=4)
        ttk.Button(btns, text='Сохранить', command=self._ok).pack(side='right')

        self.transient(master)
        self.grab_set()
        self._refresh()

    # ---------------------------------------------------------------- формы
    def _build_3001(self, body, row):
        """Форма адреса сервера: два адреса, период связи и протокол."""
        data = self.record.data
        text = data[:32]
        parts = text.split(b'\x00')
        addr1 = parts[0].decode('cp1251', 'replace') if parts else ''
        addr2 = parts[1].decode('cp1251', 'replace') if len(parts) > 1 else ''
        period = struct.unpack_from('<H', data, 32)[0] if len(data) >= 35 else 0
        proto = data[34] if len(data) >= 35 else 3

        ttk.Label(body, text='Адрес 1:').grid(row=row, column=0, sticky='w', pady=(12, 0))
        self.addr1 = tk.StringVar(value=addr1)
        ttk.Entry(body, textvariable=self.addr1, width=44).grid(
            row=row, column=1, columnspan=2, sticky='we', padx=8, pady=(12, 0))

        ttk.Label(body, text='Адрес 2:', foreground='#555').grid(
            row=row + 1, column=0, sticky='w', pady=(6, 0))
        self.addr2 = tk.StringVar(value=addr2)
        ttk.Entry(body, textvariable=self.addr2, width=44).grid(
            row=row + 1, column=1, columnspan=2, sticky='we', padx=8, pady=(6, 0))
        ttk.Label(body, text='резервный, можно оставить пустым', foreground='#999').grid(
            row=row + 2, column=1, sticky='w', padx=8)

        ttk.Label(body, text='Период связи, мин:').grid(
            row=row + 3, column=0, sticky='w', pady=(8, 0))
        self.period = tk.StringVar(value=str(period))
        self._attach_uint(ttk.Entry(body, textvariable=self.period, width=8), 65535).grid(
            row=row + 3, column=1, sticky='w', padx=8, pady=(8, 0))
        ttk.Label(body, text='0 — не выходить на связь по таймеру', foreground='#999').grid(
            row=row + 3, column=2, sticky='w', pady=(8, 0))

        ttk.Label(body, text='Протокол:').grid(row=row + 4, column=0, sticky='w',
                                              pady=(8, 0))
        self.proto = tk.StringVar(
            value=f'{proto} — {PROTOCOLS.get(proto, "неизвестный")}')
        proto_names = [f'{num} — {name}' for num, name in sorted(PROTOCOLS.items())]
        self.proto_box = ttk.Combobox(body, textvariable=self.proto, width=30,
                                      state='readonly', values=proto_names)
        self.proto_box.grid(row=row + 4, column=1, sticky='w', padx=8, pady=(8, 0))
        ttk.Label(body, text='номера протоколов — как в конфигураторе',
                  foreground='#999').grid(row=row + 4, column=2, sticky='w', pady=(8, 0))

        self._error = ''
        for var in (self.addr1, self.addr2, self.period, self.proto):
            self._track_undo(var)
            var.trace_add('write', lambda *_: self._refresh())
        self.entry = None

    def _build_generic(self, body, row):
        ttk.Label(body, text='Тип значения:').grid(row=row, column=0, sticky='w',
                                                  pady=(12, 0))
        is_text = self.record.as_str() is not None
        kind = suggest_kind(self.record.id, self.record.size, is_text=is_text)
        # у структуры фиксированного размера текст не переживёт обратное
        # кодирование — предлагаем hex, он точен всегда
        if expected_size(self.record.id) is not None and not is_text \
                and not self.hint.choices:
            kind = 'hex'
        self.kind = tk.StringVar(value=kind)
        kinds = ttk.Combobox(body, textvariable=self.kind, state='readonly',
                             values=['string', 'int', 'u8', 'hex', 'float'], width=12)
        kinds.grid(row=row, column=1, sticky='w', pady=(12, 0), padx=8)
        kinds.bind('<<ComboboxSelected>>', lambda e: self._prefill())

        ttk.Label(body, text='Значение:').grid(row=row + 1, column=0, sticky='w',
                                              pady=(8, 0))
        self.value = tk.StringVar()
        self.entry = ttk.Entry(body, textvariable=self.value, width=48)
        self.entry.grid(row=row + 1, column=1, columnspan=2, sticky='we',
                        pady=(8, 0), padx=8)

        self.choice = None
        if self.hint.choices:
            self.choice = ttk.Combobox(
                body, state='readonly', width=46,
                values=[label for _v, label in self.hint.choices])
            self.choice.grid(row=row + 2, column=1, columnspan=2, sticky='we',
                             pady=(4, 0), padx=8)
            self.choice.bind('<<ComboboxSelected>>', self._on_choice)
            ttk.Label(body, text='(или введите вручную выше)', foreground='#999').grid(
                row=row + 3, column=1, sticky='w', padx=8)

        want = expected_size(self.record.id)
        self.pad_var = tk.BooleanVar(value=want is not None)
        if want is not None:
            ttk.Checkbutton(body, text=f'дополнить нулями до {want} байт',
                            variable=self.pad_var,
                            command=self._refresh).grid(
                row=row + 4, column=1, columnspan=2, sticky='w', padx=8)

        self.value.trace_add('write', lambda *_: self._refresh())
        self._prefill()
        if self.entry:
            self.entry.focus_set()
            self.entry.select_range(0, 'end')

    # ------------------------------------------------------------- значение
    def _on_choice(self, _event=None):
        if not self.choice:
            return
        idx = self.choice.current()
        if 0 <= idx < len(self.hint.choices):
            self.value.set(self.hint.choices[idx][0])

    def _prefill(self):
        self.value.set(valuefmt.to_text(self.kind.get(), self.record.data))

    def _raw(self):
        """Данные ровно как введены, без автодополнения."""
        if self.special == '3001':
            return self._encode_3001()
        if self.special == 'geo':
            return self._encode_3301()
        if self.special == '3004':
            return self._encode_3004()
        if self.special == 'can':
            return self._encode_5500()
        if self.special == 'can_script':
            return self._encode_5502()
        if self.special == 'scenario':
            return self._encode_4001()
        if self.special == 'bypass':
            return self._encode_5504()
        try:
            return valuefmt.encode(self.kind.get(), self.value.get())
        except ValueError:
            return None

    def _build_3004(self, body, row):
        """Форма передачи датчика: имя датчика и четыре поля."""
        d = self.record.data
        rus = sensors.name(self.record.subid)
        eng = sensors.english(self.record.subid)
        title = rus or eng or f'датчик {self.record.subid}'
        ttk.Label(body, text=f'Датчик: {title}',
                  font=('Segoe UI', 10, 'bold')).grid(
            row=row, column=0, columnspan=3, sticky='w', pady=(10, 0))
        if eng and eng != rus:
            ttk.Label(body, text=eng, foreground='#777').grid(
                row=row + 1, column=0, columnspan=3, sticky='w')

        ttk.Label(body, text='Передавать:').grid(row=row + 2, column=0, sticky='w',
                                                pady=(10, 0))
        self.on_flag = tk.StringVar(value=str(d[0] if d else 0))
        ttk.Combobox(body, textvariable=self.on_flag, state='readonly', width=18,
                     values=['0 — нет', '1 — да']).grid(
            row=row + 2, column=1, sticky='w', padx=8, pady=(10, 0))

        ttk.Label(body, text='Период:').grid(row=row + 3, column=0, sticky='w',
                                            pady=(6, 0))
        self.period_3004 = tk.StringVar(value=str(d[1] if len(d) > 1 else 0))
        self._attach_uint(ttk.Entry(body, textvariable=self.period_3004, width=10), 255).grid(
            row=row + 3, column=1, sticky='w', padx=8, pady=(6, 0))
        ttk.Label(body, text='0, 200, 231', foreground='#999').grid(
            row=row + 3, column=2, sticky='w')

        ttk.Label(body, text='Поле 2:').grid(row=row + 4, column=0, sticky='w',
                                            pady=(6, 0))
        self.f2 = tk.StringVar(value=str(d[2] if len(d) > 2 else 0))
        self._attach_uint(ttk.Entry(body, textvariable=self.f2, width=10), 255).grid(
            row=row + 4, column=1, sticky='w', padx=8, pady=(6, 0))
        ttk.Label(body, text='0 или 3', foreground='#999').grid(
            row=row + 4, column=2, sticky='w')

        ttk.Label(body, text='Флаг 2:').grid(row=row + 5, column=0, sticky='w',
                                            pady=(6, 0))
        self.f3 = tk.StringVar(value=str(d[3] if len(d) > 3 else 0))
        ttk.Combobox(body, textvariable=self.f3, state='readonly', width=18,
                     values=['0 — нет', '1 — да']).grid(
            row=row + 5, column=1, sticky='w', padx=8, pady=(6, 0))

        self._error = ''
        for var in (self.on_flag, self.period_3004, self.f2, self.f3):
            self._track_undo(var)
            var.trace_add('write', lambda *_: self._refresh())
        self.entry = None

    def _encode_3004(self):
        self._error = ''
        try:
            on = int(self.on_flag.get().split('—')[0].strip() or '0', 0)
            period = int(self.period_3004.get().strip() or '0', 0)
            f2 = int(self.f2.get().strip() or '0', 0)
            f3 = int(self.f3.get().split('—')[0].strip() or '0', 0)
        except ValueError:
            self._error = 'во всех полях должны быть числа'
            return None
        for name, value in (('передавать', on), ('период', period),
                            ('поле 2', f2), ('флаг 2', f3)):
            if not 0 <= value <= 0xFF:
                self._error = f'{name}: {value} не влезает в байт (0…255)'
                return None
        return bytes([on, period, f2, f3])

    def _build_5504(self, body, row):
        """Настройки обходчика иммобилайзера: тип, VIN без WMI и хвост.

        В файле 14 символов VIN записаны двумя половинами по 7 знаков в
        обратном порядке. В форме показываем их в естественном виде, а при
        записи снова переставляем — так пользователь видит привычный VIN.
        """
        d = self.record.data
        kind = d[0] if d else 0
        stored = d[1:15].decode('cp1251', 'replace') if len(d) >= 15 else ''
        tail = d[15:17].hex() if len(d) >= 17 else ''
        natural = stored[7:14] + stored[0:7] if len(stored) >= 14 else stored

        box = ttk.Frame(body)
        box.grid(row=row, column=0, columnspan=3, sticky='we', pady=(10, 0))

        ttk.Label(box, text='Тип записи:').grid(row=0, column=0, sticky='w')
        self.bp_kind = tk.StringVar(value=str(kind))
        ttk.Entry(box, textvariable=self.bp_kind, width=6).grid(
            row=0, column=1, sticky='w', padx=(6, 0))
        ttk.Label(box, text='у наблюдавшихся = 3', foreground='#999').grid(
            row=0, column=2, sticky='w', padx=6)

        ttk.Label(box, text='VIN без первых трёх знаков:').grid(
            row=1, column=0, sticky='w', pady=(8, 0))
        self.bp_vin = tk.StringVar(value=natural)
        ttk.Entry(box, textvariable=self.bp_vin, width=18,
                  font=('Consolas', 10)).grid(
            row=1, column=1, columnspan=2, sticky='w', padx=(6, 0), pady=(8, 0))
        ttk.Label(box, text='14 символов: то, что идёт после кода производителя',
                  foreground='#999').grid(row=2, column=1, columnspan=2, sticky='w')

        ttk.Label(box, text='Хвост (hex):').grid(row=3, column=0, sticky='w',
                                                pady=(8, 0))
        self.bp_tail = tk.StringVar(value=tail)
        ttk.Entry(box, textvariable=self.bp_tail, width=8,
                  font=('Consolas', 9)).grid(
            row=3, column=1, sticky='w', padx=(6, 0), pady=(8, 0))
        ttk.Label(box, text='два байта, назначение неизвестно', foreground='#999').grid(
            row=3, column=2, sticky='w', padx=6)

        self._error = ''
        for var in (self.bp_kind, self.bp_vin, self.bp_tail):
            var.trace_add('write', lambda *_: self._refresh())
        self.entry = None

    def _encode_5504(self):
        self._error = ''
        try:
            kind = int(self.bp_kind.get().strip() or '0', 0)
        except ValueError:
            self._error = 'тип должен быть числом'
            return None
        if not 0 <= kind <= 255:
            self._error = 'тип: 0…255'
            return None
        vin = ''.join(ch for ch in self.bp_vin.get().upper() if ch.isalnum())
        if len(vin) != 14:
            self._error = f'VIN без первых трёх знаков: {len(vin)} символов вместо 14'
            return None
        # в файле половины идут в обратном порядке
        swapped = vin[7:14] + vin[0:7]
        tail = ''.join(ch for ch in self.bp_tail.get() if ch in '0123456789abcdefABCDEF')
        if len(tail) != 4:
            self._error = f'хвост: {len(tail)} hex-символов вместо 4'
            return None
        return bytes([kind]) + swapped.encode('cp1251') + bytes.fromhex(tail)

    def _build_4001(self, body, row):
        """Сценарий: два условия, режим, действия и CAN-скрипт.

        Всё лежит во внутреннем фрейме: иначе строки формы наезжают на
        строку состояния и предпросмотр, которые занимают фиксированные
        позиции в сетке диалога.
        """
        import struct as _struct
        from .decode import SCENARIO_COMPARISONS, decode_scenario
        sc = decode_scenario(self.record.data)

        box = ttk.Frame(body)
        box.grid(row=row, column=0, columnspan=3, sticky='we', pady=(10, 0))

        ttk.Label(box, text='Условия', font=('Segoe UI', 10, 'bold')).grid(
            row=0, column=0, columnspan=4, sticky='w')
        self.sc_cond = []
        for i in range(2):
            cond = sc['conditions'][i]
            sensor = tk.StringVar(value='' if not cond else str(cond['sensor']))
            cmp_code = tk.StringVar(
                value='' if not cond else SCENARIO_COMPARISONS[cond['comparison']])
            value = tk.StringVar(value='' if not cond else f'{cond["value"]:g}')
            ttk.Label(box, text=f'{i + 1}.').grid(row=1 + i, column=0, sticky='e')
            ttk.Entry(box, textvariable=sensor, width=8).grid(
                row=1 + i, column=1, sticky='w', padx=(4, 4), pady=2)
            ttk.Combobox(box, textvariable=cmp_code, state='readonly', width=16,
                         values=list(SCENARIO_COMPARISONS.values())).grid(
                row=1 + i, column=2, sticky='w')
            ttk.Entry(box, textvariable=value, width=10).grid(
                row=1 + i, column=3, sticky='w', padx=4)
            self.sc_cond.append((sensor, cmp_code, value))
        ttk.Label(box, text='номер датчика, сравнение, порог; пусто — условие не используется',
                  foreground='#999').grid(row=3, column=1, columnspan=3, sticky='w')

        self.sc_match = tk.StringVar(value='все' if sc['match'] == 'all' else 'любое')
        ttk.Label(box, text='Выполнять:').grid(row=4, column=0, sticky='w', pady=(10, 0))
        ttk.Combobox(box, textvariable=self.sc_match, state='readonly', width=10,
                     values=['любое', 'все']).grid(row=4, column=1, sticky='w', pady=(10, 0))

        ttk.Label(box, text='Действия', font=('Segoe UI', 10, 'bold')).grid(
            row=5, column=0, columnspan=4, sticky='w', pady=(12, 0))
        ttk.Label(box, text='выход', foreground='#555').grid(row=6, column=1, sticky='w')
        ttk.Label(box, text='секунд', foreground='#555').grid(row=6, column=2, sticky='w')
        self.sc_on = tk.StringVar(value=str(sc['on']))
        self.sc_on_s = tk.StringVar(value=str(sc['on_s']))
        self.sc_off = tk.StringVar(value=str(sc['off']))
        self.sc_off_s = tk.StringVar(value=str(sc['off_s']))
        ttk.Label(box, text='Включить:').grid(row=7, column=0, sticky='w')
        ttk.Entry(box, textvariable=self.sc_on, width=6).grid(
            row=7, column=1, sticky='w', padx=(4, 4), pady=2)
        ttk.Entry(box, textvariable=self.sc_on_s, width=6).grid(row=7, column=2, sticky='w')
        ttk.Label(box, text='Выключить:').grid(row=8, column=0, sticky='w')
        ttk.Entry(box, textvariable=self.sc_off, width=6).grid(
            row=8, column=1, sticky='w', padx=(4, 4), pady=2)
        ttk.Entry(box, textvariable=self.sc_off_s, width=6).grid(row=8, column=2, sticky='w')
        ttk.Label(box, text='0 — не трогать; секунды 0 — без таймера',
                  foreground='#999').grid(row=9, column=1, columnspan=3, sticky='w')

        self.sc_slot = tk.StringVar(value='' if sc['slot'] is None else str(sc['slot'] + 1))
        ttk.Label(box, text='CAN-скрипт:').grid(row=10, column=0, sticky='w', pady=(10, 0))
        ttk.Combobox(box, textvariable=self.sc_slot, state='readonly', width=8,
                     values=[''] + [str(n) for n in range(1, 9)]).grid(
            row=10, column=1, sticky='w', pady=(10, 0))

        self._error = ''
        for var in [self.sc_match, self.sc_on, self.sc_on_s, self.sc_off,
                    self.sc_off_s, self.sc_slot] + [v for t in self.sc_cond for v in t]:
            var.trace_add('write', lambda *_: self._refresh())
        self.entry = None

    def _encode_4001(self):
        import struct as _struct
        from .decode import SCENARIO_COMPARISONS
        self._error = ''
        by_label = {v: k for k, v in SCENARIO_COMPARISONS.items()}
        out = bytearray(self.record.data)
        for i, (sensor, cmp_code, value) in enumerate(self.sc_cond):
            text = sensor.get().strip()
            if not text:
                if cmp_code.get() or value.get().strip():
                    self._error = f'условие {i + 1}: укажите номер датчика'
                    return None
                if self.record.data[i * 8:i * 8 + 2] != bytes(2):
                    out[i * 8:i * 8 + 7] = bytes(7)
                continue
            try:
                sid = int(text)
                threshold = float(value.get().replace(',', '.'))
            except ValueError:
                self._error = f'условие {i + 1}: номер и порог должны быть числами'
                return None
            label = cmp_code.get()
            if label not in by_label:
                self._error = f'условие {i + 1}: выберите сравнение'
                return None
            if not 1 <= sid <= 0xFFFF:
                self._error = f'условие {i + 1}: номер датчика 1…65535'
                return None
            try:
                packed = _struct.pack('<HfB', sid, threshold, by_label[label])
            except (OverflowError, _struct.error):
                self._error = f'условие {i + 1}: порог вне диапазона float32'
                return None
            out[i * 8:i * 8 + 7] = packed
        out[7] = (out[7] & ~1) | (1 if self.sc_match.get() == 'все' else 0)
        try:
            numbers = [int(self.sc_on.get() or 0), int(self.sc_on_s.get() or 0),
                       int(self.sc_off.get() or 0), int(self.sc_off_s.get() or 0)]
        except ValueError:
            self._error = 'действия: выходы и секунды должны быть числами'
            return None
        if not 0 <= numbers[0] <= 15 or not 0 <= numbers[2] <= 15:
            self._error = 'номер выхода: 0…15'
            return None
        if not 0 <= numbers[1] <= 255 or not 0 <= numbers[3] <= 255:
            self._error = 'секунды: 0…255'
            return None
        out[42], out[43], out[44], out[45] = numbers
        slot_text = self.sc_slot.get().strip()
        selector = int(slot_text) if slot_text else 0
        out[49] = (out[49] & 3) | (selector << 2)
        return bytes(out)

    def _attach_uint(self, entry, limit: int):
        """Разрешать в поле только целое 0…limit."""
        return self._attach(entry, lambda text, lim=limit: text == '' or
                            (text.isdigit() and int(text) <= lim))

    def _attach_int(self, entry, limit: int):
        """Разрешать целое со знаком в пределах ±limit."""
        def check(text, lim=limit):
            body = text[1:] if text.startswith('-') else text
            return body == '' or (body.isdigit() and abs(int(text or 0)) <= lim)
        return self._attach(entry, check)

    def _attach_hex(self, entry, digits: int):
        """Разрешать только hex-символы, не больше digits."""
        return self._attach(entry, lambda text, d=digits:
                            len(text) <= d and all(c in '0123456789abcdefABCDEF' for c in text))

    def _attach_float(self, entry):
        """Разрешать дробное: цифры, минус и один разделитель."""
        def check(text):
            if text in ('', '-', '.', ','):
                return True
            if text.count(',') + text.count('.') > 1:
                return False
            body = text[1:] if text.startswith('-') else text
            return all(ch.isdigit() or ch in '.,' for ch in body)
        return self._attach(entry, check)

    def _track_undo(self, var):
        """Запоминать предыдущее значение поля, чтобы Ctrl+Z возвращал его."""
        key = id(var)
        self._undo_prev[key] = var.get()

        def on_change(*_):
            if self._undo_guard:
                return
            old = self._undo_prev.get(key)
            new = var.get()
            if old == new:
                return
            self._undo_stack.append((var, old))
            if len(self._undo_stack) > 200:
                self._undo_stack.pop(0)
            self._undo_prev[key] = new

        var.trace_add('write', on_change)

    def undo(self):
        """Вернуть последнее изменённое поле к прежнему значению."""
        if not self._undo_stack:
            return
        var, old = self._undo_stack.pop()
        self._undo_guard = True
        try:
            var.set(old)
            self._undo_prev[id(var)] = old
        finally:
            self._undo_guard = False

    def _mark_changed(self, entry, var, original: str):
        """Красить поле, пока его значение отличается от исходного."""
        def update(*_):
            entry.configure(style='Changed.TEntry'
                            if var.get() != original else 'TEntry')
        var.trace_add('write', update)

    @staticmethod
    def _overwrite_at(text: str, pos: int, char: str,
                      limit: int | None = None) -> tuple[str, int]:
        """Вписать char на место символа под курсором.

        Возвращает новое значение с пробелами по парам и позицию курсора
        сразу за вписанным символом. Если курсор в конце — символ добавится.
        """
        clean = [c for c in text if c != ' ']
        index = sum(1 for c in text[:pos] if c != ' ')
        if index < len(clean):
            clean[index] = char
        elif limit is not None and len(clean) >= limit:
            return text, pos            # место кончилось — не пускаем
        else:
            clean.append(char)
        joined = ''.join(clean)
        new = ' '.join(joined[i:i + 2] for i in range(0, len(joined), 2))
        target = index + 1
        seen = 0
        place = len(new)
        for i, c in enumerate(new):
            if c != ' ':
                if seen == target:
                    place = i
                    break
                seen += 1
        return new, place

    def _hex_overwrite(self, entry, var, limit: int | None = None):
        """Hex-поле: по умолчанию замена, Insert переключает на вставку.

        Для значений фиксированной длины замена удобнее: набрал цифру — она
        заменила ту, что под курсором, и курсор ушёл вправо. Insert меняет
        поведение на обычную вставку, как в hex-редакторах.
        """
        def on_key(event):
            if self._hex_insert:
                return None                    # обычная вставка
            char = (event.char or '').lower()
            if char not in '0123456789abcdef':
                return None                    # остальное — как обычно
            new, place = self._overwrite_at(var.get(), entry.index('insert'), char, limit)
            var.set(new)
            entry.icursor(min(place, len(new)))
            return 'break'
        def step(event, direction):
            text = var.get()
            entry.icursor(self._step_byte(text, entry.index('insert'), direction))
            return 'break'

        entry.bind('<KeyPress>', on_key)
        entry.bind('<Insert>', lambda e: (self._toggle_insert(), 'break')[1])
        entry.bind('<Left>', lambda e: step(e, -1))
        entry.bind('<Right>', lambda e: step(e, 1))
        entry.bind('<Home>', lambda e: (entry.icursor(0), 'break')[1])
        entry.bind('<End>', lambda e: (entry.icursor(len(var.get())), 'break')[1])
        return entry

    @staticmethod
    def _byte_pos(text: str, byte: int) -> int:
        """Начало байта с номером byte в строке «xx xx xx»."""
        if not text:
            return 0
        return min(byte * 3, len(text) - 1)

    @classmethod
    def _step_byte(cls, text: str, pos: int, direction: int) -> int:
        """Куда поставить курсор при переходе на байт вперёд или назад."""
        if not text:
            return 0
        index = sum(1 for c in text[:pos] if c != ' ')
        byte = index // 2
        last = (len([c for c in text if c != ' ']) - 1) // 2
        target = max(0, min(byte + direction, last))
        return cls._byte_pos(text, target)

    def _toggle_insert(self):
        """Переключить режим ввода и показать его в форме."""
        self._hex_insert = not self._hex_insert
        if hasattr(self, 'cs_mode'):
            self.cs_mode.set('вставка' if self._hex_insert else 'замена')
        return 'break'

    def _attach(self, entry, check):
        """Поставить проверку на поле ввода и вернуть его для .grid()."""
        entry.configure(validate='key',
                        validatecommand=(self.register(check), '%P'))
        return entry

    @staticmethod
    def _format_hex(text: str) -> str:
        """Привести ввод к виду «fc ff 0f ff»: только hex, парами через пробел."""
        clean = ''.join(ch for ch in text.lower() if ch in '0123456789abcdef')
        clean = clean[:16]
        return ' '.join(clean[i:i + 2] for i in range(0, len(clean), 2))

    @staticmethod
    def _valid_hex(candidate: str) -> bool:
        """Разрешать ввод только hex и не больше 8 байт.

        Проверка стоит на самом поле, поэтому лишнее просто не появляется —
        курсор и выделение при этом не трогаются.
        """
        clean = candidate.replace(' ', '')
        return len(clean) <= 16 and all(
            ch in '0123456789abcdefABCDEF' for ch in clean)

    def _normalize_hex(self, var):
        """Разложить по парам, когда пользователь вышел из поля."""
        current = var.get()
        formatted = self._format_hex(current)
        if formatted != current:
            var.set(formatted)

    def _build_5502(self, body, row):
        """CAN-скрипт: имя, тип фрейма, повторы и четыре кадра.

        Кадр занимает две строки — числа сверху, данные снизу. Пустые кадры
        по умолчанию скрыты: у большинства скриптов заполнены один-два.
        """
        from .decode import decode_can_script
        script = decode_can_script(self.record.data)

        box = ttk.Frame(body)
        box.grid(row=row, column=0, columnspan=6, sticky='we', pady=(10, 0))

        head = ttk.Frame(box)
        head.grid(row=0, column=0, columnspan=6, sticky='we')
        ttk.Label(head, text='Имя:').pack(side='left')
        self.cs_name = tk.StringVar(value=script['name'])
        ttk.Entry(head, textvariable=self.cs_name, width=20).pack(side='left', padx=6)
        ttk.Label(head, text='Тип:').pack(side='left', padx=(6, 2))
        self.cs_type = tk.StringVar(value=str(script['frame_type']))
        ttk.Combobox(head, textvariable=self.cs_type, state='readonly', width=4,
                     values=['1', '2']).pack(side='left')
        ttk.Label(head, text='(1 Standard, 2 Extended)', foreground='#999').pack(side='left', padx=4)
        self.cs_chain = tk.BooleanVar(value=script['chain_next'])
        ttk.Checkbutton(head, text='запустить следующий',
                        variable=self.cs_chain).pack(side='left', padx=8)
        ttk.Label(head, text='Повторов:').pack(side='left')
        self.cs_repeat = tk.StringVar(value=str(script['repeat']))
        self._attach_uint(ttk.Entry(head, textvariable=self.cs_repeat, width=3), 255).pack(side='left', padx=(2, 0))

        titles = ('№', 'CAN', 'ID (hex)', 'DLC', 'Задержка, мс', 'Кол-во')
        for c, title in enumerate(titles):
            ttk.Label(box, text=title, foreground='#555').grid(
                row=1, column=c, sticky='w', pady=(8, 2))

        self._hex_insert = False
        self.cs_mode = tk.StringVar(value='замена')
        ttk.Label(box, textvariable=self.cs_mode, foreground='#1a7f37').grid(
            row=10, column=2, sticky='w', padx=(20, 0))
        ttk.Label(box, text='Insert — вставка', foreground='#999').grid(
            row=10, column=3, columnspan=3, sticky='w', padx=(6, 0))

        self.cs_rows = []
        self._cs_widgets = []
        self._cs_empty = []
        self._cs_fmt_guard = False
        for i, frame in enumerate(script['rows']):
            base = 2 + i * 2
            bus = tk.StringVar(value=str(frame['bus']))
            can_id = tk.StringVar(value=f'{frame["can_id"]:X}')
            dlc = tk.StringVar(value=str(frame['dlc']))
            delay = tk.StringVar(value=str(frame['delay']))
            count = tk.StringVar(value=str(frame['count']))
            payload = tk.StringVar(value=self._format_hex(frame['data'].hex()))

            widgets = []
            widgets.append(ttk.Label(box, text=f'{i + 1}.'))
            widgets[-1].grid(row=base, column=0, sticky='e')
            widgets.append(ttk.Combobox(box, textvariable=bus, state='readonly', width=4,
                                        values=['1', '2', '3']))
            widgets[-1].grid(row=base, column=1, sticky='w', padx=2)
            id_entry = self._hex_overwrite(
                self._attach_hex(ttk.Entry(box, textvariable=can_id, width=8), 7),
                can_id, limit=7)
            self._mark_changed(id_entry, can_id, f'{frame["can_id"]:X}')
            widgets.append(id_entry)
            widgets[-1].grid(row=base, column=2, sticky='w')
            widgets.append(self._attach_uint(ttk.Entry(box, textvariable=dlc, width=4), 8))
            widgets[-1].grid(row=base, column=3, sticky='w')
            widgets.append(self._attach_uint(ttk.Entry(box, textvariable=delay, width=7), 10230))
            widgets[-1].grid(row=base, column=4, sticky='w')
            widgets.append(self._attach_uint(ttk.Entry(box, textvariable=count, width=4), 255))
            widgets[-1].grid(row=base, column=5, sticky='w')
            widgets.append(ttk.Label(box, text='данные:', foreground='#555'))
            widgets[-1].grid(row=base + 1, column=0, sticky='e')
            entry = self._hex_overwrite(
                ttk.Entry(box, textvariable=payload, width=26, font=('Consolas', 9),
                          validate='key',
                          validatecommand=(self.register(self._valid_hex), '%P')),
                payload, limit=16)
            self._mark_changed(entry, payload, self._format_hex(frame['data'].hex()))
            entry.bind('<FocusOut>', lambda e, v=payload: self._normalize_hex(v))
            entry.bind('<Return>', lambda e, v=payload: self._normalize_hex(v))
            entry.grid(row=base + 1, column=1, columnspan=5, sticky='w',
                       padx=2, pady=(0, 6))
            widgets.append(entry)
            self.cs_rows.append((bus, can_id, dlc, delay, count, payload))
            self._cs_widgets.append(widgets)
            self._cs_empty.append(not frame['can_id'] and not any(frame['data'])
                                  and not frame['count'])

        self.cs_show_empty = tk.BooleanVar(value=False)
        ttk.Checkbutton(box, text='показать пустые кадры',
                        variable=self.cs_show_empty,
                        command=self._toggle_empty).grid(
            row=10, column=0, columnspan=2, sticky='w', pady=(4, 0))
        self._toggle_empty()

        self._error = ''
        for var in [self.cs_name, self.cs_type, self.cs_repeat, self.cs_chain] + \
                [v for row_vars in self.cs_rows for v in row_vars]:
            self._track_undo(var)
            var.trace_add('write', lambda *_: self._refresh())
        self.entry = None

    def _tidy_hex(self, var):
        """Превращать набор в «fc ff 0f ff» по ходу ввода."""
        if self._cs_fmt_guard:
            return
        current = var.get()
        formatted = self._format_hex(current)
        if formatted != current:
            self._cs_fmt_guard = True
            try:
                var.set(formatted)
            finally:
                self._cs_fmt_guard = False

    def _toggle_empty(self):
        """Скрыть или показать кадры, которые не используются."""
        show = self.cs_show_empty.get()
        for i, widgets in enumerate(self._cs_widgets):
            if self._cs_empty[i] and not show:
                for w in widgets:
                    w.grid_remove()
            else:
                for w in widgets:
                    w.grid()

    def _encode_5502(self):
        from .decode import decode_can_script
        self._error = ''
        original = decode_can_script(self.record.data)
        name = self.cs_name.get().encode('cp1251', 'replace')
        if len(name) > 16:
            self._error = f'имя занимает {len(name)} байт, а поле — 16'
            return None
        try:
            frame_type = int(self.cs_type.get().split('—')[0].strip() or '1')
            repeat = int(self.cs_repeat.get().strip() or '0')
        except ValueError:
            self._error = 'тип и количество повторов должны быть числами'
            return None
        if frame_type not in (1, 2):
            self._error = 'тип фрейма: 1 (Standard) или 2 (Extended)'
            return None
        if not 0 <= repeat <= 255:
            self._error = 'повторов: 0…255'
            return None

        rows = bytearray()
        for i, (bus, can_id, dlc, delay, count, payload) in enumerate(self.cs_rows, 1):
            try:
                bus_v = int(bus.get())
                id_v = int(can_id.get().strip() or '0', 16)
                dlc_v = int(dlc.get().strip() or '0')
                delay_v = int(delay.get().strip() or '0')
                count_v = int(count.get().strip() or '0')
            except ValueError:
                self._error = f'кадр {i}: проверьте числа (ID — шестнадцатеричный)'
                return None
            body_bytes = ''.join(ch for ch in payload.get()
                                 if ch in '0123456789abcdefABCDEF')
            if len(body_bytes) % 2:
                self._error = f'кадр {i}: нечётное число hex-символов'
                return None
            data_v = bytes.fromhex(body_bytes)
            if len(data_v) != 8:
                self._error = f'кадр {i}: данных {len(data_v)} байт, нужно 8'
                return None
            if not 1 <= bus_v <= 3:
                self._error = f'кадр {i}: интерфейс 1…3'
                return None
            if not 0 <= id_v <= 0x1FFFFFFF:
                self._error = f'кадр {i}: ID {id_v:X} больше 29 бит'
                return None
            if not 0 <= dlc_v <= 8:
                self._error = f'кадр {i}: DLC 0…8'
                return None
            if not 0 <= count_v <= 255:
                self._error = f'кадр {i}: количество 0…255'
                return None
            if delay_v % 10 or not 10 <= delay_v <= 10230:
                self._error = f'кадр {i}: задержка кратна 10 и не больше 10230'
                return None
            header = (dlc_v << 12) | ((delay_v // 10) << 2) | (bus_v - 1)
            rows += header.to_bytes(2, 'little')
            rows += id_v.to_bytes(4, 'little')
            rows += bytes([count_v]) + data_v

        out = bytearray(82)
        out[:16] = name.ljust(16, b'\x00')
        out[16] = ((frame_type & 3) << 5) | (0x80 if self.cs_chain.get() else 0)
        out[17:77] = rows[:60]
        out[77] = repeat
        return bytes(out)

    def _build_5500(self, body, row):
        """Форма параметра CAN: тип, флаг, данные, id, имя, коэффициент."""
        d = self.record.data
        nul = d.find(b'\x00', 11)
        end = nul if nul > 0 else min(len(d), 41)
        name = d[11:end].decode('cp1251', 'replace')
        pid = struct.unpack_from('<H', d, 9)[0]
        flags = struct.unpack_from('<i', d, 65)[0] if len(d) >= 69 else 0
        coef = struct.unpack_from('<f', d, 73)[0] if len(d) >= 77 else 1.0

        ttk.Label(body, text='Тип записи:').grid(row=row, column=0, sticky='w',
                                                pady=(10, 0))
        self.rec_type = tk.StringVar(value=str(d[0]))
        ttk.Combobox(body, textvariable=self.rec_type, state='readonly', width=10,
                     values=['8', '9']).grid(row=row, column=1, sticky='w',
                                             padx=8, pady=(10, 0))

        ttk.Label(body, text='Включён:').grid(row=row + 1, column=0, sticky='w',
                                             pady=(6, 0))
        self.can_on = tk.StringVar(value=str(d[1]))
        ttk.Combobox(body, textvariable=self.can_on, state='readonly', width=18,
                     values=['0 — нет', '1 — да']).grid(
            row=row + 1, column=1, sticky='w', padx=8, pady=(6, 0))

        ttk.Label(body, text='Тип данных:').grid(row=row + 2, column=0, sticky='w',
                                                pady=(6, 0))
        self.data_type = tk.StringVar(value=str(d[8]))
        self._attach_uint(ttk.Entry(body, textvariable=self.data_type, width=10), 255).grid(
            row=row + 2, column=1, sticky='w', padx=8, pady=(6, 0))
        ttk.Label(body, text='1…8', foreground='#999').grid(
            row=row + 2, column=2, sticky='w')

        ttk.Label(body, text='id параметра:').grid(row=row + 3, column=0, sticky='w',
                                                  pady=(6, 0))
        self.pid = tk.StringVar(value=str(pid))
        self._attach_uint(ttk.Entry(body, textvariable=self.pid, width=10), 65535).grid(
            row=row + 3, column=1, sticky='w', padx=8, pady=(6, 0))
        ttk.Label(body, text='2800, 2805, 2913 …', foreground='#999').grid(
            row=row + 3, column=2, sticky='w')

        ttk.Label(body, text='Имя:').grid(row=row + 4, column=0, sticky='w',
                                          pady=(6, 0))
        self.can_name = tk.StringVar(value=name)
        ttk.Entry(body, textvariable=self.can_name, width=32).grid(
            row=row + 4, column=1, columnspan=2, sticky='we', padx=8, pady=(6, 0))
        ttk.Label(body, text='до 30 байт, CP1251', foreground='#999').grid(
            row=row + 5, column=1, sticky='w', padx=8)

        ttk.Label(body, text='int32 @65:').grid(row=row + 6, column=0, sticky='w',
                                               pady=(6, 0))
        self.can_i32 = tk.StringVar(value=str(flags))
        self._attach_int(ttk.Entry(body, textvariable=self.can_i32, width=10), 2147483647).grid(
            row=row + 6, column=1, sticky='w', padx=8, pady=(6, 0))
        ttk.Label(body, text='-1, 3, 7', foreground='#999').grid(
            row=row + 6, column=2, sticky='w')

        ttk.Label(body, text='Коэффициент:').grid(row=row + 7, column=0, sticky='w',
                                                 pady=(6, 0))
        self.coef = tk.StringVar(value=f'{coef:g}')
        self._attach_float(ttk.Entry(body, textvariable=self.coef, width=10)).grid(
            row=row + 7, column=1, sticky='w', padx=8, pady=(6, 0))
        ttk.Label(body, text='0.1, 1.0', foreground='#999').grid(
            row=row + 7, column=2, sticky='w')

        self._error = ''
        for var in (self.rec_type, self.can_on, self.data_type, self.pid,
                    self.can_name, self.can_i32, self.coef):
            self._track_undo(var)
            var.trace_add('write', lambda *_: self._refresh())
        self.entry = None

    def _encode_5500(self):
        self._error = ''
        try:
            rec_type = int(self.rec_type.get())
            on = int(self.can_on.get().split('—')[0].strip() or '0', 0)
            dtype = int(self.data_type.get().strip() or '0', 0)
            pid = int(self.pid.get().strip() or '0', 0)
            i32 = int(self.can_i32.get().strip() or '0', 0)
            coef = float(self.coef.get().replace(',', '.'))
        except ValueError:
            self._error = 'проверьте числа в полях'
            return None
        if not 0 <= on <= 0xFF or not 0 <= rec_type <= 0xFF or not 0 <= dtype <= 0xFF:
            self._error = 'тип, включение и тип данных должны быть 0…255'
            return None
        if not 0 <= pid <= 0xFFFF:
            self._error = f'id параметра {pid} не влезает в 2 байта'
            return None
        if not -2 ** 31 <= i32 <= 2 ** 31 - 1:
            self._error = 'int32 вне диапазона'
            return None
        text = self.can_name.get().encode('cp1251', 'replace')
        if len(text) > 29:
            self._error = f'имя занимает {len(text)} байт, а поле — 30 с NUL'
            return None
        data = bytearray(self.record.data)
        data[0] = rec_type
        data[1] = on
        data[8] = dtype
        struct.pack_into('<H', data, 9, pid)
        data[11:41] = text.ljust(30, b'\x00')
        struct.pack_into('<i', data, 65, i32)
        struct.pack_into('<f', data, 73, coef)
        return bytes(data)

    def _build_3301(self, body, row):
        """Форма геозоны: широта, долгота и радиус."""
        lat, lon, radius = struct.unpack_from('<ffI', self.record.data, 0)

        ttk.Label(body, text='Широта, град:').grid(row=row, column=0, sticky='w',
                                                  pady=(12, 0))
        self.lat = tk.StringVar(value=f'{lat:.6f}')
        self._attach_float(ttk.Entry(body, textvariable=self.lat, width=16)).grid(
            row=row, column=1, sticky='w', padx=8, pady=(12, 0))
        ttk.Label(body, text='-90 … 90', foreground='#999').grid(
            row=row, column=2, sticky='w')

        ttk.Label(body, text='Долгота, град:').grid(row=row + 1, column=0,
                                                   sticky='w', pady=(6, 0))
        self.lon = tk.StringVar(value=f'{lon:.6f}')
        self._attach_float(ttk.Entry(body, textvariable=self.lon, width=16)).grid(
            row=row + 1, column=1, sticky='w', padx=8, pady=(6, 0))
        ttk.Label(body, text='-180 … 180', foreground='#999').grid(
            row=row + 1, column=2, sticky='w')

        ttk.Label(body, text='Радиус, м:').grid(row=row + 2, column=0, sticky='w',
                                               pady=(6, 0))
        self.radius = tk.StringVar(value=str(radius))
        self._attach_uint(ttk.Entry(body, textvariable=self.radius, width=16), 4294967295).grid(
            row=row + 2, column=1, sticky='w', padx=8, pady=(6, 0))
        ttk.Label(body, text='нули — зона не задана', foreground='#999').grid(
            row=row + 2, column=2, sticky='w')

        self._error = ''
        for var in (self.lat, self.lon, self.radius):
            self._track_undo(var)
            var.trace_add('write', lambda *_: self._refresh())
        self.entry = None

    def _encode_3301(self):
        self._error = ''
        try:
            lat = float(self.lat.get().replace(',', '.'))
            lon = float(self.lon.get().replace(',', '.'))
            radius = int(self.radius.get().strip() or '0', 0)
        except ValueError:
            self._error = 'широта и долгота — числа, радиус — целое'
            return None
        if not -90 <= lat <= 90:
            self._error = f'широта {lat:g} вне диапазона -90…90'
            return None
        if not -180 <= lon <= 180:
            self._error = f'долгота {lon:g} вне диапазона -180…180'
            return None
        if not 0 <= radius <= 0xFFFFFFFF:
            self._error = f'радиус {radius} вне диапазона 0…4294967295'
            return None
        return struct.pack('<ffI', lat, lon, radius)

    def _encode_3001(self):
        self._error = ''
        a1 = self.addr1.get().strip()
        a2 = self.addr2.get().strip()
        try:
            period = int(self.period.get().strip() or '0', 0)
            proto = int(self.proto.get().split('—')[0].strip() or '3', 0)
        except ValueError:
            self._error = 'период и протокол должны быть числами'
            return None
        if not 0 <= period <= 0xFFFF:
            self._error = f'период {period} не влезает в 2 байта (0…65535)'
            return None
        if not 0 <= proto <= 0xFF:
            self._error = f'номер протокола {proto} не влезает в байт (0…255)'
            return None
        body = a1.encode('cp1251', 'replace') + b'\x00'
        if a2:
            body += a2.encode('cp1251', 'replace') + b'\x00'
        if len(body) > 32:
            self._error = (f'адреса вместе занимают {len(body)} байт, а поле — 32. '
                           f'Конфигуратор в такой ситуации молча сохраняет только '
                           f'первый адрес; здесь — отказ. Сократите адрес или '
                           f'уберите второй.')
            return None
        return body.ljust(32, b'\x00') + struct.pack('<H', period) + bytes([proto])

    def _encode(self):
        """Данные с учётом автодополнения до ожидаемого размера."""
        if self.special == '3001':
            return self._encode_3001()
        if self.special == 'geo':
            return self._encode_3301()
        if self.special == '3004':
            return self._encode_3004()
        if self.special == 'can':
            return self._encode_5500()
        if self.special == 'can_script':
            return self._encode_5502()
        if self.special == 'scenario':
            return self._encode_4001()
        if self.special == 'bypass':
            return self._encode_5504()
        try:
            data = valuefmt.encode(self.kind.get(), self.value.get())
        except ValueError:
            return None
        want = expected_size(self.record.id)
        if data and want and len(data) < want and self.pad_var.get():
            data = data.ljust(want, b'\x00')
            if self.record.id == 3001 and len(self.record.data) >= 35:
                data = data[:34] + self.record.data[34:35]
        return data

    def _refresh(self):
        """Проверка при каждом нажатии клавиши."""
        # при первичном заполнении полей индикатор ещё не создан
        if not hasattr(self, 'status'):
            return
        data = self._encode()
        if data is None:
            where = {'3001': 'адрес', 'geo': 'координаты'}.get(self.special, 'значение')
            msg = getattr(self, '_error', '') or f'{where} не разбирается: проверьте формат'
            self.status.config(text=msg, foreground='#b00')
            _show_preview(self.preview, '', None)
            self._notes = []
            return
        if not data:
            self.status.config(text='Пустое значение недопустимо', foreground='#b00')
            _show_preview(self.preview, '', None)
            self._notes = []
            return

        self._notes = check_edit(self.vsf, self.record.id, self.record.subid, data)
        want = expected_size(self.record.id)
        size_note = ''
        if want is not None and len(data) != want:
            size_note = f'размер {len(data)} вместо ожидаемого {want}'

        if self._notes:
            self.status.config(text='⚠ ' + '; '.join(self._notes[:2]), foreground='#b60')
        elif size_note:
            self.status.config(text=f'⚠ {size_note} — проверьте, так ли задумано',
                               foreground='#b60')
        else:
            self.status.config(text='✓ значение корректно', foreground='#1a7f37')

        tail = ''
        if want is not None and len(data) == want:
            tail = ''            # размер совпадает — подсказка только шумит
        _show_preview(self.preview, '', data,
                      f'   ({len(data)} байт){tail}',
                      self.record.data if self.record else b'')
        if hasattr(self, 'current'):
            top = int(self.current.cget('height'))
            bottom = int(self.preview.cget('height'))
            same = max(top, bottom)
            self.current.configure(height=same)
            self.preview.configure(height=same)

        if not self.special and self.choice and self.hint.choices:
            for i, (val, _label) in enumerate(self.hint.choices):
                if val == self.value.get().strip():
                    self.choice.current(i)
                    break

    def _ok(self):
        data = self._encode()
        if data is None:
            messagebox.showerror('Ошибка', 'Не удалось разобрать значение', parent=self)
            return
        if not data:
            messagebox.showerror('Ошибка', 'Пустое значение недопустимо', parent=self)
            return
        if self._notes:
            head = '\n'.join('• ' + n for n in self._notes[:6])
            if not messagebox.askyesno(
                    'Замечание по значению',
                    'Конфигуратор счёл бы это значение некорректным:\n\n'
                    + head + '\n\nЗаписать всё равно?', parent=self):
                return
        self.result = data
        self.destroy()


class NewRecordDialog(tk.Toplevel):
    """Диалог добавления новой записи (id / subid / тип / значение)."""

    def __init__(self, master, vsf: VsfFile, default_id: int | None = None):
        super().__init__(master)
        self.title('Добавить запись')
        self.resizable(False, False)
        self.result: Record | None = None
        self.vsf = vsf

        body = ttk.Frame(self, padding=12)
        body.pack(fill='both', expand=True)

        ttk.Label(body, text='id настройки:').grid(row=0, column=0, sticky='w')
        self.id_var = tk.StringVar(value=str(default_id) if default_id is not None else '')
        e_id = ttk.Entry(body, textvariable=self.id_var, width=14)
        e_id.grid(row=0, column=1, sticky='w', padx=8)
        self.id_hint = ttk.Label(body, text='', foreground='#666')
        self.id_hint.grid(row=0, column=2, sticky='w')

        ttk.Label(body, text='subid:').grid(row=1, column=0, sticky='w', pady=(6, 0))
        self.sub_var = tk.StringVar(value='0')
        ttk.Entry(body, textvariable=self.sub_var, width=14).grid(
            row=1, column=1, sticky='w', padx=8, pady=(6, 0))
        ttk.Label(body, text='0…65535', foreground='#666').grid(
            row=1, column=2, sticky='w', pady=(6, 0))

        ttk.Label(body, text='Тип значения:').grid(row=2, column=0, sticky='w', pady=(10, 0))
        self.kind = tk.StringVar(value='string')
        ttk.Combobox(body, textvariable=self.kind, state='readonly',
                     values=list(valuefmt.KINDS), width=12).grid(
            row=2, column=1, sticky='w', padx=8, pady=(10, 0))

        ttk.Label(body, text='Значение:').grid(row=3, column=0, sticky='w', pady=(8, 0))
        self.value = tk.StringVar()
        e_val = ttk.Entry(body, textvariable=self.value, width=48)
        e_val.grid(row=3, column=1, sticky='we', padx=8, pady=(8, 0))

        # подсказка «что вводить» + кнопка подстановки примера
        self.hint_line = ttk.Label(body, text='', foreground='#555', wraplength=460,
                                   justify='left')
        self.hint_line.grid(row=4, column=0, columnspan=3, sticky='w', pady=(6, 0))
        self.example_btn = ttk.Button(body, text='Подставить пример',
                                      command=self._use_example)
        self.example_btn.grid(row=5, column=0, columnspan=3, sticky='w', pady=(4, 0))

        self.status = ttk.Label(body, text='', foreground='#444', wraplength=520,
                                justify='left')
        self.status.grid(row=6, column=0, columnspan=3, sticky='w', pady=(8, 0))

        self.preview = _make_preview(body, self.cget('background'))
        self.preview.grid(row=7, column=0, columnspan=3, sticky='w', pady=(4, 0))

        btns = ttk.Frame(body)
        btns.grid(row=8, column=0, columnspan=3, sticky='e', pady=(14, 0))
        ttk.Button(btns, text='Отмена', command=self.destroy).pack(side='right', padx=4)
        ttk.Button(btns, text='Добавить', command=self._ok).pack(side='right')

        self._notes: list[str] = []
        self.id_var.trace_add('write', lambda *_: self._update())
        self.sub_var.trace_add('write', lambda *_: self._update())
        self.kind.trace_add('write', lambda *_: self._update())
        self.value.trace_add('write', lambda *_: self._update())

        e_id.focus_set()
        self.transient(master)
        self.grab_set()
        self._update()

    def _use_example(self):
        ids = self._parse_ids()
        if ids is None:
            return
        h = hint_for(ids[0], ids[1])
        if not h.example:
            return
        self.kind.set(h.kind)
        self.value.set(h.example)

    def _parse_ids(self):
        try:
            rid = int(self.id_var.get(), 0)
            sub = int(self.sub_var.get(), 0)
        except ValueError:
            return None
        if not (0 <= rid <= 0xFFFF and 0 <= sub <= 0xFFFF):
            return None
        return rid, sub

    def _update(self):
        ids = self._parse_ids()
        if ids is None:
            self.id_hint.config(text='нужно целое 0…65535', foreground='#b00')
            self.hint_line.config(text='')
            self.status.config(text='')
            _show_preview(self.preview, '', None)
            self.example_btn.state(['disabled'])
            self._notes = []
            return
        rid, sub = ids
        nm = setting_name(rid, marked=False)
        self.id_hint.config(
            text=nm or 'нет в таблице известных',
            foreground='#444' if nm else '#b60')

        h = hint_for(rid, sub)
        want = expected_size(rid)
        parts = []
        if h.text:
            parts.append(h.text)
        if want is not None:
            parts.append(f'ожидаемый размер: {want} байт')
        parts.append(f'подсказка по типу: {h.kind}' if h.text else '')
        self.hint_line.config(text='  ·  '.join(p for p in parts if p))
        self.example_btn.state(['!disabled'] if h.example else ['disabled'])

        try:
            data = valuefmt.encode(self.kind.get(), self.value.get())
        except ValueError as e:
            self.status.config(text=f'значение не разбирается: {e}', foreground='#b00')
            _show_preview(self.preview, '', None)
            self._notes = []
            return
        if not data:
            self.status.config(text='пустое значение недопустимо', foreground='#b00')
            _show_preview(self.preview, '', None)
            self._notes = []
            return

        padded = False
        if want is not None and len(data) < want:
            data = data.ljust(want, b'\x00')
            padded = True

        self._notes = check_edit(self.vsf, rid, sub, data)
        busy = self.vsf.get(rid, sub) is not None
        if self._notes:
            self.status.config(text='⚠ ' + '; '.join(self._notes[:2]), foreground='#b60')
        elif want is not None and len(data) != want:
            self.status.config(text=f'⚠ размер {len(data)} вместо ожидаемого {want}',
                               foreground='#b60')
        elif busy:
            self.status.config(text='такая запись уже есть — будет замена', foreground='#b60')
        else:
            self.status.config(text='✓ значение корректно', foreground='#1a7f37')
        _show_preview(self.preview, '', data, f' ({len(data)} байт)')

    def _ok(self):
        ids = self._parse_ids()
        if ids is None:
            messagebox.showerror('Ошибка', 'id и subid должны быть целыми 0…65535', parent=self)
            return
        rid, sub = ids
        try:
            data = valuefmt.encode(self.kind.get(), self.value.get())
        except ValueError as e:
            messagebox.showerror('Ошибка', str(e), parent=self)
            return
        if not data:
            messagebox.showerror('Ошибка', 'Пустое значение недопустимо', parent=self)
            return
        if self._notes:
            head = '\n'.join('• ' + n for n in self._notes[:6])
            if not messagebox.askyesno(
                    'Замечание по значению',
                    'Конфигуратор счёл бы это значение некорректным:\n\n'
                    + head + '\n\nДобавить всё равно?', parent=self):
                return
        if self.vsf.get(rid, sub) is not None:
            if not messagebox.askyesno('Запись уже есть',
                                       f'id={rid} subid={sub} уже существует. Заменить?',
                                       parent=self):
                return
        self.result = Record(rid, sub, data)
        self.destroy()


class App(ttk.Frame):
    def __init__(self, master, path: str | None = None):
        super().__init__(master)
        self.master = master
        self.vsf: VsfFile | None = None
        self.path: str | None = None
        # сортировка и фильтр по результатам поиска
        self._sort_blocks = {'col': None, 'rev': False}
        self._sort_recs = {'col': None, 'rev': False}
        self._filter_ids: set[int] | None = None
        self._matches: list[tuple[int, int]] = []
        self._match_pos = 0
        self.dirty = False
        self.current_block: int | None = None

        master.title(APP_TITLE)
        master.geometry('1320x780')
        master.minsize(1000, 620)
        self.pack(fill='both', expand=True)
        self._build_menu()
        self._build_toolbar()
        self._build_body()
        self._build_status()
        if path:
            self.open_file(path)

    # ------------------------------------------------------------- UI
    def _build_menu(self):
        m = tk.Menu(self.master)
        fm = tk.Menu(m, tearoff=0)
        fm.add_command(label='Открыть…', accelerator='Ctrl+O', command=self.open_dialog)
        fm.add_command(label='Сохранить', accelerator='Ctrl+S', command=self.save)
        fm.add_command(label='Сохранить как…', command=self.save_as)
        fm.add_separator()
        fm.add_command(label='Экспорт в JSON…', command=self.export_json)
        fm.add_command(label='Импорт из JSON…', command=self.import_json)
        fm.add_separator()
        fm.add_command(label='Выход', command=self.master.destroy)
        m.add_cascade(label='Файл', menu=fm)

        em = tk.Menu(m, tearoff=0)
        em.add_command(label='Изменить значение…', accelerator='Enter',
                       command=self.edit_selected)
        em.add_command(label='Добавить запись…', command=self.add_record)
        em.add_command(label='Удалить запись', accelerator='Del',
                       command=self.delete_selected)
        em.add_separator()
        em.add_command(label='Показать hex-дамп', command=self.show_hex_selected)
        em.add_separator()
        em.add_command(label='Таблица блока…', accelerator='Ctrl+T',
                       command=self.open_table)
        m.add_cascade(label='Правка', menu=em)

        hm = tk.Menu(m, tearoff=0)
        hm.add_command(label='О программе', command=self.about)
        m.add_cascade(label='Справка', menu=hm)
        self.master.config(menu=m)
        self.master.bind('<Control-o>', lambda e: self.open_dialog())
        self.master.bind('<Control-s>', lambda e: self.save())
        self.master.bind('<Control-t>', lambda e: self.open_table())

    def _build_toolbar(self):
        bar = ttk.Frame(self, padding=(8, 6))
        bar.pack(fill='x')
        ttk.Button(bar, text='Открыть', command=self.open_dialog).pack(side='left')
        ttk.Button(bar, text='Сохранить', command=self.save).pack(side='left', padx=4)
        ttk.Button(bar, text='Сохранить как…', command=self.save_as).pack(side='left')
        ttk.Separator(bar, orient='vertical').pack(side='left', fill='y', padx=10)
        ttk.Button(bar, text='Изменить значение…', command=self.edit_selected).pack(side='left')
        ttk.Button(bar, text='Добавить…', command=self.add_record).pack(side='left', padx=(4, 0))
        ttk.Button(bar, text='Удалить', command=self.delete_selected).pack(side='left', padx=4)
        ttk.Separator(bar, orient='vertical').pack(side='left', fill='y', padx=10)
        ttk.Button(bar, text='CSV…', command=self.export_csv).pack(side='left')
        ttk.Button(bar, text='JSON…', command=self.export_json).pack(side='left', padx=4)

        ttk.Label(bar, text='Поиск:').pack(side='left', padx=(16, 4))
        self.search = tk.StringVar()
        ent = ttk.Entry(bar, textvariable=self.search, width=22)
        ent.pack(side='left')
        ent.bind('<Return>', lambda e: self.do_search())
        ttk.Button(bar, text='Найти', command=self.do_search).pack(side='left', padx=4)
        ttk.Button(bar, text='Далее', command=self.search_next).pack(side='left')
        ttk.Button(bar, text='Сбросить', command=self.reset_search).pack(side='left', padx=4)
        ent.bind('<Escape>', lambda e: self.reset_search())
        self.master.bind('<F3>', lambda e: self.search_next())

    def _build_body(self):
        pane = ttk.PanedWindow(self, orient='horizontal')
        pane.pack(fill='both', expand=True, padx=8, pady=(0, 4))

        # --- блоки
        left = ttk.Frame(pane)
        ttk.Label(left, text='Настройки (id)', font=('Segoe UI', 9, 'bold')).pack(anchor='w')
        self.tree_blocks = ttk.Treeview(left, columns=('n', 'name'), show='tree headings',
                                        selectmode='browse')
        self.tree_blocks.heading('#0', text='id',
                                 command=lambda: self.sort_blocks('id'))
        self.tree_blocks.column('#0', width=60, stretch=False)
        self.tree_blocks.heading('n', text='зап.',
                                 command=lambda: self.sort_blocks('n'))
        self.tree_blocks.column('n', width=50, stretch=False, anchor='e')
        self.tree_blocks.heading('name', text='название',
                                 command=lambda: self.sort_blocks('name'))
        self.tree_blocks.column('name', width=300)
        sb = ttk.Scrollbar(left, orient='vertical', command=self.tree_blocks.yview)
        self.tree_blocks.configure(yscrollcommand=sb.set)
        self.tree_blocks.pack(side='left', fill='both', expand=True)
        sb.pack(side='right', fill='y')
        self.tree_blocks.bind('<<TreeviewSelect>>', lambda e: self.on_block_select())
        self.tree_blocks.bind('<<TreeviewOpen>>', lambda e: self.fill_children())
        pane.add(left, weight=1)

        # --- записи блока
        mid = ttk.Frame(pane)
        ttk.Label(mid, text='Записи', font=('Segoe UI', 9, 'bold')).pack(anchor='w')
        self.tree_recs = ttk.Treeview(mid, columns=('sub', 'size', 'val'), show='headings',
                                      selectmode='browse')
        self.tree_recs.heading('sub', text='subid',
                               command=lambda: self.sort_recs('sub'))
        self.tree_recs.column('sub', width=60, stretch=False, anchor='e')
        self.tree_recs.heading('size', text='байт',
                               command=lambda: self.sort_recs('size'))
        self.tree_recs.column('size', width=55, stretch=False, anchor='e')
        self.tree_recs.heading('val', text='значение',
                               command=lambda: self.sort_recs('val'))
        self.tree_recs.column('val', width=330)
        sb2 = ttk.Scrollbar(mid, orient='vertical', command=self.tree_recs.yview)
        self.tree_recs.configure(yscrollcommand=sb2.set)
        self.tree_recs.pack(side='left', fill='both', expand=True)
        sb2.pack(side='right', fill='y')
        self.tree_recs.bind('<<TreeviewSelect>>', lambda e: self.on_record_select())
        self.tree_recs.bind('<Double-1>', lambda e: self.edit_selected())
        self.tree_recs.bind('<Return>', lambda e: self.edit_selected())
        self.tree_recs.bind('<Delete>', lambda e: self.delete_selected())
        pane.add(mid, weight=1)

        # --- детали
        right = ttk.Frame(pane)
        ttk.Label(right, text='Декодирование', font=('Segoe UI', 9, 'bold')).pack(anchor='w')
        self.detail = tk.Text(right, height=9, wrap='none', font=('Consolas', 9))
        self.detail.pack(fill='both', expand=True)
        ttk.Label(right, text='Hex-дамп', font=('Segoe UI', 9, 'bold')).pack(anchor='w')
        self.hexbox = tk.Text(right, height=10, wrap='none', font=('Consolas', 9))
        self.hexbox.pack(fill='both', expand=True)
        pane.add(right, weight=2)

    def _build_status(self):
        bar = ttk.Frame(self, padding=(8, 4))
        bar.pack(fill='x')
        self.status = tk.StringVar(value='Файл не открыт')
        ttk.Label(bar, textvariable=self.status, anchor='w').pack(fill='x')

    # ------------------------------------------------------------- файлы
    def open_dialog(self):
        path = filedialog.askopenfilename(
            title='Открыть файл настроек',
            filetypes=[('Настройки Vega', '*.vsf'), ('Все файлы', '*.*')])
        if path:
            self.open_file(path)

    def open_file(self, path: str):
        try:
            self.vsf = VsfFile.load(path)
        except (VsfError, OSError) as e:
            messagebox.showerror('Ошибка', f'Не удалось открыть файл:\n{e}')
            return
        self.path = path
        self.dirty = False
        self.master.title(f'{os.path.basename(path)} — {APP_TITLE}')
        self.refresh_all()

    def refresh_all(self):
        self.refresh_blocks()
        self.tree_recs.delete(*self.tree_recs.get_children())
        self.detail.delete('1.0', 'end')
        self.hexbox.delete('1.0', 'end')
        if not self.vsf:
            self.status.set('Файл не открыт')
            return
        self.status.set(self._status_line())
        # сразу показать первый блок с данными
        kids = self.tree_blocks.get_children()
        if kids:
            self.tree_blocks.selection_set(kids[0])
            self.tree_blocks.see(kids[0])
            self.on_block_select()

    def _status_line(self) -> str:
        if not self.vsf:
            return 'Файл не открыт'
        st = self.vsf.stats()
        problems = self.vsf.validate()
        state = 'OK' if not problems else 'ПРОБЛЕМЫ: ' + '; '.join(problems)
        sig = 'подпись верна' if st['signature_ok'] else 'ПОДПИСЬ НЕ ВЕРНА'
        return (f'{os.path.basename(self.path)}   |   записей {st["records"]}, '
                f'блоков {st["blocks"]}, непустых {st["non_empty"]}   |   '
                f'{sig}   |   версия {st["version"]}   |   {state}')

    def refresh_blocks(self):
        self.tree_blocks.delete(*self.tree_blocks.get_children())
        if not self.vsf:
            return
        rows = []
        for rid, recs in self.vsf.blocks().items():
            if self._filter_ids is not None and rid not in self._filter_ids:
                continue
            rows.append((rid, len(recs), setting_name(rid, marked=False) or ''))

        col, rev = self._sort_blocks['col'], self._sort_blocks['rev']
        if col == 'id':
            rows.sort(key=lambda r: r[0], reverse=rev)
        elif col == 'n':
            rows.sort(key=lambda r: (r[1], r[0]), reverse=rev)
        elif col == 'name':
            rows.sort(key=lambda r: (r[2].lower(), r[0]), reverse=rev)

        for rid, count, name in rows:
            node = self.tree_blocks.insert('', 'end', iid=str(rid), text=str(rid),
                                           values=(count, name))
            if count:
                self.tree_blocks.insert(node, 'end', iid=f'{rid}:lazy',
                                        text='…', values=('', 'записи'))
        self._mark_heading(self.tree_blocks, {'id': '#0', 'n': 'n', 'name': 'name'},
                           col, rev)

    @staticmethod
    def _mark_heading(tree, columns: dict, col: str | None, rev: bool):
        """Показать стрелку у колонки, по которой отсортировано."""
        arrow = ' ▼' if rev else ' ▲'
        for key, name in columns.items():
            base = {'id': 'id', 'n': 'зап.', 'name': 'название',
                    'sub': 'subid', 'size': 'байт', 'val': 'значение'}.get(key, key)
            tree.heading(name, text=base + (arrow if key == col else ''))

    def sort_blocks(self, col: str):
        rev = self._sort_blocks['rev']
        rev = not rev if self._sort_blocks['col'] == col else False
        self._sort_blocks = {'col': col, 'rev': rev}
        self.refresh_blocks()

    def sort_recs(self, col: str):
        rev = self._sort_recs['rev']
        rev = not rev if self._sort_recs['col'] == col else False
        self._sort_recs = {'col': col, 'rev': rev}
        self.on_block_select()

    # ------------------------------------------------------------- выбор
    def fill_children(self):
        """Показать записи блока под узлом — как список настроек в конфигураторе."""
        node = self.tree_blocks.focus()
        if not node or ':' in node or not self.vsf:
            return
        kids = self.tree_blocks.get_children(node)
        if not (len(kids) == 1 and kids[0].endswith(':lazy')):
            return
        self.tree_blocks.delete(kids[0])
        rid = int(node)
        for rec in sorted(self.vsf.find(rid), key=lambda r: r.subid):
            label = one_line(rec, 60)
            self.tree_blocks.insert(node, 'end', iid=f'{rid}:{rec.subid}',
                                    text=str(rec.subid), values=('', label))

    def on_block_select(self):
        sel = self.tree_blocks.selection()
        if not sel or not self.vsf:
            return
        item = sel[0]
        wanted = None
        if ':' in item:
            rid_text, sub_text = item.split(':', 1)
            if sub_text != 'lazy':
                wanted = int(sub_text)
            rid = int(rid_text)
        else:
            rid = int(item)
        self.current_block = rid
        self.tree_recs.delete(*self.tree_recs.get_children())
        rows = [(r.subid, r.size, one_line(r, 70), r) for r in self.vsf.find(rid)]
        col, rev = self._sort_recs['col'], self._sort_recs['rev']
        if col == 'sub':
            rows.sort(key=lambda x: x[0], reverse=rev)
        elif col == 'size':
            rows.sort(key=lambda x: (x[1], x[0]), reverse=rev)
        elif col == 'val':
            rows.sort(key=lambda x: (x[2].lower(), x[0]), reverse=rev)
        for sub, size, text, r in rows:
            self.tree_recs.insert('', 'end', iid=f'{r.id}:{r.subid}',
                                  values=(sub, size, text))
        self._mark_heading(self.tree_recs, {'sub': 'sub', 'size': 'size',
                                            'val': 'val'}, col, rev)
        # показать выбранную запись из дерева или первую
        kids = self.tree_recs.get_children()
        pick = f'{rid}:{wanted}' if wanted is not None and \
            self.tree_recs.exists(f'{rid}:{wanted}') else (kids[0] if kids else None)
        if pick:
            self.tree_recs.selection_set(pick)
            self.tree_recs.see(pick)
            self.on_record_select()

    def on_record_select(self):
        rec = self.selected_record()
        if rec is None:
            return
        self.detail.delete('1.0', 'end')
        info = describe(rec)
        self.detail.insert('end', f'id={rec.id}  subid={rec.subid}  размер={rec.size}\n')
        nm = setting_name(rec.id)
        if nm:
            self.detail.insert('end', f'настройка: {nm}\n')
        if info['fields']:
            for f in info['fields']:
                note = f'   ({f["note"]})' if f['note'] else ''
                self.detail.insert('end', f'  {f["name"]}: {f["value"]}{note}\n')
        else:
            self.detail.insert('end', f'  данные: {rec.data.hex(" ")}\n')
        self.hexbox.delete('1.0', 'end')
        self.hexbox.insert('end', '\n'.join(hexdump(rec.data)))

    def show_hex_selected(self):
        self.on_record_select()

    def selected_record(self) -> Record | None:
        sel = self.tree_recs.selection()
        if not sel or not self.vsf:
            return None
        rid, sub = sel[0].split(':')
        return self.vsf.get(int(rid), int(sub))

    # ------------------------------------------------------------- добавление
    def select_record(self, rid: int, sub: int):
        """Выделить запись id/subid в обеих таблицах."""
        try:
            self.tree_blocks.selection_set(str(rid))
            self.tree_blocks.see(str(rid))
        except tk.TclError:
            return
        self.on_block_select()
        iid = f'{rid}:{sub}'
        if self.tree_recs.exists(iid):
            self.tree_recs.selection_set(iid)
            self.tree_recs.see(iid)
            self.on_record_select()

    def add_record(self):
        if not self.vsf:
            messagebox.showinfo('Добавить', 'Сначала откройте файл', parent=self.master)
            return
        dlg = NewRecordDialog(self.master, self.vsf, self.current_block)
        self.master.wait_window(dlg)
        if dlg.result is None:
            return
        rec = dlg.result
        self.vsf.add(rec)
        self.dirty = True
        self.refresh_all()
        self.select_record(rec.id, rec.subid)
        self.status.set(
            f'{os.path.basename(self.path or "—")}   |   добавлена запись '
            f'id={rec.id} subid={rec.subid}   |   [изменено, не сохранено]')

    def delete_selected(self):
        rec = self.selected_record()
        if rec is None:
            messagebox.showinfo('Удалить', 'Сначала выберите запись', parent=self.master)
            return
        nm = setting_name(rec.id, marked=False)
        if not messagebox.askyesno(
                'Удалить запись',
                f'Удалить запись id={rec.id}, subid={rec.subid}'
                f'{" (" + nm + ")" if nm else ""}?\n\n'
                'Файл будет изменён (подпись пересчитается при сохранении).',
                parent=self.master):
            return
        self.vsf.remove(rec.id, rec.subid)
        self.dirty = True
        self.refresh_all()
        self.status.set(f'{os.path.basename(self.path or "—")}   |   '
                        f'удалена запись id={rec.id} subid={rec.subid}   |   [изменено, не сохранено]')

    # ------------------------------------------------------------- правка
    def edit_selected(self):
        rec = self.selected_record()
        if rec is None:
            messagebox.showinfo('Правка', 'Сначала выберите запись', parent=self.master)
            return
        dlg = ValueDialog(self.master, rec, self.vsf)
        self.master.wait_window(dlg)
        if dlg.result is None:
            return
        self.vsf.add(Record(rec.id, rec.subid, dlg.result))
        self.dirty = True
        self.refresh_all()
        self.select_record(rec.id, rec.subid)
        self.status.set(f'{os.path.basename(self.path or "—")}   |   '
                        f'изменена запись id={rec.id} subid={rec.subid}   |   [изменено, не сохранено]')

    # ------------------------------------------------------------- сохранение
    def _confirm_values(self) -> bool:
        """Спросить, если в файле есть замечания по значениям."""
        if not self.vsf:
            return True
        notes = check_records(self.vsf.records)
        if not notes:
            return True
        head = '\n'.join('• ' + n for n in notes[:8])
        if len(notes) > 8:
            head += f'\n… ещё {len(notes) - 8}'
        return messagebox.askyesno(
            'Замечания по значениям',
            'Конфигуратор счёл бы эти настройки некорректными:\n\n'
            + head + '\n\nСохранить всё равно?')

    def save(self):
        if not self.vsf:
            return
        if not self.path:
            return self.save_as()
        if not self._confirm_values():
            return
        try:
            self.vsf.save(self.path)
        except (OSError, VsfError) as e:
            messagebox.showerror('Ошибка', f'Не удалось сохранить:\n{e}')
            return
        self.dirty = False
        self.status.set(self.status.get().split('   |   [')[0] + '   |   сохранено')

    def save_as(self):
        if not self.vsf:
            return
        path = filedialog.asksaveasfilename(
            title='Сохранить файл настроек', defaultextension='.vsf',
            initialfile=os.path.basename(self.path or 'settings.vsf'),
            filetypes=[('Настройки Vega', '*.vsf'), ('Все файлы', '*.*')])
        if not path:
            return
        if not self._confirm_values():
            return
        try:
            self.vsf.save(path)
        except (OSError, VsfError) as e:
            messagebox.showerror('Ошибка', f'Не удалось сохранить:\n{e}')
            return
        self.path = path
        self.dirty = False
        self.master.title(f'{os.path.basename(path)} — {APP_TITLE}')

    def export_csv(self):
        if not self.vsf:
            return
        path = filedialog.asksaveasfilename(
            title='Экспорт в CSV', defaultextension='.csv',
            filetypes=[('CSV', '*.csv'), ('Все файлы', '*.*')])
        if not path:
            return
        import csv
        with open(path, 'w', newline='', encoding='utf-8-sig') as f:
            w = csv.writer(f, delimiter=';')
            w.writerow(['id', 'name', 'subid', 'size', 'hex', 'value'])
            for r in self.vsf.records:
                w.writerow([r.id, setting_name(r.id, False), r.subid, r.size,
                            r.data.hex(' '), one_line(r, 120)])
        messagebox.showinfo('Готово', f'CSV сохранён:\n{path}')

    def export_json(self):
        if not self.vsf:
            return
        path = filedialog.asksaveasfilename(
            title='Экспорт модели в JSON', defaultextension='.json',
            filetypes=[('JSON', '*.json'), ('Все файлы', '*.*')])
        if not path:
            return
        model = {
            'format': 'vega-vsf',
            'signature': self.vsf.signature.hex(),
            'version': self.vsf.version,
            'magic': self.vsf.magic.decode('latin-1'),
            'trailing': self.vsf.trailing.hex(),
            'records': [{'id': r.id, 'subid': r.subid,
                         'name': setting_name(r.id, False),
                         'size': r.size, 'data_hex': r.data.hex(),
                         'decoded': describe(r)['fields']} for r in self.vsf.records],
        }
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(model, f, ensure_ascii=False, indent=1)
        messagebox.showinfo('Готово', f'JSON сохранён:\n{path}')

    def import_json(self):
        path = filedialog.askopenfilename(
            title='Импорт модели из JSON',
            filetypes=[('JSON', '*.json'), ('Все файлы', '*.*')])
        if not path:
            return
        try:
            with open(path, encoding='utf-8') as f:
                model = json.load(f)
            recs = [Record(int(r['id']), int(r['subid']), bytes.fromhex(r['data_hex']))
                    for r in model['records']]
            self.vsf = VsfFile(recs,
                               bytes.fromhex(model.get('signature', '00' * 8)),
                               int(model.get('version', 92)),
                               trailing=bytes.fromhex(model.get('trailing', '')))
        except (OSError, ValueError, KeyError, VsfError) as e:
            messagebox.showerror('Ошибка', f'Не удалось загрузить JSON:\n{e}')
            return
        self.path = None
        self.dirty = True
        self.master.title(f'{os.path.basename(path)} (модель) — {APP_TITLE}')
        self.refresh_all()

    # ------------------------------------------------------------- поиск
    def _search_matches(self, query: str) -> list[tuple[int, int]]:
        """Все записи, где запрос встречается в значении, имени, id или hex."""
        ql = query.lower()
        needle = query.encode('cp1251', 'replace').lower()
        found = []
        for r in self.vsf.records:
            parts = [str(r.id), str(r.subid),
                     (setting_name(r.id, False) or '').lower(),
                     one_line(r, 200).lower(),
                     r.data.hex(' ')]
            # расшифрованные поля: там названия протоколов, систем GNSS и т. п.
            info = describe(r)
            for f in info['fields']:
                parts.append(f'{f["name"]} {f["value"]} {f["note"]}'.lower())
            hay = ' '.join(parts)
            if ql in hay or (needle and needle in r.data.lower()):
                found.append((r.id, r.subid))
        return found

    def do_search(self):
        if not self.vsf:
            return
        q = self.search.get().strip()
        if not q:
            return self.reset_search()
        self._matches = self._search_matches(q)
        self._match_pos = 0
        if not self._matches:
            self._filter_ids = set()
            self.refresh_blocks()
            self.status.set(f'Поиск «{q}»: ничего не найдено')
            return
        self._filter_ids = {rid for rid, _ in self._matches}
        self.refresh_blocks()
        self._goto_match(0)
        self.status.set(f'Поиск «{q}»: {len(self._matches)} записей в '
                        f'{len(self._filter_ids)} настройках   (F3 — далее)')

    def search_next(self):
        if not self._matches:
            return
        self._match_pos = (self._match_pos + 1) % len(self._matches)
        self._goto_match(self._match_pos)

    def _goto_match(self, index: int):
        rid, sub = self._matches[index]
        self.tree_blocks.selection_set(str(rid))
        self.tree_blocks.see(str(rid))
        self.on_block_select()
        iid = f'{rid}:{sub}'
        if self.tree_recs.exists(iid):
            self.tree_recs.selection_set(iid)
            self.tree_recs.see(iid)
            self.on_record_select()

    def reset_search(self):
        self.search.set('')
        self._filter_ids = None
        self._matches = []
        self._match_pos = 0
        self.refresh_blocks()
        if self.vsf:
            self.status.set(self._status_line())

    def open_table(self):
        """Открыть таблицу текущего блока — как вкладка в конфигураторе."""
        if not self.vsf:
            return
        rid = getattr(self, 'current_block', None)
        if rid is None:
            sel = self.tree_blocks.selection()
            if not sel:
                messagebox.showinfo('Таблица', 'Сначала выберите настройку слева.')
                return
            rid = int(sel[0])
        from .table import BlockTable
        BlockTable(self.master, self, rid)

    def about(self):
        messagebox.showinfo(
            f'О программе — {APP_NAME} {__version__}',
            f'{APP_NAME} {__version__}\n'
            'Просмотр, декодирование и кодирование файлов настроек Vega (*.vsf)\n\n'
            'Формат: заголовок 24 байта + записи [u16 id][u16 subid][u16 size][data].\n'
            'Первые 8 байт — подпись: TEA-CBC-MAC по всему остальному содержимому. '
            'Она пересчитывается при каждом сохранении, поэтому изменённые файлы '
            'остаются валидными.\n\n'
            'Названия настроек восстановлены из Vega MT Configurator 1.28.46.\n'
            'Лицензия MIT.\n'
            f'{HOMEPAGE}')


def _close_splash():
    """Закрыть заставку PyInstaller (--splash), если она реально есть.

    Импортировать pyi_splash можно только когда бинарник собран с --splash:
    иначе модуль при импорте пытается обратиться к переменной окружения
    _PYI_SPLASH_IPC и падает (в оконной сборке это убивает процесс).
    """
    if '_PYI_SPLASH_IPC' not in os.environ:
        return
    try:
        import pyi_splash
        pyi_splash.close()
    except Exception:
        pass


def run(path: str | None = None):
    root = tk.Tk()
    try:
        style = ttk.Style(root)
        if 'vista' in style.theme_names():
            style.theme_use('vista')
    except Exception:
        pass
    App(root, path)
    root.update_idletasks()
    _close_splash()
    root.mainloop()


if __name__ == '__main__':
    run(sys.argv[1] if len(sys.argv) > 1 else None)







