#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Рисует картинку-заставку для onefile-exe (PyInstaller --splash)."""
import os

from PIL import Image, ImageDraw, ImageFont

W, H = 520, 280
BG = (24, 32, 44)
FG = (238, 242, 248)
ACC = (90, 170, 255)
MUT = (150, 165, 185)

img = Image.new('RGB', (W, H), BG)
d = ImageDraw.Draw(img)

# рамка
d.rectangle([0, 0, W - 1, H - 1], outline=(60, 78, 100), width=2)
# акцентная полоса
d.rectangle([0, 0, 6, H - 1], fill=ACC)


def font(size, bold=False):
    for name in ('segoeuib.ttf' if bold else 'segoeui.ttf',
                 'arialbd.ttf' if bold else 'arial.ttf'):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


d.text((36, 56), 'Vega Settings', font=font(34, True), fill=FG)
d.text((38, 104), 'просмотр, правка и сборка *.vsf', font=font(17), fill=MUT)
d.text((38, 140), 'файлов настроек телематики Vega', font=font(17), fill=MUT)
d.text((38, 202), 'распаковка, подождите…', font=font(15), fill=ACC)

# прогресс-полоска (статичная, для вида)
d.rectangle([38, 232, W - 38, 238], outline=(60, 78, 100))
d.rectangle([38, 232, 38 + int((W - 76) * 0.35), 238], fill=ACC)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
out = os.path.join(ROOT, 'assets', 'splash.png')
os.makedirs(os.path.dirname(out), exist_ok=True)
img.save(out)
print('splash:', out, img.size)


