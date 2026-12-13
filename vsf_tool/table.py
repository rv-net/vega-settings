# -*- coding: utf-8 -*-
"""Табличное представление блока — как вкладки в конфигураторе.

Показывает все записи выбранной настройки одной таблицей: колонки берутся из
декодера (адрес, период, протокол; широта, долгота, радиус; тип, id, имя …),
для однобайтовых флагов — колонка-галочка. Двойной клик открывает обычный
диалог правки, поэтому проверки значений и подсказки работают те же.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from .codec import Record, VsfFile
from .decode import describe, setting_name
from .sizes import VALUE_SETS
from .validate import check_edit


def _columns_for(records: list[Record]) -> list[tuple[str, str, int]]:
    """Заголовки таблицы: по полям декодера, иначе одно поле «значение»."""
    for rec in records:
        fields = describe(rec)['fields']
        if fields:
            cols = [('subid', 'subid', 60)]
            for i, f in enumerate(fields):
                width = 220 if isinstance(f['value'], str) and len(str(f['value'])) > 24 else 120
                cols.append((f'f{i}', f['name'], width))
            return cols
    return [('subid', 'subid', 60), ('raw', 'значение', 400)]


class BlockTable(tk.Toplevel):
    """Окно с таблицей записей одного блока."""

    def __init__(self, master, app, rid: int):
        super().__init__(master)
        self.app = app
        self.rid = rid
        self.vsf: VsfFile = app.vsf
        name = setting_name(rid, marked=False) or f'id {rid}'

        self.title(f'{name} (id {rid}) — таблица')
        self.geometry('900x520')
        self.transient(master)

        bar = ttk.Frame(self, padding=(8, 6))
        bar.pack(fill='x')
        ttk.Label(bar, text=f'id {rid} · {name}', font=('Segoe UI', 10, 'bold')).pack(side='left')
        ttk.Button(bar, text='Изменить…', command=self._edit).pack(side='right')
        ttk.Button(bar, text='Добавить…', command=self._add).pack(side='right', padx=4)
        ttk.Button(bar, text='Удалить', command=self._delete).pack(side='right')
        self.info = ttk.Label(bar, text='', foreground='#555')
        self.info.pack(side='right', padx=12)

        body = ttk.Frame(self, padding=(8, 0))
        body.pack(fill='both', expand=True, pady=(0, 8))

        records = self.vsf.find(rid)
        self.columns = _columns_for(records)
        keys = [c[0] for c in self.columns]
        self.tree = ttk.Treeview(body, columns=keys, show='headings', selectmode='browse')
        for key, title, width in self.columns:
            self.tree.heading(key, text=title, command=lambda k=key: self._sort(k))
            self.tree.column(key, width=width, anchor='w')
        sb = ttk.Scrollbar(body, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side='left', fill='both', expand=True)
        sb.pack(side='right', fill='y')
        self.tree.bind('<Double-1>', lambda e: self._edit())
        self.tree.bind('<Return>', lambda e: self._edit())
        self.tree.bind('<Delete>', lambda e: self._delete())

        self._sort_col: str | None = None
        self._sort_rev = False
        self.refresh()

    # ------------------------------------------------------------------ вид
    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        records = self.vsf.find(self.rid)

        def cell(rec: Record, key: str) -> str:
            if key == 'subid':
                return str(rec.subid)
            if key == 'raw':
                return describe(rec)['value'] or rec.data.hex(' ')
            fields = describe(rec)['fields']
            idx = int(key[1:])
            if idx < len(fields):
                value = fields[idx]['value']
                if isinstance(value, list):
                    value = ', '.join(map(str, value))
                if (rec.size == 1 and value in (0, 1)
                        and set(VALUE_SETS.get(self.rid, ())) <= {0, 1}):
                    return '☑' if value else '☐'
                return str(value)
            return ''

        rows = sorted(records, key=lambda r: r.subid)
        if self._sort_col:
            rows.sort(key=lambda r: cell(r, self._sort_col), reverse=self._sort_rev)
        for rec in rows:
            self.tree.insert('', 'end', iid=f'{rec.id}:{rec.subid}',
                             values=[cell(rec, c[0]) for c in self.columns])
        self.info.config(text=f'записей: {len(records)}')

    def _sort(self, key: str):
        self._sort_rev = not self._sort_rev if self._sort_col == key else False
        self._sort_col = key
        self.refresh()

    def _selected(self) -> Record | None:
        sel = self.tree.selection()
        if not sel:
            return None
        rid, sub = sel[0].split(':')
        return self.vsf.get(int(rid), int(sub))

    # --------------------------------------------------------------- правка
    def _edit(self):
        rec = self._selected()
        if rec is None:
            return
        from .gui import ValueDialog
        dlg = ValueDialog(self, rec, self.vsf)
        self.wait_window(dlg)
        if dlg.result is None:
            return
        self._apply(Record(rec.id, rec.subid, dlg.result))

    def _add(self):
        from .gui import NewRecordDialog
        dlg = NewRecordDialog(self, self.vsf, self.rid)
        self.wait_window(dlg)
        if dlg.result is None:
            return
        self._apply(dlg.result)

    def _apply(self, rec: Record):
        notes = check_edit(self.vsf, rec.id, rec.subid, rec.data)
        if notes:
            head = '\n'.join('• ' + n for n in notes[:5])
            if not messagebox.askyesno('Замечание по значению',
                                       'Конфигуратор счёл бы это некорректным:\n\n'
                                       + head + '\n\nЗаписать?', parent=self):
                return
        self.vsf.add(rec)
        self.app.dirty = True
        self.app.refresh_all()
        self.app.select_record(rec.id, rec.subid)
        self.refresh()
        if self.tree.exists(f'{rec.id}:{rec.subid}'):
            self.tree.selection_set(f'{rec.id}:{rec.subid}')
            self.tree.see(f'{rec.id}:{rec.subid}')

    def _delete(self):
        rec = self._selected()
        if rec is None:
            return
        if not messagebox.askyesno('Удалить', f'Удалить запись subid={rec.subid}?',
                                   parent=self):
            return
        self.vsf.remove(rec.id, rec.subid)
        self.app.dirty = True
        self.app.refresh_all()
        self.refresh()
