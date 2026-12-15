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

from html.parser import HTMLParser
import unittest
from unittest.mock import patch

from flask import request
from requests import Response

from server.lib.cache import cache
from server.lib.i18n import AVAILABLE_LANGUAGES
from server.lib.i18n_messages import get_place_type_to_locale_message
from server.services import datacommons as dc
from server.tests.utils import mock_feature_flags
from web_app import app


class TestPlaceLandingPage(unittest.TestCase):

  @patch('server.routes.shared_api.place.get_display_name')
  def test_place_landing(self, mock_get_display_name):
    mock_get_display_name.return_value = {
        'geoId/1714000': 'Chicago, IL',
        'geoId/4805000': 'Austin, TX',
        'geoId/0667000': 'San Francisco, CA',
        'geoId/5363000': 'Seattle, WA',
        'geoId/17031': 'Cook County, IL',
        'geoId/06059': 'Orange County, CA',
        'geoId/48201': 'Harris County, TX',
        'geoId/06085': 'Santa Clara County, CA',
        'geoId/06': 'California',
        'geoId/48': 'Texas',
        'geoId/17': 'Illinois',
        'geoId/21': 'Kentucky',
        'geoId/36': 'New York',
        'geoId/26': 'Michigan',
        'country/CAN': 'Canada',
        'country/USA': 'United States of America',
        'country/IND': 'India',
        'country/MYS': 'Malaysia',
        'country/DEU': 'Germany'
    }

    response = app.test_client().get('/place', follow_redirects=True)
    assert response.status_code == 200
    assert b"<title>Place Explorer" in response.data
    assert b"<p>The Place Explorer tool helps you" in response.data
    assert b"Cook County, IL" in response.data

    response = app.test_client().get('/place/', follow_redirects=True)
    assert response.status_code == 200
    assert b"<title>Place Explorer" in response.data
    assert b"<p>The Place Explorer tool helps you" in response.data
    assert b"Canada" in response.data

  @patch('server.routes.shared_api.place.get_display_name')
  def test_place_landing_translated(self, mock_get_display_name):
    mock_get_display_name.return_value = {}

    with app.test_client() as client:
      response = client.get('/place?hl=es')
      assert response.status_code == 200
      # The Spanish translations in server/i18n of a heading in the template
      # and of a message that Python code translates.
      assert b"<h3>Sitios</h3>" in response.data
      assert get_place_type_to_locale_message()['Country'] == 'País'


class TestPlacePage(unittest.TestCase):

  @patch('server.routes.shared_api.place.get_i18n_name')
  @patch('server.routes.shared_api.place.api_place_type')
  @patch('server.routes.shared_api.place.get_place_type_i18n_name')
  @patch('server.routes.shared_api.place.parent_places')
  def test_place(self, mock_parent_places, mock_get_place_type_i18n_name,
                 mock_api_place_type, mock_get_i18n_name):
    mock_parent_places.return_value = {
        'geoId/06': [{
            'dcid': 'country/USA',
            'type': 'Country',
            'name': 'United States'
        }]
    }
    mock_get_place_type_i18n_name.return_value = 'State'
    mock_get_i18n_name.return_value = {'geoId/06': 'California'}
    mock_api_place_type.return_value = 'State'

    response = app.test_client().get('/place?dcid=geoId/06',
                                     follow_redirects=True)
    assert response.status_code == 200
    assert b"<title>California" in response.data

    response = app.test_client().get('/place/?dcid=geoId/06',
                                     follow_redirects=True)
    assert response.status_code == 200
    assert b"<title>California" in response.data

    response = app.test_client().get('/place?dcid=geoId/06&topic=Demographics',
                                     follow_redirects=True)
    assert response.status_code == 200
    assert b"<title>California - Demographics" in response.data

    response = app.test_client().get(
        '/place?dcid=geoId/06&category=Demographics', follow_redirects=True)
    assert response.status_code == 200
    assert b"<title>California - Demographics" in response.data

    response = app.test_client().get('/place/geoId/06', follow_redirects=False)
    assert response.status_code == 200
    assert b"<title>California" in response.data

    response = app.test_client().get('/place/geoId/06/', follow_redirects=False)
    assert response.status_code == 301

    response = app.test_client().get('/place/geoId/06/', follow_redirects=True)
    assert response.status_code == 200
    assert b"<title>California" in response.data

    response = app.test_client().get('/place/geoId/06?topic=Demographics',
                                     follow_redirects=True)
    assert response.status_code == 200
    assert b"<title>California - Demographics" in response.data

    response = app.test_client().get('/place/geoId/06?category=Demographics',
                                     follow_redirects=False)
    assert response.status_code == 200
    assert b"<title>California - Demographics" in response.data

    response = app.test_client().get('/place/geoId/06/?topic=Demographics',
                                     follow_redirects=True)
    assert response.status_code == 200
    assert b"<title>California - Demographics" in response.data

    response = app.test_client().get('/place/geoId/06/?topic=Climate',
                                     follow_redirects=True)
    assert response.status_code == 200
    assert b"<title>California - Environment" in response.data

    response = app.test_client().get('/place/geoId/06/?category=Climate',
                                     follow_redirects=True)
    assert response.status_code == 200
    assert b"<title>California - Environment" in response.data

    response = app.test_client().get(
        '/place/geoId/06/?category=InvalidCategory', follow_redirects=True)
    assert response.status_code == 200
    assert b"<title>California - Data Commons" in response.data

    test_client = app.test_client()
    with test_client:
      response = test_client.get(
          '/place?dcid=geoId/06&utm_medium=explore&mprop=count&popt=Person&hl=fr',
          follow_redirects=True)
      assert '/place/geoId/06?utm_medium=explore&mprop=count&popt=Person&hl=fr' in request.url
      assert response.status_code == 200

  @patch('server.routes.shared_api.place.get_i18n_name')
  @patch('server.routes.shared_api.place.api_place_type')
  @patch('server.routes.shared_api.place.get_place_type_i18n_name')
  @patch('server.routes.shared_api.place.parent_places')
  def test_get_canonical_links(self, mock_parent_places,
                               mock_get_place_type_i18n_name,
                               mock_api_place_type, mock_get_i18n_name):
    from server.routes.place.html import get_canonical_links

    # Test canonical links for overview page
    links = get_canonical_links('geoId/06', None)
    # Ensure the number of canonical links is num available languages + 2 for x-default and canonical
    assert len(links) == len(AVAILABLE_LANGUAGES) + 2
    assert '<link rel="canonical" href="https://datacommons.org/place/geoId/06">' in links
    assert '<link rel="alternate" hreflang="x-default" href="https://datacommons.org/place/geoId/06">' in links
    assert '<link rel="alternate" hreflang="en" href="https://datacommons.org/place/geoId/06">' in links
    assert '<link rel="alternate" hreflang="ru" href="https://datacommons.org/place/geoId/06?hl=ru">' in links

    # Test canonical links for category page
    links = get_canonical_links('geoId/06', 'Health')
    # Ensure the number of canonical links is num available languages + 2 for x-default and canonical
    assert len(links) == len(AVAILABLE_LANGUAGES) + 2
    assert '<link rel="canonical" href="https://datacommons.org/place/geoId/06?category=Health">' in links
    assert '<link rel="alternate" hreflang="x-default" href="https://datacommons.org/place/geoId/06?category=Health">' in links
    assert '<link rel="alternate" hreflang="en" href="https://datacommons.org/place/geoId/06?category=Health">' in links
    assert '<link rel="alternate" hreflang="ru" href="https://datacommons.org/place/geoId/06?category=Health&hl=ru">' in links

    # Test empty list returned for invalid category
    links = get_canonical_links('geoId/06', 'InvalidCategory')
    assert links == []


class TestRedirectToPlacePage(unittest.TestCase):
  """Tests for the redirect_to_place_page function."""

  @patch('flask.url_for')
  @patch('flask.redirect')
  def test_redirect_to_place_page(self, mock_redirect, mock_url_for):
    """Test that redirect_to_place_page properly formats the redirect URL."""
    from werkzeug.datastructures import MultiDict

    from server.routes.place.html import redirect_to_place_page

    # Setup test data
    dcid = 'geoId/06'
    request_args = MultiDict([('dcid', 'geoId/06'), ('category', 'Health'),
                              ('hl', 'en'), ('utm_medium', 'explore')])

    # Mock url_for to return a specific URL
    mock_url_for.return_value = '/place/geoId/06?category=Health&hl=en&utm_medium=explore'

    # Need to run within app context
    with app.app_context():
      # Call the function
      redirect_to_place_page(dcid, request_args)

      # Verify url_for was called with correct arguments
      mock_url_for.assert_called_once_with('place.place',
                                           category='Health',
                                           hl='en',
                                           utm_medium='explore',
                                           place_dcid='geoId/06',
                                           _external=True,
                                           _scheme='http')

      # Verify redirect was called with the URL from url_for
      mock_redirect.assert_called_once_with(
          '/place/geoId/06?category=Health&hl=en&utm_medium=explore')


def _make_api_response(status_code: int, reason: str, body: bytes) -> Response:
  """Builds a requests.Response as the Data Commons API client receives it."""
  response = Response()
  response.status_code = status_code
  response.reason = reason
  response._content = body
  response.encoding = 'utf-8'
  return response


class _PlacePageParser(HTMLParser):
  """Collects the tags, attribute names, and place metadata of a place page."""

  def __init__(self):
    super().__init__()
    self.tags = set()
    self.attrs = set()
    self.metadata_attrs = {}
    self.description_content = None

  def handle_starttag(self, tag, attrs):
    attr_map = dict(attrs)
    self.tags.add(tag)
    self.attrs.update(attr_map)
    if attr_map.get('id') == 'page-metadata':
      self.metadata_attrs = attr_map
    if tag == 'meta' and attr_map.get('name') == 'description':
      self.description_content = attr_map.get('content')


class TestPlacePageApiErrors(unittest.TestCase):
  """Tests how the place page route handles Data Commons API errors."""

  def test_place_renders_without_name_when_api_rejects_place_id(self):
    # Test: The API rejects the place ID during the name lookup.
    # Situation: get_i18n_name raises DataCommonsApiError with 400, 403, and
    #   404.
    # Expectation: GET /place/<dcid> returns 200 with an empty place name, for
    #   which the client shows "Place not found.". The warning contains the
    #   status code and repr(dcid), and does not contain the error message.
    for status_code in (400, 403, 404):
      with self.subTest(status_code=status_code):
        err = dc.DataCommonsApiError(status_code, 'sensitive-error-body-marker')
        with patch('server.routes.shared_api.place.get_i18n_name',
                   side_effect=err):
          with self.assertLogs(level='WARNING') as logs:
            response = app.test_client().get('/place/geoId/06')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'data-place-dcid="geoId/06"', response.data)
        self.assertIn(b'data-place-name=""', response.data)
        log_text = '\n'.join(logs.output)
        self.assertIn(str(status_code), log_text)
        self.assertIn(repr('geoId/06'), log_text)
        self.assertNotIn('sensitive-error-body-marker', log_text)

  def test_place_page_for_rejected_xss_dcid_matches_unknown_place(self):
    # Test: End-to-end rejection of an XSS-shaped place ID with a non-JSON body.
    # Situation: requests.post returns an HTTP 403 HTML page for the overview
    #   page and a category page of /place/"><svg/onload="alert(document.domain)"
    #   with DC_API_KEY configured.
    # Expectation: Both return 200 with the same body as for a place that does
    #   not exist. The DCID appears only HTML-escaped, the place name is empty,
    #   and the warning contains neither the response body nor the API key.
    raw_dcid = '"><svg/onload="alert(document.domain)"'
    path = '/place/%22%3E%3Csvg%2Fonload%3D%22alert(document.domain)%22'
    rejected = _make_api_response(
        403, 'Forbidden',
        b'<!doctype html><title>403</title>403 Forbidden UNIQUE_BODY_MARKER')
    unknown_place = _make_api_response(200, 'OK', b'{}')
    cases = [
        (path, 'Statistics about economics, health, equity, crime, education, '
         'demographics, housing, and environment in .'),
        (path + '?category=Health', 'Statistics about Health in .'),
    ]

    with patch.dict(app.config, {'DC_API_KEY': 'TEST_SECRET_KEY_MARKER'}):
      for url, expected_description in cases:
        with self.subTest(url=url):
          with patch('server.services.datacommons.requests.post',
                     return_value=rejected):
            with self.assertLogs(level='WARNING') as logs:
              response = app.test_client().get(url)
          with patch('server.services.datacommons.requests.post',
                     return_value=unknown_place):
            unknown_place_response = app.test_client().get(url)

          self.assertEqual(response.status_code, 200)
          self.assertEqual(response.data, unknown_place_response.data)
          html_body = response.data.decode('utf-8')
          self.assertNotIn(raw_dcid, html_body)
          self.assertNotIn('<svg', html_body)
          parser = _PlacePageParser()
          parser.feed(html_body)
          self.assertNotIn('svg', parser.tags)
          self.assertNotIn('onload', parser.attrs)
          self.assertEqual(parser.metadata_attrs.get('data-place-dcid'),
                           raw_dcid)
          self.assertEqual(parser.metadata_attrs.get('data-place-name'), '')
          self.assertEqual(parser.description_content, expected_description)

          log_text = '\n'.join(logs.output)
          self.assertIn('403', log_text)
          self.assertIn(repr(raw_dcid), log_text)
          self.assertNotIn('UNIQUE_BODY_MARKER', log_text)
          self.assertNotIn('TEST_SECRET_KEY_MARKER', log_text)

  def test_place_logs_dcid_with_control_characters_escaped(self):
    # Test: The warning logs the DCID in an escaped form.
    # Situation: get_i18n_name raises DataCommonsApiError(403) for a DCID that
    #   contains a carriage return.
    # Expectation: The warning contains repr(dcid) and no raw carriage return.
    err = dc.DataCommonsApiError(403, 'body')
    with patch('server.routes.shared_api.place.get_i18n_name', side_effect=err):
      with self.assertLogs(level='WARNING') as logs:
        response = app.test_client().get('/place/bad%0Dline')

    self.assertEqual(response.status_code, 200)
    log_text = '\n'.join(logs.output)
    self.assertIn(repr('bad\rline'), log_text)
    self.assertNotIn('\r', log_text)

  def test_place_fails_for_errors_that_do_not_reject_the_place_id(self):
    # Test: A lookup that fails with another status fails the request.
    # Situation: get_i18n_name raises DataCommonsApiError with 401, 429, 500,
    #   and 503, and a ValueError that is not a DataCommonsApiError.
    # Expectation: GET /place/<dcid> returns 500, so that the page of a place
    #   that exists is not rendered and cached as "Place not found.".
    errors = [
        dc.DataCommonsApiError(401, 'unauthenticated'),
        dc.DataCommonsApiError(429, 'throttled'),
        dc.DataCommonsApiError(500, 'server error'),
        dc.DataCommonsApiError(503, 'unavailable'),
        ValueError('plain value error'),
    ]
    for err in errors:
      with self.subTest(err=repr(err)):
        with patch('server.routes.shared_api.place.get_i18n_name',
                   side_effect=err):
          response = app.test_client().get('/place/geoId/06')
        self.assertEqual(response.status_code, 500)

  def test_place_error_response_is_not_cached(self):
    # Test: A failed request is not stored by @cache.cached.
    # Situation: With SimpleCache enabled, get_i18n_name raises
    #   DataCommonsApiError(500) for the first request and returns California
    #   for the second.
    # Expectation: The first request returns 500, and the second calls
    #   get_i18n_name again and returns 200 with California in the title.
    # init_app replaces the app's cache backend and binds the shared cache
    # object to the app. Both are restored below.
    orig_cache_app = cache.app
    orig_backends = dict(app.extensions['cache'])
    cache.init_app(app,
                   config={
                       'CACHE_TYPE':
                           'server.lib.cache.cohort_aware_simple_cache_factory'
                   })
    try:
      side_effect = [
          dc.DataCommonsApiError(500, 'server error'),
          {
              'geoId/06': 'California'
          },
      ]
      with patch('server.routes.shared_api.place.get_i18n_name',
                 side_effect=side_effect) as mock_lookup:
        first = app.test_client().get('/place/geoId/06')
        second = app.test_client().get('/place/geoId/06')
      self.assertEqual(first.status_code, 500)
      self.assertEqual(second.status_code, 200)
      self.assertIn(b'<title>California', second.data)
      self.assertEqual(mock_lookup.call_count, 2)
    finally:
      app.extensions['cache'] = orig_backends
      cache.app = orig_cache_app
