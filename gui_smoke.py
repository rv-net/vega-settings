#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Прогон GUI без человека: окно, загрузка, добавление и удаление записей."""
import os
import sys
import tempfile
import tkinter as tk
from tkinter import messagebox

from vsf_tool.codec import Record
from vsf_tool.gui import App, NewRecordDialog, ValueDialog

for _s in (sys.stdout, sys.stderr):
    try:
        if not _s.isatty():
            _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

path = sys.argv[1]
ok = fail = 0


def check(name, cond, detail=''):
    global ok, fail
    if cond:
        ok += 1
        print(f'  OK   {name}')
    else:
        fail += 1
        print(f'  FAIL {name} {detail}')


root = tk.Tk()
root.withdraw()
# автоподтверждение вопросов (удаление, замена)
messagebox.askyesno = lambda *a, **k: True

app = App(root, path)
root.update()

check('окно создано', app.vsf is not None)
check('блоки загружены', len(app.tree_blocks.get_children()) > 0)

first = app.tree_blocks.get_children()[0]
app.tree_blocks.selection_set(first)
root.update()
check('выбор блока', len(app.tree_recs.get_children()) > 0)

rec_iid = app.tree_recs.get_children()[0]
app.tree_recs.selection_set(rec_iid)
root.update()
check('выбор записи', bool(app.detail.get('1.0', 'end').strip()))

# --- диалог правки
rec = app.selected_record()
dlg = ValueDialog(root, rec)
root.update()
check('диалог правки открылся', dlg.winfo_exists() == 1)
dlg.kind.set('hex')
dlg.value.set('aa bb')
dlg._update_preview()
check('hex кодируется', dlg._encode() == b'\xaa\xbb')
dlg.destroy()

# --- диалог добавления
before = len(app.vsf.records)
new_id = 4242
newdlg = NewRecordDialog(root, app.vsf, new_id)
root.update()
check('диалог добавления открылся', newdlg.winfo_exists() == 1)
newdlg.id_var.set(str(new_id))
newdlg.sub_var.set('7')
newdlg.kind.set('hex')
newdlg.value.set('de ad be ef')
newdlg._update()
check('подсказка про неизвестный id', 'нет в таблице' in newdlg.id_hint.cget('text'),
      repr(newdlg.id_hint.cget('text')))
newdlg._ok()
root.update()
check('диалог вернул запись', newdlg.result is not None and
      newdlg.result.id == new_id and newdlg.result.subid == 7)

app.vsf.add(newdlg.result)
app.dirty = True
app.refresh_all()
app.select_record(new_id, 7)
root.update()
check('запись появилась в модели', app.vsf.get(new_id, 7) is not None)
check('запись видна в таблице', app.tree_recs.exists(f'{new_id}:7'))
check('блок появился в списке', app.tree_blocks.exists(str(new_id)))
check('запись выделена', app.selected_record() is not None and
      app.selected_record().id == new_id)

# --- порядок: новый id встал на своё место
ids = [r.id for r in app.vsf.records]
check('порядок по возрастанию id', ids == sorted(ids), str(ids[:8]))

# --- удаление
app.delete_selected()
root.update()
check('запись удалена', app.vsf.get(new_id, 7) is None)
check('блок исчез из списка', not app.tree_blocks.exists(str(new_id)))

# --- сохранение и подпись
tmp = os.path.join(tempfile.gettempdir(), 'gui_add_test.vsf')
app.vsf.add(Record(4243, 0, b'\x01'))
app.vsf.save(tmp)
from vsf_tool.codec import VsfFile
saved = VsfFile.load(tmp)
check('после сохранения подпись верна', saved.signature_ok())
check('сохранённая запись на месте', saved.get(4243, 0) is not None)
os.unlink(tmp)

root.destroy()
print(f'\nитого: OK {ok}, FAIL {fail}')
raise SystemExit(0 if fail == 0 else 1)
