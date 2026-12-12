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
"""Tests for NLWeb /ask, with a stand-in for the Explore endpoints."""

import unittest

from flask import Blueprint
from flask import Flask
from flask import jsonify
from flask import request

from server.routes.nlweb import api

_PAGE = {
    'places': [{
        'dcid': 'geoId/06',
        'name': 'California'
    }],
    'context': ['ctx'],
    'userMessages': [],
    'config': {
        'categories': [{
            'statVarSpec': {
                'UR': {
                    'statVar': 'UnemploymentRate_Person',
                    'name': 'Unemployment Rate'
                }
            },
            'blocks': [{
                'title':
                    'Unemployment in ${placeName}',
                'description':
                    'Share of the labor force without work.',
                'columns': [{
                    'tiles': [{
                        'type': 'LINE',
                        'statVarKey': ['UR']
                    }]
                }],
            }],
        }]
    },
}


def _app(flag=True):
  app = Flask(__name__)
  app.config['FEATURE_FLAGS'] = {'enable_nlweb_ask': {'enabled': flag}}
  explore = Blueprint('explore_api', __name__, url_prefix='/api/explore')
  app.calls = []

  @explore.route('/<path>', methods=['POST'])
  def _explore(path):
    app.calls.append((path, request.args.get('q'), request.get_json()))
    if request.args.get('q') == 'fail':
      return jsonify({'error': 'boom'}), 500
    return jsonify(_PAGE)

  app.register_blueprint(explore)
  app.register_blueprint(api.bp)
  return app


class AskTest(unittest.TestCase):

  def test_off_without_flag(self):
    self.assertEqual(
        _app(flag=False).test_client().get('/ask?query=x').status_code, 404)

  def test_query_required(self):
    self.assertEqual(_app().test_client().get('/ask').status_code, 400)

  def test_block_becomes_result(self):
    app = _app()
    body = app.test_client().get('/ask?query=unemployment+in+ca&query_id=7')
    self.assertEqual(body.status_code, 200)
    out = body.get_json()
    self.assertEqual(out['query_id'], '7')
    [r] = out['results']
    self.assertEqual(r['name'], 'Unemployment in California')
    self.assertEqual(r['url'],
                     'http://localhost/explore#q=unemployment%20in%20ca')
    s = r['schema_object']
    self.assertEqual(s['variableMeasured'][0]['@id'],
                     'dcid:UnemploymentRate_Person')
    self.assertEqual(s['spatialCoverage'][0]['name'], 'California')
    self.assertEqual(s['dc_chart_block']['columns'][0]['tiles'][0]['type'],
                     'LINE')

  def test_prev_replayed_as_context(self):
    app = _app()
    app.test_client().post('/ask',
                           json={
                               'query': 'and texas',
                               'prev': ['unemployment in ca']
                           })
    self.assertEqual(app.calls, [
        ('detect', 'unemployment in ca', {
            'contextHistory': []
        }),
        ('detect-and-fulfill', 'and texas', {
            'contextHistory': ['ctx']
        }),
    ])

  def test_decontextualized_query_skips_prev(self):
    app = _app()
    app.test_client().post('/ask',
                           json={
                               'query': 'and texas',
                               'prev': ['x'],
                               'decontextualized_query': 'ur tx'
                           })
    self.assertEqual(app.calls, [('detect-and-fulfill', 'ur tx', {
        'contextHistory': []
    })])

  def test_explore_error_passed_on(self):
    r = _app().test_client().get('/ask?query=fail')
    self.assertEqual((r.status_code, r.get_json()), (500, {'error': 'boom'}))
