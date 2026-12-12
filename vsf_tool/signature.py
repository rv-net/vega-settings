# -*- coding: utf-8 -*-
"""Вычисление 8-байтовой подписи файла настроек.

Алгоритм восстановлен по дизассемблеру
`libmobile_mt_configurator_arm64-v8a.so` (Android-сборка конфигуратора):

    VegaSettingsSaver::addCertifityInConfig(QByteArray &config, tea_context &ctx)
        tea_certify_init(ctx, key)                  // key = VegaSettingsSaver::mSignKey
        tea_certify_update(ctx, config.data + 8, config.size - 8)
        tea_certify_finish(ctx)
        config.data[0..7] = ctx.result

То есть подпись покрывает всё, что идёт **после** первых 8 байт: строку
"SETTINGS", поле версии и все записи. Считается как CBC-MAC на TEA:
каждый 8-байтовый блок читается как два big-endian u32, складывается по XOR
с текущим состоянием и прогоняется через 32 раунда TEA.

Проверено на трёх файлах разного размера (113, 19 978 и 25 493 байта) —
подпись совпала байт в байт.
"""
from __future__ import annotations

import struct

M = 0xFFFFFFFF
DELTA = 0x9E3779B9

# VegaSettingsSaver::mSignKey — 16 байт из .data конфигуратора
SIGN_KEY = bytes.fromhex('8a5221607006f547fbaa998dfa9eadc6')
_K = struct.unpack('<4I', SIGN_KEY)
SIGN_SIZE = 8


def tea_encrypt(v0: int, v1: int, k=_K) -> tuple[int, int]:
    """Один блок TEA (32 раунда, delta 0x9E3779B9), 32-битная арифметика."""
    s = 0
    k0, k1, k2, k3 = k
    for _ in range(32):
        s = (s + DELTA) & M
        v0 = (v0 + ((((v1 << 4) + k0) & M) ^ ((v1 + s) & M) ^ (((v1 >> 5) + k1) & M))) & M
        v1 = (v1 + ((((v0 << 4) + k2) & M) ^ ((v0 + s) & M) ^ (((v0 >> 5) + k3) & M))) & M
    return v0, v1


def certify(body: bytes) -> bytes:
    """Подпись по «телу» файла — всем байтам начиная со смещения 8."""
    v0 = v1 = 0
    i, n = 0, len(body)
    while i + 8 <= n:
        blk = body[i:i + 8]
        v0, v1 = tea_encrypt(v0 ^ int.from_bytes(blk[0:4], 'big'),
                             v1 ^ int.from_bytes(blk[4:8], 'big'))
        i += 8
    if i < n:                                    # хвост добивается нулями
        rem = body[i:] + b'\x00' * (8 - (n - i))
        v0, v1 = tea_encrypt(v0 ^ int.from_bytes(rem[0:4], 'big'),
                             v1 ^ int.from_bytes(rem[4:8], 'big'))
    return struct.pack('<II', v0, v1)


def sign_file_bytes(file_bytes: bytes) -> bytes:
    """Подпись для полного содержимого файла (берётся от байта 8)."""
    return certify(file_bytes[SIGN_SIZE:])


def check_file_bytes(file_bytes: bytes) -> bool:
    """Совпадает ли подпись в файле с расчётной."""
    if len(file_bytes) < SIGN_SIZE:
        return False
    return file_bytes[:SIGN_SIZE] == sign_file_bytes(file_bytes)
