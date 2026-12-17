# Copyright 2025 Google LLC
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
import os
import unittest
from unittest import mock

from flask import Flask
from requests import Response

from server.lib.cache import cache
from server.lib.cache import should_skip_cache
from server.services import datacommons as dc
from server.services.datacommons import _get_best_type
from server.services.datacommons import get_basic_request_headers
from server.services.datacommons import nl_search_vars
from server.services.datacommons import nl_search_vars_in_parallel
from server.services.datacommons import v2node_paginated
from server.services.datacommons import version
from shared.lib.constants import MIXER_RESPONSE_ID_FIELD
from shared.lib.constants import MIXER_RESPONSE_ID_HEADER

MODULE_DIR = os.path.dirname(os.path.abspath(__file__))
TEST_DATA_DIR = os.path.join(MODULE_DIR, "..", "test_data", "datacommons")


def get_json(filename):
  if not filename.lower().endswith(".json"):
    filename += ".json"
  filepath = os.path.join(TEST_DATA_DIR, filename)
  with open(filepath, "r") as f:
    return json.load(f)


class TestServiceDataCommonsV2NodePaginated(unittest.TestCase):

  @mock.patch("server.services.datacommons.post")
  def test_termination_condition_max_pages_fetched(self, mock_post):
    response_with_next_token = get_json("v2node_response_with_next_token")

    def side_effect(url, data, api_key=None, log_extreme_calls=False):
      assert url.endswith("/v2/node")
      assert data == {
          "nodes": ["dc/1", "dc/2"],
          "property": "->{property1,property2}",
          "nextToken": "",
      }
      return response_with_next_token

    mock_post.side_effect = side_effect

    self.assertEqual(
        v2node_paginated(["dc/1", "dc/2"],
                         "->{property1,property2}",
                         max_pages=1),
        response_with_next_token,
    )
    assert mock_post.call_count == 1

  @mock.patch("server.services.datacommons.post")
  def test_termination_condition_no_next_token(self, mock_post):
    response_without_next_token = get_json("v2node_response_without_next_token")

    def side_effect(url, data, api_key=None, log_extreme_calls=False):
      assert url.endswith("/v2/node")
      assert data == {
          "nodes": ["dc/1", "dc/2"],
          "property": "->{property1,property2}",
          "nextToken": "",
      }
      return response_without_next_token

    mock_post.side_effect = side_effect

    self.assertEqual(
        v2node_paginated(["dc/1", "dc/2"],
                         "->{property1,property2}",
                         max_pages=3),
        response_without_next_token,
    )
    assert mock_post.call_count == 1

  @mock.patch("server.services.datacommons.post")
  def test_merge_paged_responses_with_no_max_pages(self, mock_post):
    response_with_next_token = get_json("v2node_response_with_next_token")
    response_without_next_token = get_json("v2node_response_without_next_token")

    call_count = 0

    def side_effect(url, data, api_key=None, log_extreme_calls=False):
      nonlocal call_count
      call_count += 1
      assert url.endswith("/v2/node")
      assert data["nodes"] == ["dc/1", "dc/2"]
      assert data["property"] == "->{property1,property2}"

      if call_count == 1:
        assert not data["nextToken"]
        return response_with_next_token

      assert data["nextToken"]
      return response_without_next_token

    mock_post.side_effect = side_effect

    self.assertEqual(
        v2node_paginated(["dc/1", "dc/2"],
                         "->{property1,property2}",
                         max_pages=None),
        get_json("v2node_expected_merged_response"),
    )
    assert mock_post.call_count == 2

  @mock.patch("server.services.datacommons.post")
  def test_merging_property_responses(self, mock_post):
    properties_with_next_token = get_json("v2node_properties_with_next_token")
    properties_without_next_token = get_json(
        "v2node_properties_without_next_token")
    call_count = 0

    def side_effect(url, data, api_key=None, log_extreme_calls=False):
      nonlocal call_count
      call_count += 1
      assert url.endswith("/v2/node")
      assert data["nodes"] == ["dc/1", "dc/2"]
      assert data["property"] == "->"

      if call_count == 1:
        assert not data["nextToken"]
        return properties_with_next_token

      assert data["nextToken"]
      return properties_without_next_token

    mock_post.side_effect = side_effect

    self.assertEqual(
        v2node_paginated(["dc/1", "dc/2"], "->", max_pages=3),
        get_json("v2node_expected_merged_properties"),
    )
    assert mock_post.call_count == 2

  @mock.patch("server.services.datacommons.post")
  def test_empty_response_returns_empty(self, mock_post):

    def side_effect(url, data, api_key=None, log_extreme_calls=False):
      assert url.endswith("/v2/node")
      assert data == {
          "nodes": ["dc/1", "dc/2"],
          "property": "->",
          "nextToken": "",
      }
      return {}

    mock_post.side_effect = side_effect

    self.assertEqual(v2node_paginated(["dc/1", "dc/2"], "->", max_pages=3), {})
    assert mock_post.call_count == 1

  @mock.patch("server.services.datacommons.post")
  def test_no_data_in_response(self, mock_post):
    response_with_no_data_for_dcids = {"data": {"dc/1": {}, "dc/2": {}}}

    def side_effect(url, data, api_key=None, log_extreme_calls=False):
      assert url.endswith("/v2/node")
      assert data == {
          "nodes": ["dc/1", "dc/2"],
          "property": "->",
          "nextToken": "",
      }
      return response_with_no_data_for_dcids

    mock_post.side_effect = side_effect

    self.assertEqual(
        v2node_paginated(["dc/1", "dc/2"], "->", max_pages=3),
        response_with_no_data_for_dcids,
    )
    assert mock_post.call_count == 1


class TestServiceDataCommonsNLSearchVars(unittest.TestCase):

  def setUp(self):
    self.app = Flask(__name__)
    self.app_context = self.app.app_context()
    self.app_context.push()

  def tearDown(self):
    self.app_context.pop()

  def test_nl_search_vars(self):
    result = nl_search_vars(
        queries=["foo", "bar"],
        index_types=["fake_index"],
    )
    self.assertEqual(result, {})


class TestServiceDataCommonsResolveIndicator(unittest.TestCase):

  def setUp(self):
    self.app = Flask(__name__)
    self.app_context = self.app.app_context()
    self.app_context.push()

  def tearDown(self):
    self.app_context.pop()

  @mock.patch("server.services.datacommons.post")
  def test_resolve_indicator(self, mock_post):

    def side_effect(url, data, headers=None):
      assert url.endswith("/v2/resolve")
      self.assertEqual(
          data, {
              "nodes": ["foo", "bar"],
              "property": "<-description->dcid",
              "resolver": "indicator"
          })
      return {}

    mock_post.side_effect = side_effect

    from server.services.datacommons import resolve
    resolve(
        nodes=["foo", "bar"],
        prop="<-description->dcid",
        resolver="indicator",
    )

    assert mock_post.call_count == 1

  @mock.patch("server.services.datacommons.post")
  def test_resolve_indicator_with_target_param(self, mock_post):

    def side_effect(url, data, headers=None):
      assert url.endswith("/v2/resolve")
      self.assertEqual(
          data, {
              "nodes": ["foo", "bar"],
              "property": "<-description->dcid",
              "resolver": "indicator",
              "target": "sdmx"
          })
      return {}

    mock_post.side_effect = side_effect

    from server.services.datacommons import resolve
    resolve(
        nodes=["foo", "bar"],
        prop="<-description->dcid",
        resolver="indicator",
        target="sdmx",
    )

    assert mock_post.call_count == 1

  @mock.patch("server.services.datacommons.post")
  def test_resolve_indicator_with_app_config_target(self, mock_post):
    self.app.config["V2_RESOLVE_INDICATORS_TARGET"] = "sdmx_config"

    def side_effect(url, data, headers=None):
      assert url.endswith("/v2/resolve")
      self.assertEqual(
          data, {
              "nodes": ["foo", "bar"],
              "property": "<-description->dcid",
              "resolver": "indicator",
              "target": "sdmx_config"
          })
      return {}

    mock_post.side_effect = side_effect

    from server.services.datacommons import resolve
    resolve(
        nodes=["foo", "bar"],
        prop="<-description->dcid",
        resolver="indicator",
    )

    assert mock_post.call_count == 1

  @mock.patch("server.services.datacommons.post")
  def test_resolve_non_indicator_ignores_app_config(self, mock_post):
    self.app.config["V2_RESOLVE_INDICATORS_TARGET"] = "sdmx_config"

    def side_effect(url, data, headers=None):
      assert url.endswith("/v2/resolve")
      self.assertEqual(
          data, {
              "nodes": ["foo", "bar"],
              "property": "<-description->dcid",
              "resolver": "place"
          })
      return {}

    mock_post.side_effect = side_effect

    from server.services.datacommons import resolve
    resolve(
        nodes=["foo", "bar"],
        prop="<-description->dcid",
        resolver="place",
    )

    assert mock_post.call_count == 1

  @mock.patch("server.services.datacommons.post")
  def test_resolve_indicator_explicit_empty_target_bypasses_config(
      self, mock_post):
    self.app.config["V2_RESOLVE_INDICATORS_TARGET"] = "sdmx_config"

    def side_effect(url, data, headers=None):
      assert url.endswith("/v2/resolve")
      self.assertEqual(
          data, {
              "nodes": ["foo", "bar"],
              "property": "<-description->dcid",
              "resolver": "indicator"
          })
      return {}

    mock_post.side_effect = side_effect

    from server.services.datacommons import resolve
    resolve(
        nodes=["foo", "bar"],
        prop="<-description->dcid",
        resolver="indicator",
        target="",
    )

    assert mock_post.call_count == 1


class TestServiceDataCommonsCacheSkip(unittest.TestCase):

  def setUp(self):
    # Create Flask app
    self.app = Flask(__name__)

    # Initialize cache with the test app
    cache.init_app(self.app)

    # Push app context
    self.app_context = self.app.app_context()
    self.app_context.push()

  def tearDown(self):
    # Pop context
    self.app_context.pop()

  def test_should_skip_cache_with_true_header(self):
    """Test that should_skip_cache() returns True for 'true' (case-insensitive)"""
    test_cases = ["true", "TRUE", "True", "tRuE"]
    for value in test_cases:
      with self.app.test_request_context(headers={"X-Skip-Cache": value}):
        self.assertTrue(should_skip_cache(), f"Failed for value: {value}")

  def test_should_skip_cache_with_false_values(self):
    """Test that should_skip_cache() returns False for false/invalid values"""
    test_cases = ["false", "", "1", "0", "yes", "no", "invalid", "True "]
    for value in test_cases:
      with self.app.test_request_context(headers={"X-Skip-Cache": value}):
        self.assertFalse(should_skip_cache(), f"Failed for value: '{value}'")

  def test_should_skip_cache_with_no_header(self):
    """Test that should_skip_cache() returns False when no X-Skip-Cache header"""
    with self.app.test_request_context():
      self.assertFalse(should_skip_cache())

  def test_skip_cache_header_forwarded_to_mixer(self):
    true_values = ["true", "TRUE", "True", "tRuE"]
    for value in true_values:
      with self.subTest(value=value):
        with self.app.test_request_context(headers={"X-Skip-Cache": value}):
          self.assertEqual(get_basic_request_headers().get("X-Skip-Cache"),
                           "true")

  def test_invalid_skip_cache_header_not_forwarded(self):
    false_values = ["false", "", "1", "0", "yes", "no", "invalid", "True "]
    for value in false_values:
      with self.subTest(value=value):
        with self.app.test_request_context(headers={"X-Skip-Cache": value}):
          self.assertNotIn("X-Skip-Cache", get_basic_request_headers())


class TestServiceDataCommonsNLSearchVarsInParallel(
    unittest.IsolatedAsyncioTestCase):

  def setUp(self):
    self.app = Flask(__name__)
    self.app.config["DC_API_KEY"] = "fake_key"
    self.app_context = self.app.app_context()
    self.app_context.push()
    # Initialize cache with the test app
    cache.init_app(self.app)

  def tearDown(self):
    self.app_context.pop()

  async def test_basic(self):
    result = await nl_search_vars_in_parallel(queries=["foo"],
                                              index_types=["idx1", "idx2"],
                                              skip_topics=True)
    self.assertEqual(result, {})


class TestGetBestType(unittest.TestCase):

  def test_get_best_type(self):
    # Empty list
    self.assertEqual(_get_best_type([]), '')

    # List with Place and other ranking type -> should exclude Place
    self.assertEqual(_get_best_type(['State', 'Place']), 'State')
    self.assertEqual(_get_best_type(['Place', 'Country']), 'Country')

    # List with Place and custom non-ranking type -> should exclude Place
    self.assertEqual(_get_best_type(['SomeCustomType', 'Place']),
                     'SomeCustomType')

    # List with multiple ranking types and Place -> should exclude Place and return State
    self.assertEqual(_get_best_type(['City', 'State', 'Place']), 'State')

    # List with no Place -> should return highest rank
    self.assertEqual(_get_best_type(['City', 'State']), 'State')

    # List with only Place -> should return Place
    self.assertEqual(_get_best_type(['Place']), 'Place')

    # List with only custom non-ranking type -> should return it
    self.assertEqual(_get_best_type(['SomeCustomType']), 'SomeCustomType')


def _make_response(status_code: int,
                   reason: str,
                   body: str,
                   headers: dict | None = None) -> Response:
  """Constructs a requests.Response with UTF-8 encoded body bytes."""
  response = Response()
  response.status_code = status_code
  response.reason = reason
  response._content = body.encode("utf-8")
  response.encoding = "utf-8"
  if headers:
    response.headers.update(headers)
  return response


class TestServiceDataCommonsHttpResponses(unittest.TestCase):
  """Tests error and success handling in datacommons.get and post_wrapper."""

  def setUp(self):
    self.app = Flask(__name__)
    # init_app binds the shared cache object to the given app. The binding is
    # restored in tearDown, so that later tests do not use this app's cache.
    self._orig_cache_app = cache.app
    cache.init_app(self.app,
                   config={
                       "CACHE_TYPE":
                           "server.lib.cache.cohort_aware_simple_cache_factory"
                   })
    self.app_context = self.app.app_context()
    self.app_context.push()

  def tearDown(self):
    self.app_context.pop()
    cache.app = self._orig_cache_app

  def _http_callers(self):
    return [
        ("get", "server.services.datacommons.requests.get", dc.get),
        ("post_wrapper", "server.services.datacommons.requests.post",
         lambda url: dc.post_wrapper(url, "{}")),
    ]

  def test_error_response_json_with_message(self):
    # Test: JSON error response containing a "message" key.
    # Situation: get and post_wrapper receive HTTP 400 JSON bodies with
    #   non-empty and empty "message" values.
    # Expectation: Both raise DataCommonsApiError (a ValueError) with
    #   status_code 400 and a message that ends with the API message.
    for msg in ("invalid node", ""):
      body = json.dumps({"message": msg})
      expected = f"An HTTP 400 code (Bad Request) was returned by the mixer:\n{msg}"
      for name, target, call in self._http_callers():
        with self.subTest(caller=name, message=msg):
          with mock.patch(target,
                          return_value=_make_response(400, "Bad Request",
                                                      body)):
            with self.assertRaises(dc.DataCommonsApiError) as ctx:
              call(f"https://example.test/{name}/{len(msg)}")
          self.assertIsInstance(ctx.exception, ValueError)
          self.assertEqual(ctx.exception.status_code, 400)
          self.assertEqual(str(ctx.exception), expected)

  def test_error_response_without_api_message(self):
    # Test: Error response whose body does not carry an API error message.
    # Situation: get and post_wrapper receive HTTP 403 with an HTML page, an
    #   empty body, and JSON bodies that are not an object with "message".
    # Expectation: Both raise DataCommonsApiError (a ValueError) with
    #   status_code 403 and a message that names only the status and reason.
    bodies = (
        "<!doctype html><title>403</title>403 Forbidden",
        "",
        '{"error": "missing"}',
        '["unexpected"]',
        "null",
    )
    for idx, body in enumerate(bodies):
      for name, target, call in self._http_callers():
        with self.subTest(caller=name, body=body):
          with mock.patch(target,
                          return_value=_make_response(403, "Forbidden", body)):
            with self.assertRaises(dc.DataCommonsApiError) as ctx:
              call(f"https://example.test/{name}/nomsg/{idx}")
          self.assertIsInstance(ctx.exception, ValueError)
          self.assertEqual(ctx.exception.status_code, 403)
          self.assertEqual(
              str(ctx.exception),
              "An HTTP 403 code (Forbidden) was returned by the mixer")

  def test_error_response_is_not_cached(self):
    # Test: Error responses bypass memoization.
    # Situation: The first call returns HTTP 403 HTML, and the second identical
    #   call returns HTTP 200 JSON with SimpleCache enabled.
    # Expectation: The first call raises DataCommonsApiError, and the second
    #   call invokes the underlying HTTP function again and returns the 200
    #   JSON payload.
    for name, target, call in self._http_callers():
      with self.subTest(caller=name):
        url = f"https://example.test/{name}/retry"
        responses = [
            _make_response(403, "Forbidden", "403 Forbidden"),
            _make_response(200, "OK", '{"ok": true}'),
        ]
        with mock.patch(target, side_effect=responses) as mock_http:
          with self.assertRaises(dc.DataCommonsApiError):
            call(url)
          self.assertEqual(call(url), {"ok": True})
        self.assertEqual(mock_http.call_count, 2)

  def test_success_response_returns_json_with_response_id_and_caches(self):
    # Test: Successful 200 response handling and memoization.
    # Situation: get and post_wrapper receive HTTP 200 JSON with a mixer
    #   response ID header, called twice with the same arguments.
    # Expectation: Both attach MIXER_RESPONSE_ID_FIELD and serve the second
    #   call from cache without repeating the HTTP request.
    for name, target, call in self._http_callers():
      with self.subTest(caller=name):
        url = f"https://example.test/{name}/ok"
        resp = _make_response(200,
                              "OK",
                              '{"data": {}}',
                              headers={MIXER_RESPONSE_ID_HEADER: "resp-123"})
        with mock.patch(target, return_value=resp) as mock_http:
          first = call(url)
          second = call(url)
        expected = {"data": {}, MIXER_RESPONSE_ID_FIELD: ["resp-123"]}
        self.assertEqual(first, expected)
        self.assertEqual(second, expected)
        self.assertEqual(mock_http.call_count, 1)


class TestVersionCaching(unittest.TestCase):

  def setUp(self):
    self.app = Flask(__name__)
    self.app.config["DC_API_KEY"] = "fake_key"
    self.app_context = self.app.app_context()
    self.app_context.push()

  def tearDown(self):
    self.app_context.pop()

  @mock.patch("server.services.datacommons.requests.get")
  @mock.patch("server.services.datacommons.get_health_check_urls")
  def test_version_skip_cache_bypasses_memoization_and_forwards_header(
      self, mock_urls, mock_requests_get):
    # Test: version(skip_cache=True) bypasses cache and forwards X-Skip-Cache.
    # Situation: version(skip_cache=True) is called twice in a request context without X-Skip-Cache header.
    # Expectation: requests.get is invoked on every call with X-Skip-Cache: true.
    mock_urls.return_value = ["http://mixer/version"]
    resp1 = mock.MagicMock(status_code=200, headers={})
    resp1.json.return_value = {"gitHash": "hash-1"}
    resp2 = mock.MagicMock(status_code=200, headers={})
    resp2.json.return_value = {"gitHash": "hash-2"}
    mock_requests_get.side_effect = [resp1, resp2]

    with self.app.test_request_context():
      self.assertEqual(version(skip_cache=True), {"gitHash": "hash-1"})
      self.assertEqual(version(skip_cache=True), {"gitHash": "hash-2"})

    self.assertEqual(mock_requests_get.call_count, 2)
    for call in mock_requests_get.call_args_list:
      self.assertEqual(call.kwargs["headers"].get("X-Skip-Cache"), "true")

  @mock.patch("server.services.datacommons.get")
  @mock.patch("server.services.datacommons.get_health_check_urls")
  def test_version_default_uses_cached_get(self, mock_urls, mock_get):
    # Test: version() defaults to cached get() for callers like bigtable.py.
    # Situation: version() is called with default arguments.
    # Expectation: Delegates to memoized get(url).
    mock_urls.return_value = ["http://mixer/version"]
    mock_get.return_value = {"gitHash": "cached-hash"}

    self.assertEqual(version(), {"gitHash": "cached-hash"})
    mock_get.assert_called_once_with("http://mixer/version")
