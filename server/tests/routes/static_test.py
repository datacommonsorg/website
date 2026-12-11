# Copyright 2020 Google LLC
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

import unittest
from unittest.mock import patch

from web_app import app


class TestStaticPages(unittest.TestCase):

  def test_homepage(self):
    response = app.test_client().get('/')
    assert response.status_code == 200
    assert b'data-label="Data Commons"' in response.data

  def test_homepage_i18n(self):
    response = app.test_client().get('/?hl=es')
    assert response.status_code == 200
    # TODO: add i18n
    assert b'data-label="Data Commons"' in response.data

  def test_about(self):
    response = app.test_client().get('/about')
    assert response.status_code == 200
    assert b"About Data Commons" in response.data

  def test_faq(self):
    response = app.test_client().get('/faq')
    assert response.status_code == 200
    assert b"Frequently Asked Questions" in response.data

  def test_disclaimers(self):
    response = app.test_client().get('/disclaimers')
    assert response.status_code == 200
    assert b"Disclaimers" in response.data

  def test_feedback(self):
    response = app.test_client().get('/feedback')
    assert response.status_code == 200
    assert b"We would love to get your feedback!" in response.data

  @patch('server.routes.static.dc.version')
  def test_version_with_spanner_staleness_timestamp(self, mock_version):
    # Test: /version renders stale Spanner read status without caching.
    # Situation: Mixer returns STALE_TIMESTAMP and a spannerStalenessTimestamp.
    # Expectation: dc.version is called with skip_cache=True, Cache-Control is no-store, and Stale timestamp is shown without cache warning.
    mock_version.return_value = {
        'gitHash': 'mixer-hash',
        'spannerReadMode': 'STALE_TIMESTAMP',
        'spannerStalenessTimestamp': '2026-07-29T10:21:34.123456Z',
    }

    response = app.test_client().get('/version')

    mock_version.assert_called_once_with(skip_cache=True)
    assert response.status_code == 200
    assert response.headers.get('Cache-Control') == 'no-store'
    assert b'mixer-hash' in response.data
    assert b'Spanner Read Status:' in response.data
    assert b'Stale: 2026-07-29T10:21:34.123456Z' in response.data
    assert b'This value may be cached.' not in response.data
    assert b'X-Skip-Cache: true' not in response.data
    assert b'Unavailable (Mixer request failed)' not in response.data

  @patch('server.routes.static.dc.version')
  def test_version_near_live(self, mock_version):
    # Test: /version renders Near Live status when Spanner is idle.
    # Situation: Mixer returns NEAR_LIVE with no spannerStalenessTimestamp.
    # Expectation: Spanner Read Status displays Near Live.
    mock_version.return_value = {
        'gitHash': 'mixer-hash',
        'spannerReadMode': 'NEAR_LIVE',
    }

    response = app.test_client().get('/version')

    mock_version.assert_called_once_with(skip_cache=True)
    assert response.status_code == 200
    assert response.headers.get('Cache-Control') == 'no-store'
    assert b'Spanner Read Status:' in response.data
    assert b'Near Live' in response.data
    assert b'Not available' not in response.data

  @patch('server.routes.static.dc.version')
  def test_version_expired_timestamp_fallback(self, mock_version):
    # Test: /version renders Near Live Fallback with expired timestamp.
    # Situation: Mixer returns EXPIRED_TIMESTAMP_NEAR_LIVE_FALLBACK and the expired timestamp.
    # Expectation: Spanner Read Status displays Near Live Fallback along with the expired timestamp.
    mock_version.return_value = {
        'gitHash': 'mixer-hash',
        'spannerReadMode': 'EXPIRED_TIMESTAMP_NEAR_LIVE_FALLBACK',
        'spannerStalenessTimestamp': '2026-07-29T10:21:34.123456Z',
    }

    response = app.test_client().get('/version')

    mock_version.assert_called_once_with(skip_cache=True)
    assert response.status_code == 200
    assert response.headers.get('Cache-Control') == 'no-store'
    assert b'Spanner Read Status:' in response.data
    assert b'Near Live Fallback (expired timestamp: 2026-07-29T10:21:34.123456Z)' in response.data

  @patch('server.routes.static.dc.version')
  def test_version_older_mixer_timestamp_without_read_mode(self, mock_version):
    # Test: /version renders responses from Mixers that predate spannerReadMode.
    # Situation: Mixer returns spannerStalenessTimestamp without spannerReadMode.
    # Expectation: Spanner Read Status displays the timestamp as Stale.
    mock_version.return_value = {
        'gitHash': 'older-mixer-hash',
        'spannerStalenessTimestamp': '2026-07-29T10:21:34.123456Z',
    }

    response = app.test_client().get('/version')

    assert response.status_code == 200
    assert b'Stale: 2026-07-29T10:21:34.123456Z' in response.data

  @patch('server.routes.static.dc.version')
  def test_version_mixer_unreachable(self, mock_version):
    # Test: /version still renders when the Mixer request fails.
    # Situation: dc.version raises an error.
    # Expectation: The page returns 200, marks the Mixer as unavailable, and shows Not available for Spanner Read Status.
    mock_version.side_effect = ValueError('Mixer unavailable')

    response = app.test_client().get('/version')

    assert response.status_code == 200
    assert response.headers.get('Cache-Control') == 'no-store'
    assert b'Unavailable (Mixer request failed)' in response.data
    assert b'Not available' in response.data

  @patch('server.routes.static.dc.version')
  def test_version_without_spanner_read_status(self, mock_version):
    # Test: /version falls back to Not available for older Mixer or non-Spanner deploys.
    # Situation: Mixer omits both spannerReadMode and spannerStalenessTimestamp.
    # Expectation: Spanner Read Status displays Not available.
    mock_version.return_value = {'gitHash': 'older-mixer-hash'}

    response = app.test_client().get('/version')

    mock_version.assert_called_once_with(skip_cache=True)
    assert response.status_code == 200
    assert response.headers.get('Cache-Control') == 'no-store'
    assert b'older-mixer-hash' in response.data
    assert b'Spanner Read Status:' in response.data
    assert b'Not available' in response.data
