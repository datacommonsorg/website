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

import json
import unittest
from unittest import mock

import server.lib.cache as lib_cache
from shared.lib.constants import LOG_CACHED_MIXER_RESPONSE_USAGE
from shared.lib.constants import MIXER_RESPONSE_ID_FIELD


class _ExplodingResult:
  """A result whose get_json() raises, to exercise the error path."""

  SECRET_BODY = "very-large-or-sensitive-response-body"

  def get_json(self):
    """Simulates a response whose JSON cannot be read."""
    raise ValueError("boom")

  def __repr__(self):
    return _ExplodingResult.SECRET_BODY


class TestLogMixerResponseId(unittest.TestCase):
  """Tests for server.lib.cache.log_mixer_response_id."""

  def setUp(self):
    patcher = mock.patch.object(
        lib_cache,
        'cfg',
        mock.Mock(**{LOG_CACHED_MIXER_RESPONSE_USAGE: True}),
        create=True)
    patcher.start()
    self.addCleanup(patcher.stop)

  def test_logs_response_ids(self):
    """Response IDs are logged as JSON so the log sink filter still matches."""
    with self.assertLogs(lib_cache.logger, level='INFO') as logs:
      lib_cache.log_mixer_response_id(
          {MIXER_RESPONSE_ID_FIELD: ['id-1', 'id-2']})
    payload = json.loads(logs.records[0].getMessage())
    self.assertEqual(payload[MIXER_RESPONSE_ID_FIELD], ['id-1', 'id-2'])

  def test_error_path_does_not_log_result_body(self):
    """On failure, only the result type and error are logged, not the body."""
    with self.assertLogs(lib_cache.logger, level='INFO') as logs:
      lib_cache.log_mixer_response_id(_ExplodingResult())
    message = logs.records[0].getMessage()
    self.assertIn('_ExplodingResult', message)
    self.assertIn('boom', message)
    self.assertNotIn(_ExplodingResult.SECRET_BODY, message)


if __name__ == '__main__':
  unittest.main()
