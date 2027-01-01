# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import asyncio
import json
import unittest
from unittest import mock

from flask import Flask

from server.services import bigtable as bt


class _FakeRow:

  def __init__(self, row_key):
    self.row_key = row_key
    self.cells = {}

  def set_cell(self, column_family, column, value):
    self.cells[(column_family, column)] = value


class _FakeTable:

  def __init__(self):
    self.mutated_rows = []

  def direct_row(self, row_key):
    return _FakeRow(row_key)

  def mutate_rows(self, rows):
    self.mutated_rows.extend(rows)


class TestBigtableWriterCap(unittest.TestCase):

  def setUp(self):
    super().setUp()
    with bt._session_writes_lock:
      bt._session_writes.clear()
    self.app = Flask(__name__)
    self.table = _FakeTable()
    self.app.config['LOCAL'] = True
    self.app.config['NL_TABLE'] = self.table

  def tearDown(self):
    with bt._session_writes_lock:
      bt._session_writes.clear()
    super().tearDown()

  @mock.patch('server.services.bigtable.dc.nl_server_config', return_value={})
  @mock.patch('server.services.bigtable.dc.version',
              return_value={
                  'gitHash': 'abc',
                  'tables': 't1'
              })
  def test_normal_write(self, _mock_ver, _mock_cfg):
    session_info = {'id': 'sess-normal', 'items': [{'query': 'pop'}]}
    data = {
        'debug': {
            'original_query': 'population of california',
            'detection_type': 'hybrid',
        },
        'client': 'web',
        'config': {
            'categories': [{
                'title': 'Demographics'
            }]
        },
    }
    ctr = {}
    with self.app.app_context():
      asyncio.run(bt.write_row(session_info, data, ctr))

    self.assertEqual(len(self.table.mutated_rows), 1)
    self.assertNotIn('ERROR', ctr)
    written_row = self.table.mutated_rows[0]
    written_data = json.loads(written_row.cells[('all', b'data')])
    self.assertEqual(written_data, data)
    written_session = json.loads(written_row.cells[('all', b'session_info')])
    self.assertEqual(written_session, session_info)

  def test_oversized_payload_falls_back_to_valid_slim_json(self):
    data = {
        'debug': {
            'original_query': 'gdp of france',
            'detection_type': 'heuristic',
            'huge_debug_blob': 'x' * (bt._MAX_CELL_BYTES + 50000),
        },
        'client': 'web',
        'config': {
            'blob': 'y' * (bt._MAX_CELL_BYTES + 50000)
        },
    }
    result = bt._bounded_json(data, bt._slim_data)
    self.assertLessEqual(len(result.encode('utf-8')), bt._MAX_CELL_BYTES)
    parsed = json.loads(result)
    self.assertTrue(parsed['truncated'])
    self.assertGreater(parsed['TRUNCATED']['original_bytes'],
                       bt._MAX_CELL_BYTES)
    self.assertEqual(parsed['debug']['original_query'], 'gdp of france')
    self.assertEqual(parsed['debug']['detection_type'], 'heuristic')
    self.assertEqual(parsed['client'], 'web')
    self.assertNotIn('config', parsed)
    self.assertNotIn('huge_debug_blob', parsed['debug'])

  def test_extreme_string_in_slim_fields_still_valid_json_under_cap(self):
    huge_query = 'a' * (bt._MAX_CELL_BYTES * 2)
    huge_unicode = '\u4e2d' * (bt._MAX_CELL_BYTES // 2)
    data = {
        'debug': {
            'original_query': huge_query,
            'detection_type': 'llm',
        },
        'userMessage': huge_unicode,
        'userMessages': [huge_query] * 5,
        'places': [{
            'name': huge_query
        }] * 100,
    }
    result = bt._bounded_json(data, bt._slim_data)
    self.assertLessEqual(len(result.encode('utf-8')), bt._MAX_CELL_BYTES)
    parsed = json.loads(result)
    self.assertTrue(parsed['truncated'])
    self.assertGreater(parsed['TRUNCATED']['original_bytes'],
                       bt._MAX_CELL_BYTES)
    self.assertEqual(parsed['debug']['detection_type'], 'llm')
    self.assertTrue(parsed['debug']['original_query'].startswith('aaa'))
    self.assertLessEqual(len(parsed['debug']['original_query']), 4096)

  def test_oversized_session_info_without_slim_fn_still_valid_json(self):
    session_info = {
        'id': 'sess-big',
        'items': [{
            'query': 'q' * (bt._MAX_CELL_BYTES + 1000)
        }],
    }
    result = bt._bounded_json(session_info)
    self.assertLessEqual(len(result.encode('utf-8')), bt._MAX_CELL_BYTES)
    parsed = json.loads(result)
    self.assertTrue(parsed['truncated'])
    self.assertGreater(parsed['TRUNCATED']['original_bytes'],
                       bt._MAX_CELL_BYTES)

  def test_pathological_dict_falls_back_to_minimal_valid_json(self):
    # Many keys so even 64-char string truncation cannot shrink below a small cap.
    with mock.patch.object(bt, '_MAX_CELL_BYTES', 256):
      data = {
          'debug': {
              'original_query': 'q' * 500,
              'detection_type': 'llm',
          },
          'places': [{
              f'k{i}': 'v' * 20
              for i in range(50)
          }],
      }
      result = bt._bounded_json(data, bt._slim_data)
      self.assertLessEqual(len(result.encode('utf-8')), 256)
      parsed = json.loads(result)
      self.assertTrue(parsed['truncated'])
      self.assertIn('original_bytes', parsed['TRUNCATED'])

  @mock.patch('server.services.bigtable.dc.nl_server_config', return_value={})
  @mock.patch('server.services.bigtable.dc.version',
              return_value={
                  'gitHash': 'abc',
                  'tables': 't1'
              })
  def test_per_session_write_cap_enforced_at_200(self, _mock_ver, _mock_cfg):
    session_info = {'id': 'sess-flood'}
    data = {'debug': {'original_query': 'test'}}
    with self.app.app_context():
      for i in range(bt._MAX_WRITES_PER_SESSION):
        ctr = {}
        asyncio.run(bt.write_row(session_info, data, ctr))
        self.assertNotIn('ERROR', ctr, f'unexpected skip on write {i + 1}')

      self.assertEqual(len(self.table.mutated_rows), bt._MAX_WRITES_PER_SESSION)

      # 201st write for the same session is skipped.
      ctr_over = {}
      asyncio.run(bt.write_row(session_info, data, ctr_over))
      self.assertEqual(len(self.table.mutated_rows), bt._MAX_WRITES_PER_SESSION)
      self.assertEqual(ctr_over['ERROR']['SKIPPED_session_write_cap'],
                       bt._MAX_WRITES_PER_SESSION)

      # A different session still writes normally.
      other_ctr = {}
      asyncio.run(bt.write_row({'id': 'sess-other'}, data, other_ctr))
      self.assertEqual(len(self.table.mutated_rows),
                       bt._MAX_WRITES_PER_SESSION + 1)
      self.assertNotIn('ERROR', other_ctr)


if __name__ == '__main__':
  unittest.main()
