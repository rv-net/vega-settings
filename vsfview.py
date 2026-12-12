#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Точка входа CLI.

    python vsfview.py <команда> ...

При запуске двойным кликом (без аргументов) показывает справку и ждёт Enter,
чтобы окно консоли не закрывалось мгновенно.
"""
import sys

from vsf_tool.cli import main, build_parser


def _double_click_help() -> int:
    build_parser().print_help()
    print()
    try:
        input('Нажмите Enter, чтобы закрыть...')
    except EOFError:
        pass
    return 0


if __name__ == '__main__':
    if len(sys.argv) == 1:
        sys.exit(_double_click_help())
    sys.exit(main())
