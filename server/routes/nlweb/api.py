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
"""NLWeb /ask: Data Commons' NL answer, a chart page, as NLWeb results.

Each block of the page Explore would draw becomes one result.
"""

import json
from urllib.parse import quote

from flask import Blueprint
from flask import current_app
from flask import request
from flask import Response

from server.lib.feature_flags import ENABLE_NLWEB_ASK
from server.lib.feature_flags import is_feature_enabled

bp = Blueprint('nlweb', __name__)


def _json(body, status=200):
  return Response(json.dumps(body), status, mimetype='application/json')


def _explore(path, body):
  """Calls an Explore endpoint of this app."""
  r = current_app.test_client().post(f'/api/explore/{path}', json=body)
  return r.status_code, r.get_json(silent=True) or {}


def _result(block, cat, places, url):
  svs = [
      k for col in block.get('columns', []) for t in col['tiles']
      for k in t.get('statVarKey', [])
  ]
  specs = [cat['statVarSpec'][k] for k in dict.fromkeys(svs)]
  place = places[0]['name'] if places else ''
  name = block.get('title', '').replace('${placeName}', place)
  return {
      '@type': 'Item',
      'url': url,
      'name': name,
      'site': 'datacommons',
      'description': block.get('description', ''),
      'schema_object': {
          '@type': 'Dataset',
          'name': name,
          'url': url,
          'variableMeasured': [{
              '@type': 'StatisticalVariable',
              '@id': 'dcid:' + s['statVar'],
              'name': s.get('name', '')
          } for s in specs],
          'spatialCoverage': [{
              '@type': 'Place',
              '@id': 'dcid:' + p['dcid'],
              'name': p['name']
          } for p in places],
          'dc_chart_block': block,
      }
  }


@bp.route('/ask', methods=['GET', 'POST'])
def ask():
  if not is_feature_enabled(ENABLE_NLWEB_ASK, request=request):
    return _json({'error': 'Not found'}, 404)
  args = {**request.args.to_dict(), **(request.get_json(silent=True) or {})}
  query = args.get('decontextualized_query') or args.get('query')
  if not query:
    return _json({'error': 'query is required'}, 400)
  prev = [] if args.get('decontextualized_query') else args.get('prev', [])
  context = []
  for q in prev if isinstance(prev, list) else [prev]:
    _, d = _explore(f'detect?q={quote(q)}', {'contextHistory': context})
    context = d.get('context', context)
  status, page = _explore(f'detect-and-fulfill?q={quote(query)}',
                          {'contextHistory': context})
  if status != 200:
    return _json({'error': page.get('error', 'Explore failed')}, status)
  url = f'{request.host_url}explore#q={quote(query)}'
  places = page.get('places') or []
  results = [
      _result(b, c, places, url)
      for c in page.get('config', {}).get('categories', [])
      for b in c.get('blocks', [])
  ]
  return _json({
      'query_id': args.get('query_id', ''),
      'results': results,
      'messages': page.get('userMessages', [])
  })
