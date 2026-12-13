# -*- coding: utf-8 -*-
"""Подсказки для диалогов ввода: что именно вводить и в каком виде.

Задача — не заставлять человека помнить формат наизусть: у каждой настройки
есть короткое пояснение, пример и, если значений мало, список для выбора.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .sizes import VALUE_SETS
from .validate import GNSS_SYSTEMS


@dataclass(frozen=True)
class Hint:
    text: str                       # что вводить
    example: str = ''               # пример значения
    kind: str = 'hex'               # предлагаемый тип ввода
    choices: tuple = field(default=())   # ((значение, подпись), ...)


# id -> подсказка
HINTS: dict[int, Hint] = {
    3001: Hint('Адрес сервера в виде «хост:порт». Порт — до 5 цифр, можно '
               'добавить &sim1 или &sim2. Второй адрес (резервный) хранится '
               'в том же поле через NUL. Оба адреса вместе — не больше 32 байт.',
               'vega.example.ru:21124', 'string'),
    3005: Hint('Идентификатор терминала на сервере (целое 4 байта), '
               'отдельный для каждого сервера', '7', 'int'),
    3002: Hint('APN точки доступа оператора связи, например internet',
               'internet', 'string'),
    3003: Hint('Код запроса баланса СИМ-карты (USSD или SMS-команда)',
               '*100#', 'string'),
    3004: Hint('4 байта: включено (0/1), период (0, 200, 231), '
               'поле 2 (0 или 3), флаг (0/1)', '00 c8 00 01', 'hex'),
    3006: Hint('Использовать PIN для этого сервера: 1 — нет, 2 — да', '1', 'u8',
               (('1', 'PIN не используется'), ('2', 'PIN используется'))),
    3007: Hint('PIN-код авторизации на сервере, строка до 4 символов', '3256', 'string'),
    3108: Hint('Флаг системы позиционирования: 0 — выключена, 1 — включена',
               '1', 'u8', (('0', 'выключена'), ('1', 'включена'))),
    3109: Hint('Фильтры приёмника GNSS. Поля размером 1 и 2 байта',
               '00', 'hex'),
    3251: Hint('PIN-код доступа к устройству, строка до 4 символов', '9876', 'string'),
    3252: Hint('Использовать PIN-код: 0 — нет, 1 — да', '1', 'u8',
               (('0', 'не использовать'), ('1', 'использовать'))),
    3253: Hint('Авторизованный телефон в формате +7XXXXXXXXXX', '+79000000000', 'string'),
    3255: Hint('PIN-код доступа, строка до 17 символов', '1234', 'string'),
    3301: Hint('Геозона: широта и долгота в градусах и радиус в метрах', '', 'hex'),
    4001: Hint('50 байт: id параметра, коэффициент (float), флаг, номер',
               '00 00 00 00 80 3f', 'hex'),
    5500: Hint('84 байта: тип, флаг, тип данных, id параметра, имя, коэффициент',
               '', 'hex'),
    5070: Hint('Имя, под которым устройство видно по Bluetooth', 'Vega', 'string'),
    5499: Hint('Название группы CAN-датчиков', 'ISpace_4wd', 'string'),
}

# блоки, где значение — просто флаг
FLAG_CHOICES = (('0', 'выключено'), ('1', 'включено'))


def hint_for(rid: int, subid: int = 0) -> Hint:
    """Подсказка с учётом subid (для 3108 — имя системы)."""
    if rid == 3108 and 0 <= subid < len(GNSS_SYSTEMS):
        name = GNSS_SYSTEMS[subid]
        return Hint(f'{name}: 0 — выключена, 1 — включена', '1', 'u8',
                    (('0', f'{name}: выключена'), ('1', f'{name}: включена')))
    h = HINTS.get(rid)
    if h and h.choices:
        return h

    # однобайтовые настройки: предлагаем выбор из наблюдавшихся значений
    values = VALUE_SETS.get(rid)
    if values:
        text = h.text if h else 'Значение из списка'
        example = h.example if h else str(values[0])
        if set(values) <= {0, 1}:
            return Hint(text or 'Флаг: 0 — выключено, 1 — включено', example, 'u8',
                        (('0', 'выключено (0)'), ('1', 'включено (1)')))
        return Hint(f'{text} (в наблюдениях: {", ".join(map(str, values))})',
                    example, 'u8',
                    tuple((str(v), f'{v}') for v in values))

    if h:
        return h
    return Hint('', '', 'hex', ())


def suggest_kind(rid: int, size: int, is_text: bool = False) -> str:
    """Какой тип ввода предложить по умолчанию."""
    h = HINTS.get(rid)
    if h:
        return h.kind
    if size == 1:
        return 'u8'
    if is_text:
        return 'string'
    return 'hex'


def flag_only(size: int, kind: str) -> bool:
    """Значение — один байт-флаг: удобнее выбрать из двух вариантов."""
    return size == 1 and kind == 'u8'



