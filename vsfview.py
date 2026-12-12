#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Совместимость со старым запуском.

    python vsfview.py info|blocks|list|dump|csv|json|find|diff ...

Всё это теперь живёт в пакете vsf_tool (см. README.md):
    python -m vsf_tool <команда> ...
"""
import sys

from vsf_tool.cli import main

if __name__ == '__main__':
    sys.exit(main())
