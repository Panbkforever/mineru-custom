"""TI 共享前缀缩写的修复、按位对应和厂家隔离回归。"""

import unittest
from unittest.mock import patch

import extract.pin_package_extractor as ex
from extract.vendors.registry import get_vendor_profile
from extract.vendors.ti.name_handlers import expand_ti_shared_prefix_name
from extract.vendors.ti.table_handlers import repair_ti_rows


def pins(result):
    return [pin for pkg in result for group in pkg['group_list'] for pin in group['pin_list']]


class TISharedPrefixNamesTest(unittest.TestCase):
    def extract(self, headers, rows, vendor='TI'):
        table = ex.TableCandidate(title='Table 5-1. Pin Functions (continued)', page_idx=0,
            html='<table>' + ''.join('<tr>' + ''.join('<td>' + cell + '</td>' for cell in row)
                                    + '</tr>' for row in [headers, *rows]) + '</table>')
        with patch.dict('os.environ', {'EXTRACT_VENDOR': vendor}), \
             patch('extract.semantic_classifier.classify_table_schema_batch', side_effect=AssertionError('禁止调用模型')), \
             patch('extract.semantic_classifier.classify_package_catalog_tables', side_effect=AssertionError('禁止调用模型')):
            return ex.extract_pin_package_info_from_table_candidates([table])

    def test_shared_prefix_variants_preserve_source_order(self):
        for value, expected in [
            ('HPDA/B/C', ['HPDA', 'HPDB', 'HPDC']),
            ('HPDA / B / C', ['HPDA', 'HPDB', 'HPDC']),
            ('HPDA／B／C', ['HPDA', 'HPDB', 'HPDC']),
            ('PORT_C/B/A', ['PORT_C', 'PORT_B', 'PORT_A']),
            ('LANE2A/B', ['LANE2A', 'LANE2B']),
        ]:
            with self.subTest(value=value):
                self.assertEqual(expand_ti_shared_prefix_name(value), expected)

    def test_unrelated_names_and_explicit_lines_are_unchanged(self):
        for value in ['I/O', 'A/B/C', 'SCL/SDA', 'HPDA/HPDB/HPDC', 'AUXC(p)/AUXC(n)',
                      'Power Supply', 'HPDA/B/', 'HPDA/BC', 'HPDA\n/B/C']:
            with self.subTest(value=value):
                self.assertEqual(expand_ti_shared_prefix_name(value), [])

    def test_repair_preserves_all_rows_and_other_cells(self):
        headers = ['PIN', 'PIN NAME', 'I/O', 'DESCRIPTION']
        rows = [['J2, H3, J1', 'HPDA/B/C', 'I/O', 'Port A/B/C Hot Plug Detect'],
                ['', 'NC', '', 'Empty'], ['-', 'Reserved', '', 'Unused'],
                ['NA', 'TEST', '', 'Test'], ['N/A', 'OTHER', '', 'Other']]
        fixed = repair_ti_rows('', headers, rows)
        self.assertEqual(fixed[0], ['J2, H3, J1', 'HPDA/HPDB/HPDC', 'I/O', 'Port A/B/C Hot Plug Detect'])
        self.assertEqual(fixed[1:], rows[1:])
        self.assertEqual(rows[0][1], 'HPDA/B/C')
        self.assertEqual(len(fixed), len(rows))
        self.assertIs(repair_ti_rows('', headers, fixed), fixed)

    def test_mismatched_number_count_is_not_guessed(self):
        for value in ['', '-', 'N/A', 'J2,H3', 'J2,H3,J1,A1']:
            rows = [[value, 'HPDA/B/C']]
            self.assertIs(repair_ti_rows('', ['PIN', 'PIN NAME'], rows), rows)

    def test_multi_package_columns_must_all_correspond(self):
        headers = ['PIN NUMBER QFN32', 'BALL NUMBER BGA36', 'PIN NAME']
        rows = [['1,2,3', 'J2,H3,J1', 'HPDA/B/C']]
        self.assertEqual(repair_ti_rows('', headers, rows)[0][-1], 'HPDA/HPDB/HPDC')
        mismatch = [['1,2', 'J2,H3,J1', 'HPDA/B/C']]
        self.assertIs(repair_ti_rows('', headers, mismatch), mismatch)

    def test_existing_glued_ball_repair_precedes_name_expansion(self):
        rows = [['J2H3J1', 'HPDA/B/C']]
        self.assertEqual(repair_ti_rows('', ['BALL NUMBER', 'PIN NAME'], rows),
                         [['J2, H3, J1', 'HPDA/HPDB/HPDC']])

    def test_screenshot_row_through_complete_single_package_path(self):
        # 原表的单独 PIN 表头依赖语义判列；固定已确认映射，不发起模型请求。
        decision = ex.TableDecision(True, columns=[ex.ColumnDecision(i, header, field, 10)
            for i, (header, field) in enumerate([('PIN', 'pin_no'), ('PIN NAME', 'pin_name'),
                                                ('I/O', 'type'), ('DESCRIPTION', 'description')])])
        with patch.object(ex, 'decide_all_tables', return_value={0: decision}):
            result = self.extract(['PIN', 'PIN NAME', 'I/O', 'DESCRIPTION'],
                [['J2, H3, J1', 'HPDA/B/C', 'I/O', 'Port A/B/C Hot Plug Detect'],
                 ['A2, J4', 'VDD', 'Supply', '3.3V positive power supply voltage']])
        records = pins(result)
        self.assertEqual([(p['pin_no'], p['pin_name']) for p in records],
                         [('J2', 'HPDA'), ('H3', 'HPDB'), ('J1', 'HPDC'), ('A2', 'VDD'), ('J4', 'VDD')])
        self.assertEqual([p['type'] for p in records[:3]], ['I/O'] * 3)
        self.assertEqual([p['description'] for p in records[:3]], ['Port A/B/C Hot Plug Detect'] * 3)

    def test_recognized_single_package_header_through_rule_path(self):
        result = self.extract(['PIN NO.', 'PIN NAME', 'I/O'],
                              [['J2,H3,J1', 'HPDA/B/C', 'I/O']])
        self.assertEqual([(p['pin_no'], p['pin_name']) for p in pins(result)],
                         [('J2', 'HPDA'), ('H3', 'HPDB'), ('J1', 'HPDC')])

    def test_full_multi_package_path_preserves_correspondence(self):
        result = self.extract(['PIN NUMBER QFN32', 'PIN NUMBER BGA36', 'PIN NAME', 'I/O'],
                              [['1,2,3', 'J2,H3,J1', 'HPDA/B/C', 'I/O']])
        self.assertEqual(len(result), 2)
        self.assertEqual([(p['pin_no'], p['pin_name']) for p in pins(result)],
                         [('1', 'HPDA'), ('2', 'HPDB'), ('3', 'HPDC'),
                          ('J2', 'HPDA'), ('H3', 'HPDB'), ('J1', 'HPDC')])

    def test_other_vendors_and_shared_splitter_keep_previous_behavior(self):
        headers = ['PIN', 'PIN NAME', 'I/O']
        rows = [['J2,H3,J1', 'HPDA/B/C', 'I/O']]
        for vendor in ['ST', 'ELAN']:
            self.assertIs(get_vendor_profile(vendor).repair_rows('', headers, rows), rows)
        self.assertEqual(ex.split_parallel_pin_names('HPDA/B/C', 3, pin_no_value='J2,H3,J1'),
                         ['HPDA', 'B', 'C'])


if __name__ == '__main__':
    unittest.main()
