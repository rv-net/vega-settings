# -*- coding: utf-8 -*-
"""Тесты без файлов от устройства: всё строится в памяти.

    python -m unittest discover -s tests -v
"""
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vsf_tool import signature, valuefmt  # noqa: E402
from vsf_tool.codec import VsfFile, Record, HeaderPolicy  # noqa: E402


def make_file(records, signature_ok=True):
    """Собрать валидный файл с нуля."""
    return VsfFile(records).to_bytes()


class TestSignature(unittest.TestCase):
    def test_covers_everything_after_8(self):
        body = b'SETTINGS' + struct.pack('<Q', 92) + b'\x01\x02\x03'
        sig = signature.certify(body)
        self.assertEqual(len(sig), 8)
        self.assertEqual(signature.certify(body), sig)          # детерминирована
        self.assertNotEqual(signature.certify(body + b'\x01'), sig)

    def test_zero_tail_padding(self):
        """Хвост добивается нулями — это свойство алгоритма, а не ошибка."""
        body = b'SETTINGS' + struct.pack('<Q', 92) + b'\x01\x02\x03'
        self.assertEqual(signature.certify(body), signature.certify(body + b'\x00'))

    def test_file_signature_roundtrip(self):
        blob = make_file([Record(3001, 0, b'host:1234\x00')])
        self.assertTrue(signature.check_file_bytes(blob))
        broken = bytearray(blob)
        broken[30] ^= 0xFF
        self.assertFalse(signature.check_file_bytes(bytes(broken)))


class TestCodec(unittest.TestCase):
    def test_roundtrip_is_byte_exact(self):
        recs = [Record(3001, 0, b'example.com:21124\x00'),
                Record(3002, 0, b'internet\x00'),
                Record(5004, 0, b'\x03')]
        blob = make_file(recs)
        self.assertEqual(VsfFile.from_bytes(blob).to_bytes(), blob)

    def test_body_starts_with_magic(self):
        blob = make_file([Record(5004, 0, b'\x03')])
        self.assertEqual(blob[8:16], b'SETTINGS')
        self.assertEqual(struct.unpack_from('<Q', blob, 16)[0], 92)
        self.assertEqual(len(blob), 24 + 6 + 1)

    def test_validate_ok(self):
        v = VsfFile.from_bytes(make_file([Record(5004, 0, b'\x03')]))
        self.assertEqual(v.validate(), [])

    def test_broken_signature_detected(self):
        blob = bytearray(make_file([Record(5004, 0, b'\x03')]))
        blob[0] ^= 0xFF
        v = VsfFile.from_bytes(bytes(blob))
        self.assertTrue(any('подпись' in p for p in v.validate()))

    def test_add_keeps_order(self):
        v = VsfFile()
        for rid in (5004, 3001, 4001):
            v.add(Record(rid, 0, b'\x01'))
        self.assertEqual([r.id for r in v.records], [3001, 4001, 5004])

    def test_add_replaces_same_id_subid(self):
        v = VsfFile([Record(5004, 0, b'\x01')])
        v.add(Record(5004, 0, b'\x02'))
        self.assertEqual(len(v.records), 1)
        self.assertEqual(v.get(5004, 0).data, b'\x02')

    def test_remove(self):
        v = VsfFile([Record(5004, 0, b'\x01'), Record(5004, 1, b'\x02')])
        self.assertEqual(v.remove(5004, 0), 1)
        self.assertEqual(len(v.records), 1)
        self.assertEqual(v.remove(5004), 1)
        self.assertEqual(v.remove(5004), 0)

    def test_preserve_policy_keeps_signature(self):
        v = VsfFile.from_bytes(make_file([Record(5004, 0, b'\x01')]))
        blob = v.to_bytes()
        v.add(Record(5004, 1, b'\x02'))
        kept = v.to_bytes(HeaderPolicy.preserve())
        self.assertEqual(kept[:8], blob[:8])
        self.assertFalse(signature.check_file_bytes(kept))
        # а с пересчётом (по умолчанию) подпись снова валидна
        self.assertTrue(signature.check_file_bytes(v.to_bytes()))


class TestValueFmt(unittest.TestCase):
    def test_string_has_nul(self):
        self.assertEqual(valuefmt.encode('string', 'тест'), 'тест'.encode('cp1251') + b'\x00')

    def test_u8_range(self):
        self.assertEqual(valuefmt.encode('u8', '255'), b'\xff')
        with self.assertRaises(ValueError):
            valuefmt.encode('u8', '256')

    def test_hex_odd_length(self):
        self.assertEqual(valuefmt.encode('hex', 'aa bb'), b'\xaa\xbb')
        with self.assertRaises(ValueError):
            valuefmt.encode('hex', 'aab')

    def test_float(self):
        self.assertEqual(valuefmt.encode('float', '1'), struct.pack('<f', 1.0))

    def test_to_text_roundtrip(self):
        for kind, data in (('string', b'abc\x00'), ('hex', b'\x01\x02'),
                           ('u8', b'\x07'), ('int', b'\x01\x00'), ('float', struct.pack('<f', 2.5))):
            self.assertEqual(valuefmt.encode(kind, valuefmt.to_text(kind, data))[:len(data)],
                             data[:len(valuefmt.encode(kind, valuefmt.to_text(kind, data)))])


class TestBlockLayout(unittest.TestCase):
    """Разметка блоков 3001 / 3004 / 4001 / 5500 (восстановлена по коду и данным)."""

    def _fields(self, rec):
        from vsf_tool.decode import describe
        return {x['name']: x['value'] for x in describe(rec)['fields']}

    def test_3001_two_addresses_period_protocol(self):
        body = b'example.com:21124\x00bk:21124\x00'.ljust(32, b'\x00')
        payload = body + struct.pack('<H', 9) + b'\x05'
        self.assertEqual(len(payload), 35)
        f = self._fields(Record(3001, 0, payload))
        self.assertEqual(f['адрес 1'], 'example.com:21124')
        self.assertEqual(f['адрес 2'], 'bk:21124')
        self.assertEqual(f['период связи, мин'], 9)
        self.assertEqual(f['протокол'], 5)

    def test_3001_single_address(self):
        body = b'host:1\x00'.ljust(32, b'\x00')
        payload = body + struct.pack('<H', 0) + b'\x03'
        self.assertEqual(len(payload), 35)
        f = self._fields(Record(3001, 1, payload))
        self.assertEqual(f['адрес 1'], 'host:1')
        self.assertNotIn('адрес 2', f)
        self.assertEqual(f['период связи, мин'], 0)
        self.assertEqual(f['протокол'], 3)

    def test_3004_bytes(self):
        f = self._fields(Record(3004, 0, b'\x00\xc8\x00\x01'))
        self.assertEqual(f['включено'], 0)
        self.assertEqual(f['период'], 200)
        self.assertEqual(f['флаг 2'], 1)

    def test_4001_condition_layout(self):
        data = struct.pack('<HfB', 1341, 1.0, 0) + b'\x00' * 43
        self.assertEqual(len(data), 50)
        f = self._fields(Record(4001, 1, data))
        self.assertIn('стали меньше 1', f['условие 1'])

    def test_5500_fields(self):
        d = bytearray(84)
        d[0], d[1], d[8] = 8, 1, 3
        struct.pack_into('<H', d, 9, 2800)
        name = 'Одометр (км)'.encode('cp1251')
        d[11:11 + len(name)] = name
        struct.pack_into('<i', d, 65, -1)
        struct.pack_into('<f', d, 73, 0.1)
        f = self._fields(Record(5500, 0, bytes(d)))
        self.assertEqual(f['тип записи'], 8)
        self.assertEqual(f['тип данных'], 3)
        self.assertEqual(f['id параметра'], 2800)
        self.assertEqual(f['имя'], 'Одометр (км)')
        self.assertEqual(f['int32 @65'], -1)
        self.assertAlmostEqual(f['коэффициент'], 0.1, places=5)


    def test_3255_pin_and_flag(self):
        payload = b'#!961516\x00' + b'\x00' * 8 + b'\x01'
        self.assertEqual(len(payload), 18)
        f = self._fields(Record(3255, 0, payload))
        self.assertEqual(f['PIN-код'], '#!961516')
        self.assertEqual(f['флаг'], 1)

    def test_5504_detour_id(self):
        # запись из дампа устройства: тип + 14 символов + два байта
        data = bytes.fromhex('03573030303030315a5a5a314a5a58') + b'Bc'
        f = self._fields(Record(5504, 21, data))
        self.assertEqual(f['тип'], 3)
        self.assertEqual(f['идентификатор'], 'W000001ZZZ1JZX')
        # половины по 7 символов в записи переставлены — VIN без первых трёх
        self.assertEqual(f['похоже на VIN'], 'ZZZ1JZXW000001')
        self.assertEqual(f['хвост'], '42 63')

    def test_5500_fields(self):
        d = bytearray(84)
        d[0], d[1], d[8] = 8, 1, 3
        struct.pack_into('<H', d, 9, 2800)
        name = 'Одометр (км)'.encode('cp1251')
        d[11:11 + len(name)] = name
        struct.pack_into('<i', d, 65, -1)
        struct.pack_into('<f', d, 73, 0.1)
        f = self._fields(Record(5500, 0, bytes(d)))
        self.assertEqual(f['тип записи'], 8)
        self.assertEqual(f['тип данных'], 3)
        self.assertEqual(f['id параметра'], 2800)
        self.assertEqual(f['имя'], 'Одометр (км)')
        self.assertEqual(f['int32 @65'], -1)
        self.assertAlmostEqual(f['коэффициент'], 0.1, places=5)


    def test_3255_pin_and_flag(self):
        payload = b'#!961516\x00' + b'\x00' * 8 + b'\x01'
        self.assertEqual(len(payload), 18)
        f = self._fields(Record(3255, 0, payload))
        self.assertEqual(f['PIN-код'], '#!961516')
        self.assertEqual(f['флаг'], 1)

    def test_text_block_uses_generic_decoder(self):
        # 3002 (APN) и 5499 (имя группы) — просто текст с нулями, спецдекодер не нужен
        from vsf_tool.decode import describe
        info = describe(Record(3002, 0, b'internet\x00' + b'\x00' * 54))
        self.assertEqual(info['kind'], 'string')
        self.assertEqual(info['value'], 'internet')


class TestValidation(unittest.TestCase):
    """Правила из SaveFileSettingsVerificator::internalVerify()."""

    def _notes(self, *recs):
        from vsf_tool.validate import check_records
        return check_records(list(recs))

    def test_3001_good_address(self):
        rec = Record(3001, 0, b'example.com:21124\x00' + b'\x00' * 16 + b'\x05')
        self.assertEqual(len(rec.data), 35)
        self.assertEqual(self._notes(rec), [])

    def test_3001_bad_address(self):
        rec = Record(3001, 0, b'http://bad host:99999\x00' + b'\x00' * 11 + b'\x05')
        notes = self._notes(rec)
        self.assertTrue(any('хост:порт' in n for n in notes), notes)

    def test_3001_wrong_size(self):
        notes = self._notes(Record(3001, 0, b'example.com:21124\x00'))
        self.assertTrue(any('размер' in n for n in notes), notes)

    def test_3108_all_off(self):
        recs = [Record(3108, i, b'\x00') for i in range(6)]
        notes = self._notes(*recs)
        self.assertTrue(any('хотя бы одна система' in n for n in notes), notes)

    def test_3108_qzss_without_gps(self):
        vals = [0, 1, 0, 0, 1, 0]          # GPS выкл, QZSS вкл
        notes = self._notes(*[Record(3108, i, bytes([v])) for i, v in enumerate(vals)])
        self.assertTrue(any('QZSS' in n for n in notes), notes)

    def test_3108_glonass_and_beidou(self):
        vals = [1, 1, 0, 1, 0, 0]          # GPS + Glonass + BeiDou
        notes = self._notes(*[Record(3108, i, bytes([v])) for i, v in enumerate(vals)])
        self.assertTrue(any('Glonass' in n and 'BeiDou' in n for n in notes), notes)

    def test_3108_valid_combo(self):
        vals = [1, 1, 1, 0, 1, 1]
        self.assertEqual(self._notes(*[Record(3108, i, bytes([v]))
                                       for i, v in enumerate(vals)]), [])

    def test_size_rules_for_known_blocks(self):
        notes = self._notes(Record(5500, 0, b'\x00' * 10),
                            Record(3004, 0, b'\x01\x02'))
        self.assertEqual(len([n for n in notes if 'размер' in n]), 2, notes)

    def test_observed_fixed_size_is_checked(self):
        """У 5500 размер всегда 84 — другой должен ловиться."""
        notes = self._notes(Record(5500, 0, b'\x00' * 40))
        self.assertTrue(any('84' in n for n in notes), notes)

    def test_variable_length_is_not_checked(self):
        """Имена и списки имеют переменную длину — их не придираем."""
        notes = self._notes(Record(5070, 0, b'MyCar\x00'),
                            Record(3101, 0, b'12345'))
        self.assertEqual([n for n in notes if 'размер' in n], [], notes)

    def test_observed_sizes_come_from_real_files(self):
        from vsf_tool.sizes import SIZES_BY_ID, FILES
        self.assertTrue(FILES, 'нет источников размеров')
        self.assertEqual(SIZES_BY_ID[5500], (84,))
        self.assertGreater(len(SIZES_BY_ID[5070]), 1)


class TestHints(unittest.TestCase):
    """Подсказки в диалогах ввода."""

    def test_3001_hint_and_example(self):
        from vsf_tool.hints import hint_for
        h = hint_for(3001)
        self.assertIn('хост:порт', h.text)
        self.assertEqual(h.kind, 'string')
        self.assertTrue(h.example)

    def test_3108_hint_names_the_system(self):
        from vsf_tool.hints import hint_for
        self.assertIn('GPS', hint_for(3108, 0).text)
        self.assertIn('Glonass', hint_for(3108, 1).text)
        self.assertEqual(len(hint_for(3108, 0).choices), 2)

    def test_unknown_id_has_no_hint(self):
        from vsf_tool.hints import hint_for
        h = hint_for(4242)
        self.assertEqual(h.text, '')
        self.assertEqual(h.choices, ())

    def test_suggest_kind(self):
        from vsf_tool.hints import suggest_kind
        self.assertEqual(suggest_kind(3001, 35), 'string')
        self.assertEqual(suggest_kind(4242, 1), 'u8')
        self.assertEqual(suggest_kind(4242, 8, is_text=True), 'string')
        self.assertEqual(suggest_kind(4242, 8), 'hex')

    def test_example_is_valid(self):
        """Пример из подсказки проходит проверку после дополнения нулями."""
        from vsf_tool.hints import hint_for
        from vsf_tool.validate import check_records, expected_size
        h = hint_for(3001)
        data = h.example.encode('cp1251') + b'\x00'
        want = expected_size(3001)
        data = data.ljust(want, b'\x00')
        data = data[:34] + b'\x05'
        self.assertEqual(check_records([Record(3001, 0, data)]), [])


class TestGeofence(unittest.TestCase):
    """3301 — геозона: широта, долгота, радиус (по файлу конфигуратора)."""

    DATA = struct.pack('<ffI', 55.7558, 37.6173, 250)   # синтетическая зона

    def test_decode(self):
        from vsf_tool.decode import describe
        f = {x['name']: x['value']
             for x in describe(Record(3301, 0, self.DATA))['fields']}
        self.assertAlmostEqual(f['широта'], 55.7558, places=4)
        self.assertAlmostEqual(f['долгота'], 37.6173, places=4)
        self.assertEqual(f['радиус'], 250)

    def test_size_is_12(self):
        from vsf_tool.validate import check_records
        notes = check_records([Record(3301, 0, b'\x00' * 10)])
        self.assertTrue(any('12' in n for n in notes), notes)

    def test_roundtrip_pack(self):
        lat, lon, radius = struct.unpack('<ffI', self.DATA)
        self.assertEqual(struct.pack('<ffI', lat, lon, radius), self.DATA)


class TestSensors(unittest.TestCase):
    """Таблица датчиков: номер из 3004 -> имя (из конфигуратора)."""

    def test_known_numbers(self):
        from vsf_tool import sensors
        self.assertEqual(sensors.english(2), 'Device type')
        self.assertEqual(sensors.english(102), 'Latitude')
        self.assertEqual(sensors.name(103), 'Долгота')

    def test_unknown_number(self):
        from vsf_tool import sensors
        self.assertEqual(sensors.name(999999), '')

    def test_3004_decoder_shows_sensor(self):
        from vsf_tool.decode import describe
        fields = {f['name']: f['value']
                  for f in describe(Record(3004, 102, b'\x00\xc8\x00\x01'))['fields']}
        self.assertEqual(fields['датчик'], 'Широта')
        self.assertEqual(fields['период'], 200)


class TestCanScript(unittest.TestCase):
    """CAN-скрипты (5502) — разметка проверена на файлах конфигуратора."""

    @staticmethod
    def _row(bus, delay, can_id, dlc, count, data):
        header = (dlc << 12) | ((delay // 10) << 2) | (bus - 1)
        return (header.to_bytes(2, 'little') + can_id.to_bytes(4, 'little')
                + bytes([count]) + data)

    def _make(self, repeat=1):
        data = bytearray(82)
        data[0:8] = 'в охрану'.encode('cp1251')
        data[16] = 1 << 5
        rows = [self._row(3, 300, 0x701, 8, 2, bytes.fromhex('03220203aa210000')),
                self._row(2, 10, 0x11, 8, 1, bytes(8)),
                self._row(1, 10, 0, 8, 0, bytes(8)),
                self._row(1, 10, 0, 8, 0, bytes(8))]
        data[17:77] = b''.join(rows)
        data[77] = repeat
        return Record(5502, 0, bytes(data))

    def test_row_fields(self):
        from vsf_tool.decode import decode_can_script
        script = decode_can_script(self._make(repeat=2).data)
        self.assertEqual(script['name'], 'в охрану')
        self.assertEqual(script['repeat'], 2)
        self.assertEqual(script['frame_type'], 1)
        first = script['rows'][0]
        self.assertEqual((first['bus'], first['delay'], first['dlc'], first['count']),
                         (3, 300, 8, 2))
        self.assertEqual(first['can_id'], 0x701)
        self.assertEqual(first['data'].hex(), '03220203aa210000')

    def test_delay_is_step_of_ten(self):
        from vsf_tool.decode import decode_can_script
        for delay in (10, 300, 600, 1000, 5000, 10230):
            built = self._row(2, delay, 0x394, 8, 1, bytes(8))
            header = int.from_bytes(built[:2], 'little')
            self.assertEqual(((header >> 2) & 0x3FF) * 10, delay)
            self.assertEqual((header & 3) + 1, 2)
            self.assertEqual(header >> 12, 8)

    def test_describe_frames(self):
        from vsf_tool.decode import describe
        fields = {f['name']: f['value'] for f in describe(self._make())['fields']}
        self.assertEqual(fields['кадр 1'], 'CAN3, ID 701, 300 мс, DLC 8, ×2')
        self.assertEqual(fields['кадр 2'], 'CAN2, ID 011, 10 мс, DLC 8, ×1')
        self.assertEqual(fields['повторов'], 1)


class TestScenario(unittest.TestCase):
    """Сценарии (4001): условия, режим, действия, CAN-скрипт."""

    def _make(self):
        import struct
        data = bytearray(50)
        data[0:7] = struct.pack('<HfB', 1341, 1.0, 0)
        data[7] = 1                      # все условия
        data[42], data[43] = 1, 0        # выход 1 включить
        data[44], data[45] = 7, 5        # выход 7 выключить через 5 с
        data[49] = 5 << 2                # выбор 5 -> слот 4 в записи
        return Record(4001, 0, bytes(data))

    def test_decode(self):
        from vsf_tool.decode import decode_scenario
        sc = decode_scenario(self._make().data)
        self.assertEqual(sc['match'], 'all')
        self.assertEqual(sc['conditions'][0]['sensor'], 1341)
        self.assertEqual(sc['conditions'][0]['comparison'], 0)
        self.assertEqual(sc['conditions'][0]['value'], 1.0)
        self.assertIsNone(sc['conditions'][1])
        self.assertEqual((sc['on'], sc['off'], sc['off_s']), (1, 7, 5))
        self.assertEqual(sc['slot'], 4)

    def test_describe(self):
        from vsf_tool.decode import describe
        fields = {f['name']: f['value'] for f in describe(self._make())['fields']}
        self.assertIn('стали меньше 1', fields['условие 1'])
        self.assertEqual(fields['выход включить'], '№1')
        self.assertEqual(fields['выход выключить'], '№7 на 5 с')
        self.assertEqual(fields['CAN-скрипт'], 'слот 5')


class TestOverwriteEdit(unittest.TestCase):
    """Режим замены в hex-полях формы."""

    def test_at_start(self):
        from vsf_tool.gui import ValueDialog
        text, pos = ValueDialog._overwrite_at('03 22 02 03', 0, 'f')
        self.assertEqual(text, 'f3 22 02 03')
        self.assertEqual(pos, 1)

    def test_in_middle(self):
        from vsf_tool.gui import ValueDialog
        text, pos = ValueDialog._overwrite_at('03 22 02 03', 4, 'f')
        self.assertEqual(text, '03 2f 02 03')
        self.assertEqual(pos, 6)

    def test_append_at_end(self):
        from vsf_tool.gui import ValueDialog
        text, pos = ValueDialog._overwrite_at('03 22', 5, 'f')
        self.assertEqual(text, '03 22 f')
        self.assertEqual(pos, 7)

    def test_limit_blocks_extra_bytes(self):
        from vsf_tool.gui import ValueDialog
        full = '00 11 22 33 44 55 66 77'
        text, pos = ValueDialog._overwrite_at(full, len(full), '9', 16)
        self.assertEqual(text, full)                  # восьмой байт не появился
        text, pos = ValueDialog._overwrite_at('00 11', 5, '9', 16)
        self.assertEqual(text, '00 11 9')             # место ещё есть
        text, _ = ValueDialog._overwrite_at('1FFFFFF', 7, '9', 7)
        self.assertEqual(text, '1FFFFFF')             # ID тоже ограничен

    def test_step_over_bytes(self):
        from vsf_tool.gui import ValueDialog
        text = '03 22 02 03'
        self.assertEqual(ValueDialog._step_byte(text, 0, 1), 3)
        self.assertEqual(ValueDialog._step_byte(text, 3, 1), 6)
        self.assertEqual(ValueDialog._step_byte(text, 6, -1), 3)
        self.assertEqual(ValueDialog._step_byte(text, 0, -1), 0)
        self.assertEqual(ValueDialog._step_byte(text, len(text), 1), 9)
        self.assertEqual(ValueDialog._step_byte(text, 1, 1), 3)

    def test_over_space_keeps_grouping(self):
        from vsf_tool.gui import ValueDialog
        text, pos = ValueDialog._overwrite_at('03 22 02 03', 2, 'f')
        self.assertEqual(text, '03 f2 02 03')
        self.assertEqual(text.count(' '), 3)


class TestCanFrames(unittest.TestCase):
    """Смысл известных CAN-кадров."""

    def test_known_uds(self):
        from vsf_tool.canframes import explain
        lock = bytes.fromhex('03220203aa210000')
        unlock = bytes.fromhex('0322020300000000')
        self.assertIn('Постановка на охрану', explain(0x701, lock))
        self.assertIn('Снятие с охраны', explain(0x701, unlock))

    def test_bcm(self):
        from vsf_tool.canframes import explain
        text = explain(0x011, bytes.fromhex('00000000aa210000'))
        self.assertIn('BCM', text)
        self.assertIn('закрытие центрального замка', text)

    def test_unknown_frame(self):
        from vsf_tool.canframes import explain
        self.assertEqual(explain(0x123, b'\x01\x02'), '')

    def test_summary_priority(self):
        from vsf_tool.canframes import summarize
        rows = [
            {'can_id': 0x011, 'data': bytes.fromhex('0000000000000000')},
            {'can_id': 0x394, 'data': bytes.fromhex('4100000000000000')},
        ]
        self.assertEqual(summarize(rows), 'Включение охлаждения салона')


class TestSensorMeta(unittest.TestCase):
    """Типы и единицы величин из профиля vega-ha (второй слой)."""

    def test_describe(self):
        from vsf_tool.sensormeta import describe
        self.assertEqual(describe(2922), 'дробное 4 байта, В')
        self.assertIn('°C', describe(2816))
        self.assertIn('со знаком', describe(2816))
        self.assertEqual(describe(2905), 'да/нет 1 байт')
        self.assertEqual(describe(4242), '')

    def test_note_in_3004(self):
        from vsf_tool.decode import describe
        fields = describe(Record(3004, 2922, b'\\x00\\xc8\\x00\\x00'))['fields']
        note = next(f['note'] for f in fields if f['name'] == 'датчик')
        self.assertIn('по профилю vega-ha', note)
        self.assertIn('В', note)


class TestNames(unittest.TestCase):
    def test_known_ids(self):
        from vsf_tool import names
        self.assertEqual(names.name(3001), 'Адрес сервера')
        self.assertTrue(names.name(5004))
        self.assertEqual(names.name(9999), '')


if __name__ == '__main__':
    unittest.main(verbosity=2)





