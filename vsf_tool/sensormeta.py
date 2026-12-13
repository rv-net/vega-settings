# -*- coding: utf-8 -*-
"""Типы, ширины и единицы датчиков из открытого проекта vega-ha-integration.

Это **второй слой** поверх `sensors.py`: имена там взяты из таблицы самого
конфигуратора, а здесь — сведения о величине, полученные в проекте
dsultanr/vega-ha-integration по живому обмену с трекером.

Слои сознательно не смешиваются: у части номеров смысл в двух источниках
расходится (см. docs/CROSSREF.md), поэтому тип и единица показываются как
подсказка с пометкой источника, а не как название настройки.
"""
from __future__ import annotations

# id -> (тип, ширина в байтах или 0, знаковый, единица)
# тип: 'int', 'float', 'bool', 'string'
META: dict[int, tuple[str, int, bool, str]] = {
    3: ('string', 0, False, ''),
    4: ('string', 0, False, ''),
    9: ('int', 4, False, ''),
    11: ('int', 1, False, ''),
    25: ('int', 1, False, ''),
    30: ('int', 1, False, ''),
    109: ('int', 1, False, ''),
    110: ('int', 1, False, ''),
    113: ('float', 4, False, ''),
    114: ('int', 1, False, ''),
    115: ('int', 2, False, ''),
    1241: ('int', 1, False, ''),
    1250: ('float', 4, False, '°C'),
    1252: ('float', 4, False, 'В'),
    1253: ('float', 4, False, 'В'),
    2005: ('int', 1, False, 'CSQ'),
    2800: ('int', 2, False, 'км'),
    2801: ('int', 1, False, 'км/ч'),
    2803: ('int', 1, False, '%'),
    2804: ('int', 2, False, 'км'),
    2806: ('bool', 1, False, ''),
    2807: ('int', 2, False, 'км'),
    2811: ('int', 1, False, '%'),
    2812: ('int', 2, False, 'км'),
    2813: ('int', 1, False, ''),
    2816: ('int', 1, True, '°C'),
    2817: ('int', 1, False, ''),
    2830: ('bool', 1, False, ''),
    2831: ('bool', 1, False, ''),
    2832: ('bool', 1, False, ''),
    2833: ('bool', 1, False, ''),
    2834: ('bool', 1, False, ''),
    2836: ('bool', 1, False, ''),
    2843: ('bool', 1, False, ''),
    2850: ('bool', 1, False, ''),
    2898: ('int', 1, True, '°C'),
    2901: ('int', 1, True, '°C'),
    2902: ('int', 1, True, '°C'),
    2905: ('bool', 1, False, ''),
    2906: ('float', 4, False, '°C'),
    2907: ('int', 1, False, ''),
    2910: ('bool', 1, False, ''),
    2912: ('int', 1, False, ''),
    2913: ('int', 1, False, ''),
    2914: ('int', 1, False, ''),
    2916: ('int', 1, False, ''),
    2917: ('int', 1, True, '°C'),
    2918: ('int', 1, False, ''),
    2920: ('int', 1, True, '°C'),
    2922: ('float', 4, False, 'В'),
    2923: ('float', 4, False, 'А'),
    2924: ('int', 1, False, ''),
    2925: ('int', 1, False, ''),
}

_TYPES = {'int': 'целое', 'float': 'дробное', 'bool': 'да/нет', 'string': 'строка'}


def describe(num: int) -> str:
    """Короткая подпись: «целое 2 байта, км» или пустая строка."""
    meta = META.get(num)
    if not meta:
        return ''
    kind, width, signed, unit = meta
    parts = [_TYPES.get(kind, kind)]
    if width and kind != 'string':
        parts[-1] += f' {width} байт' + ('а' if width in (2, 3, 4) else '')
    if signed:
        parts.append('со знаком')
    if unit:
        parts.append(unit)
    return ', '.join(parts)
