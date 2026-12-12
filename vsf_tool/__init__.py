# -*- coding: utf-8 -*-
"""Просмотрщик/редактор файлов настроек автомобильной телематики Vega (*.vsf)."""

from .version import __version__, APP_NAME  # noqa: F401
from .codec import VsfFile, Record, HeaderPolicy, VsfError  # noqa: F401
