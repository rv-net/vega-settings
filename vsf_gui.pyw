#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Запуск графического интерфейса без консольного окна (двойной клик по файлу)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from vsf_tool.gui import run  # noqa: E402

run(sys.argv[1] if len(sys.argv) > 1 else None)
