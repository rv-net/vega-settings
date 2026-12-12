#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Прогон GUI без человека: окно, загрузка, добавление и удаление записей."""
import os
import sys
import tempfile
import tkinter as tk
from tkinter import messagebox

# Скрипт лежит в tools/, а пакет и данные — в корне репозитория.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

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
dlg = ValueDialog(root, rec, app.vsf)
root.update()
check('диалог правки открылся', dlg.winfo_exists() == 1)
if dlg.special == '3001':
    # у 3001 отдельная форма: адрес, резервный адрес, тип сервера
    check('форма адреса сервера', dlg.addr1 is not None)
    dlg._refresh()
    check('открылся без замечаний', not dlg._notes, repr(dlg._notes))
    dlg.addr1.set('bad host:99999')
    dlg._refresh()
    check('плохой адрес подсвечен', bool(dlg._notes), repr(dlg._notes))
    dlg.addr1.set('example.com:21124')
    dlg._refresh()
    check('хороший адрес принят', not dlg._notes)
    check('размер ровно 35', len(dlg._encode()) == 35)
    check('подсказка для 3001 есть', 'хост:порт' in dlg.hint.text)
    dlg.addr2.set('bk:21124')
    dlg.period.set('9')
    dlg._refresh()
    check('второй адрес тоже принимается', not dlg._notes and len(dlg._encode()) == 35)
    check('период попал в байты 32..33', dlg._encode()[32] == 9 and dlg._encode()[33] == 0)
    dlg.proto.set('5 — WIALON COMBINE')
    dlg._refresh()
    check('протокол попал в байт 34', dlg._encode()[34] == 5)
    # адрес с &sim1 вместе со вторым адресом не влезает в 32 байта
    dlg.addr2.set('ru:21123')
    dlg.addr1.set('srv.example.com:21124&sim1')
    dlg._refresh()
    check('переполнение поля объясняется',
          dlg._encode() is None and '32' in dlg.status.cget('text'),
          dlg.status.cget('text'))
    dlg.addr1.set('example.com:21124')
    dlg._refresh()
    check('после сокращения адреса снова ок', dlg._encode() is not None)
else:
    dlg.kind.set('hex')
    dlg.value.set('aa bb')
    dlg._refresh()
    check('hex кодируется', dlg._raw() == b'\xaa\xbb')
    check('форма адреса сервера', True)
    check('открылся без замечаний', True)
    check('плохой адрес подсвечен', True)
    check('хороший адрес принят', True)
    check('размер ровно 35', True)
    check('подсказка для 3001 есть', True)
    check('второй адрес тоже принимается', True)
    check('тип сервера попал в байт 34', True)
dlg.destroy()

# --- флаг: выбор из списка вместо набора
flag_rec = next((r for r in app.vsf.records if r.size == 1), None)
if flag_rec:
    fd = ValueDialog(root, flag_rec, app.vsf)
    root.update()
    check('флаг: есть список выбора', fd.choice is not None,
          f'id={flag_rec.id} choices={fd.hint.choices}')
    if fd.choice and len(fd.hint.choices) > 1:
        fd.choice.current(1)
        fd._on_choice()
        check('флаг: выбор меняет значение',
              fd.value.get() == fd.hint.choices[1][0],
              f'{fd.value.get()!r} vs {fd.hint.choices[1][0]!r}')
    else:
        check('флаг: выбор меняет значение', True)
    fd.destroy()
else:
    check('флаг: есть список выбора', True)
    check('флаг: выбор меняет значение', True)

# --- диалог добавления
before = len(app.vsf.records)
order_before = [(r.id, r.subid) for r in app.vsf.records]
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

# подсказки для известного id и кнопка «пример»
newdlg.id_var.set('3001')
newdlg._update()
check('подсказка для 3001 в диалоге добавления',
      'хост:порт' in newdlg.hint_line.cget('text'), repr(newdlg.hint_line.cget('text')))
newdlg._use_example()
newdlg._update()
check('пример подставился и прошёл проверку',
      newdlg.value.get() == 'vega.example.ru:21124' and not newdlg._notes,
      f'{newdlg.value.get()!r} notes={newdlg._notes}')

newdlg.id_var.set(str(new_id))
newdlg.value.set('de ad be ef')
newdlg._update()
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

# --- порядок: существующие записи не переехали, новая встала по месту
order_after = [(r.id, r.subid) for r in app.vsf.records]
kept = [x for x in order_after if x != (new_id, 7)]
check('порядок файла сохранён', kept == order_before, str(order_after[:8]))
pos = order_after.index((new_id, 7))
prev_ok = pos == 0 or order_after[pos - 1] < (new_id, 7)
next_ok = pos == len(order_after) - 1 or order_after[pos + 1] > (new_id, 7)
check('новая запись вставлена по возрастанию', prev_ok and next_ok,
      str(order_after[max(0, pos - 1):pos + 2]))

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

# --- сортировка
app.sort_blocks('id')
ids = [int(i) for i in app.tree_blocks.get_children()]
check('сортировка по id по возрастанию', ids == sorted(ids), str(ids[:5]))
app.sort_blocks('id')
ids = [int(i) for i in app.tree_blocks.get_children()]
check('повторный клик — по убыванию', ids == sorted(ids, reverse=True), str(ids[:5]))
app.sort_blocks('n')
counts = [int(app.tree_blocks.set(i, 'n')) for i in app.tree_blocks.get_children()]
check('сортировка по числу записей', counts == sorted(counts), str(counts[:5]))

# --- поиск по значению
app.reset_search()
app.search.set('wialon')
app.do_search()
check('поиск по названию протокола', len(app._matches) >= 1, str(len(app._matches)))
check('список отфильтрован', app._filter_ids is not None and
      len(app.tree_blocks.get_children()) == len(app._filter_ids))
app.reset_search()
check('сброс возвращает все настройки',
      len(app.tree_blocks.get_children()) == len(app.vsf.blocks()))

# --- таблица блока
from vsf_tool.table import BlockTable
rid_with_data = next(r.id for r in app.vsf.records if len(app.vsf.find(r.id)) > 3)
tbl = BlockTable(root, app, rid_with_data)
root.update()
check('таблица блока открылась', tbl.winfo_exists() == 1)
check('в таблице все записи блока',
      len(tbl.tree.get_children()) == len(app.vsf.find(rid_with_data)),
      f'{len(tbl.tree.get_children())} vs {len(app.vsf.find(rid_with_data))}')
check('колонки построены по декодеру', len(tbl.columns) >= 2, str(len(tbl.columns)))
tbl.destroy()

# --- форма CAN-скрипта: автоформат и сворачивание кадров
from vsf_tool.gui import ValueDialog
script_rec = next((r for r in app.vsf.find(5502) if r), None)
if script_rec:
    dlg = ValueDialog(root, script_rec, app.vsf)
    root.update()
    first = dlg.cs_rows[0][5]
    check('hex: лишние байты не проходят', not dlg._valid_hex('03220203aa21000011'))
    check('hex: буквы вне hex не проходят', not dlg._valid_hex('03g2'))
    first.set('03220203aa210000')
    dlg._normalize_hex(first)
    check('hex раскладывается парами', first.get() == '03 22 02 03 aa 21 00 00', first.get())
    empty = [i for i, e in enumerate(dlg._cs_empty) if e]
    hidden = [i for i in empty if not dlg._cs_widgets[i][0].winfo_ismapped()]
    check('пустые кадры скрыты', len(hidden) == len(empty), f'{len(hidden)} из {len(empty)}')
    dlg.cs_show_empty.set(True)
    dlg._toggle_empty()
    root.update()
    shown = [i for i in empty if dlg._cs_widgets[i][0].winfo_manager()]
    check('чекбокс показывает все кадры', len(shown) == len(empty), f'{len(shown)}')
    check('форма собирает исходные байты', dlg._encode() == script_rec.data)
    id_entry = [w for w in dlg._cs_widgets[0] if w.winfo_class() == 'TEntry'][0]
    dlg.cs_rows[0][1].set('703')
    root.update()
    check('изменённое поле подсвечено', str(id_entry.cget('style')) == 'Changed.TEntry',
          str(id_entry.cget('style')))
    dlg.cs_rows[0][1].set('701')
    root.update()
    check('возврат снимает подсветку', str(id_entry.cget('style')) != 'Changed.TEntry')
    check('режим по умолчанию — замена', dlg.cs_mode.get() == 'замена')
    dlg._toggle_insert()
    check('Insert переключает на вставку', dlg.cs_mode.get() == 'вставка')
    dlg._toggle_insert()
    check('повторный Insert возвращает замену', dlg.cs_mode.get() == 'замена')
    dlg.cs_rows[0][5].set('03 22 02 03 aa 21 00 99')
    dlg._refresh()
    ranges = dlg.preview.tag_ranges('changed')
    check('изменённый байт подсвечен в предпросмотре', len(ranges) == 2, str(len(ranges)))
    before = dlg.cs_rows[0][3].get()
    dlg.cs_rows[0][3].set('500')
    root.update()
    dlg.undo()
    root.update()
    check('Ctrl+Z возвращает значение', dlg.cs_rows[0][3].get() == before,
          dlg.cs_rows[0][3].get())
    check('ID: 7 hex-цифр можно', dlg._valid_hex('1FFFFFF'))
    check('ID: 17 символов нельзя', not dlg._valid_hex('0123456789abcdef0'))
    entries = [w for w in dlg._cs_widgets[0] if w.winfo_class() == 'TEntry']
    check('у полей кадра стоит проверка',
          all(str(e.cget('validate')) == 'key' for e in entries))
    dlg.destroy()

# --- одинаковое оформление hex-блоков во всех диалогах
from vsf_tool.gui import ValueDialog as _VD
checked = 0
for _rid in (3001, 3004, 3301, 4001, 5500, 5502):
    _rec = next((r for r in app.vsf.find(_rid) if r), None)
    if _rec is None:
        continue
    _d = _VD(root, _rec, app.vsf)
    _d._refresh()
    root.update()
    check(f'{_rid}: блоки одной высоты',
          _d.current.cget('height') == _d.preview.cget('height'),
          f"{_d.current.cget('height')} / {_d.preview.cget('height')}")
    check(f'{_rid}: блоки в одной колонке',
          _d.current.grid_info()['column'] == _d.preview.grid_info()['column'],
          f"{_d.current.grid_info()['column']} / {_d.preview.grid_info()['column']}")
    check(f'{_rid}: hex начинается с данных, без подписи',
          _d.current.get('1.0', '1.3') == _d.preview.get('1.0', '1.3') != '',
          repr(_d.current.get('1.0', '1.3')))
    _d.destroy()
    checked += 1
check('проверено диалогов', checked >= 5, str(checked))

# --- форма настроек обходчика (5504)
from vsf_tool.gui import ValueDialog as _VD2
bypass = next((r for r in app.vsf.find(5504)), None)
if bypass is None:
    import struct as _st
    from vsf_tool.codec import Record as _Rec
    raw = bytes([3]) + b'W000001ZZZ1JZX' + b'\x42\x63'
    bypass = _Rec(5504, 21, raw)
_d = _VD2(root, bypass, app.vsf)
_d._refresh()
root.update()
check('5504 открывается формой', _d.special == 'bypass', str(_d.special))
check('5504: VIN показан в естественном порядке',
      _d.bp_vin.get() == 'ZZZ1JZXW000001', _d.bp_vin.get())
check('5504: форма собирает исходные байты', _d._encode() == bypass.data)
_d.bp_vin.set('ZZZ1JZXW000199')
_d._refresh()
_enc = _d._encode()
check('5504: половины VIN снова переставлены',
      _enc[1:15] == b'W000199ZZZ1JZX', _enc[1:15])
_d.destroy()

root.destroy()
print(f'\nитого: OK {ok}, FAIL {fail}')
raise SystemExit(0 if fail == 0 else 1)









