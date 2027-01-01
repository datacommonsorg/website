# Copyright 2023 Google LLC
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

from collections import OrderedDict
from datetime import datetime
from datetime import timedelta
import json
import os
import threading
from typing import Any, Dict

from flask import current_app
import google.auth
from google.cloud import bigtable
from google.cloud.bigtable import row_filters

import server.lib.nl.common.constants as nl_constants
from server.services import datacommons as dc

_PROJECT_ID = 'datcom-store'
_INSTANCE_ID = 'website-data'
_TABLE_ID = 'nl-query'
_COLUMN_FAMILY = 'all'

_COL_PROJECT = 'project'
_COL_SESSION = 'session_info'
_COL_VERSION = 'version'
_COL_DATA = 'data'
_COL_FEEDBACK = 'feedback'

_SPAN_IN_DAYS = 3

# Every write_row() call adds a new cell version to the same session row, and
# the table has no version cap. Bigtable rejects reads of rows over its row
# size limit, which breaks the BigQuery external table (dc_dashboard.nl_query_log)
# for every query that touches the row. Bound both the per-cell size and the
# number of versions a single session can add.
_MAX_CELL_BYTES = 1024 * 1024
# Real users don't issue hundreds of Explore queries in one session. This is a
# per-process count, so the effective cap is roughly this times the number of
# serving replicas; keep it well under (256 MB / typical write size).
_MAX_WRITES_PER_SESSION = 200
_MAX_TRACKED_SESSIONS = 50000
_session_writes = OrderedDict()
_session_writes_lock = threading.Lock()

# Fields of the `data` cell read by the dc_dashboard scheduled queries. Kept
# when the full payload is too large. (config/relatedThings, used by the UN
# exports, are dropped for oversized payloads only.)
_SLIM_DATA_KEYS = ('debug', 'client', 'test', 'failure', 'blocked',
                   'userMessage', 'userMessages', 'svSource', 'placeSource',
                   'place', 'places')
_SLIM_DEBUG_KEYS = ('original_query', 'detection_type')


def _over_session_cap(row_key: bytes) -> bool:
  with _session_writes_lock:
    n = _session_writes.pop(row_key, 0) + 1
    _session_writes[row_key] = n
    if len(_session_writes) > _MAX_TRACKED_SESSIONS:
      _session_writes.popitem(last=False)
    return n > _MAX_WRITES_PER_SESSION


def _truncate_values(obj: Any, max_str_len: int, max_list_len: int) -> Any:
  if isinstance(obj, str):
    if len(obj) <= max_str_len:
      return obj
    return obj[:max_str_len]
  if isinstance(obj, list):
    return [
        _truncate_values(item, max_str_len, max_list_len)
        for item in obj[:max_list_len]
    ]
  if isinstance(obj, dict):
    return {
        k: _truncate_values(v, max_str_len, max_list_len)
        for k, v in obj.items()
    }
  return obj


def _bounded_json(value: Dict, slim_fn=None) -> str:
  s = json.dumps(value)
  orig_bytes = len(s.encode('utf-8'))
  if orig_bytes <= _MAX_CELL_BYTES:
    return s

  slim = slim_fn(value) if slim_fn else {}
  slim['truncated'] = True
  slim['TRUNCATED'] = {'original_bytes': orig_bytes}
  slim_s = json.dumps(slim)
  if len(slim_s.encode('utf-8')) <= _MAX_CELL_BYTES:
    return slim_s

  for max_str_len, max_list_len in ((4096, 50), (256, 10), (64, 3)):
    shrunk = _truncate_values(slim, max_str_len, max_list_len)
    shrunk['truncated'] = True
    shrunk['TRUNCATED'] = {'original_bytes': orig_bytes}
    shrunk_s = json.dumps(shrunk)
    if len(shrunk_s.encode('utf-8')) <= _MAX_CELL_BYTES:
      return shrunk_s

  minimal = {
      'truncated': True,
      'TRUNCATED': {
          'original_bytes': orig_bytes
      },
  }
  minimal_s = json.dumps(minimal)
  if len(minimal_s.encode('utf-8')) <= _MAX_CELL_BYTES:
    return minimal_s
  return '{}'


def _slim_data(data: Dict) -> Dict:
  slim = {k: data[k] for k in _SLIM_DATA_KEYS if k in data and k != 'debug'}
  debug = data.get('debug') or {}
  slim['debug'] = {k: debug[k] for k in _SLIM_DEBUG_KEYS if k in debug}
  return slim


def get_row_key(session_id, project_id):
  # The session_id starts with a rand to avoid hotspots.
  return '{}#{}'.format(session_id, project_id).encode()


def get_nl_table():
  client = bigtable.Client(project=_PROJECT_ID)
  instance = client.instance(_INSTANCE_ID)
  return instance.table(_TABLE_ID)


def get_project_id():
  # Explicitly set project to '' for local dev.
  if current_app.config['LOCAL']:
    return ''
  _, project_id = google.auth.default()
  return project_id


async def write_row(session_info: Dict, data: Dict, ctr: Dict):
  if not session_info.get('id', None):
    return
  table = current_app.config['NL_TABLE']
  if not table:
    return
  project_id = get_project_id()
  # The session_id starts with a rand to avoid hotspots.
  row_key = get_row_key(session_info['id'], project_id)
  if _over_session_cap(row_key):
    if 'ERROR' not in ctr:
      ctr['ERROR'] = {}
    ctr['ERROR']['SKIPPED_session_write_cap'] = _MAX_WRITES_PER_SESSION
    return
  row = table.direct_row(row_key)
  # Cache Mixer version metadata since write_row runs on every logged Explore
  # query and only logs rarely changing fields (gitHash and tables).
  mixer_version = dc.version(skip_cache=False)
  version = {
      'website_hash': os.environ.get("WEBSITE_HASH"),
      'mixer_hash': mixer_version.get('gitHash', ''),
      'table': mixer_version.get('tables', ''),
      'embeddings': dc.nl_server_config()
  }
  # Rely on timestamp in BT server
  row.set_cell(_COLUMN_FAMILY, _COL_PROJECT.encode(), project_id)
  row.set_cell(_COLUMN_FAMILY, _COL_VERSION.encode(), json.dumps(version))
  row.set_cell(_COLUMN_FAMILY, _COL_SESSION.encode(),
               _bounded_json(session_info))
  try:
    row.set_cell(_COLUMN_FAMILY, _COL_DATA.encode(),
                 _bounded_json(data, _slim_data))
  except TypeError as e:
    if 'ERROR' not in ctr:
      ctr['ERROR'] = {}
    ctr['ERROR']['FAILED_unserializable_data_dict'] = f'{e}'
    row.set_cell(_COLUMN_FAMILY, _COL_DATA.encode(),
                 json.dumps({'FATAL': f'{e}'}))
  table.mutate_rows([row])


def read_success_rows():
  project_id = get_project_id()
  table = current_app.config['NL_TABLE']
  if not table:
    return []
  # Fetch recent queries
  start = datetime.now() - timedelta(days=_SPAN_IN_DAYS)
  rows = table.read_rows(filter_=row_filters.TimestampRangeFilter(
      row_filters.TimestampRange(start=start)))
  result = []
  for row in rows:
    project = ''
    session_info = {}
    timestamp = 0
    for _, cols in row.cells.items():
      for col, cells in cols.items():
        if col.decode('utf-8') == _COL_PROJECT:
          project = cells[0].value.decode('utf-8')
        if col.decode('utf-8') == _COL_SESSION:
          session_info = json.loads(cells[0].value.decode('utf-8'))
          timestamp = cells[0].timestamp.timestamp()
    if project != project_id:
      continue
    if not session_info or not session_info.get('items', []):
      continue
    if session_info['items'][0]['status'] == nl_constants.QUERY_FAILED:
      continue
    query_list = [it['query'] for it in session_info['items'] if 'query' in it]
    result.append({
        'project': project,
        'query_list': query_list,
        'timestamp': timestamp,
    })
  result.sort(key=lambda x: x['timestamp'], reverse=True)
  return result
