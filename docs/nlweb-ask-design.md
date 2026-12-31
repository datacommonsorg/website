# NLWeb `/ask` for Data Commons

Status: prototyped. Code: `server/routes/nlweb/api.py`. Tests:
`server/tests/routes/nlweb/api_test.py`.

## Principle

`/ask` is a thin wrapper around Data Commons' own NL interface. It does no
NL processing and fetches no data. It returns what Data Commons already
answers a question with: a description of the chart page Explore would draw.

## What it calls

Both calls go to this site's own endpoints, in process:

- `POST /api/explore/detect-and-fulfill?q=<query>` with
  `{contextHistory}` returns the chart page: places, categories of blocks
  (each block a group of charts), the variables they show, and a `context`
  for follow-ups.
- `POST /api/explore/detect?q=<earlier query>` is used only to rebuild that
  context from the earlier questions an NLWeb client sends in `prev`.

## Request

`GET` or `POST /ask`. Parameters may be in the query string or a JSON body;
the body wins.

| Parameter | Use |
|---|---|
| `query` | The question. Required. |
| `prev` | Earlier questions, oldest first. Replayed through `/detect` to build the context. |
| `decontextualized_query` | If given, used instead of `query`, and `prev` is ignored. |
| `query_id` | Echoed back. |

No streaming: the response is one JSON object.

## Response

```json
{"query_id": "...", "messages": [...], "results": [Item, ...]}
```

One `Item` per block of the page, in page order:

- `name`: the block title, with `${placeName}` filled in.
- `description`: the block description.
- `url`: the Explore page for the question.
- `schema_object`: a schema.org `Dataset` with `variableMeasured`
  (`StatisticalVariable`s), `spatialCoverage` (`Place`s) and
  `dc_chart_block`, the block exactly as Explore returns it (its chart
  types, titles and variable keys).

`messages` are Explore's `userMessages`. An Explore error is returned with
Explore's status and `{"error": ...}`.

## Gating

Off unless the `enable_nlweb_ask` feature flag is on (on in local and
autopush, off elsewhere; `?enable_feature=enable_nlweb_ask` overrides).

## Checked

- Unit tests with a stand-in Explore: result shape, `prev` replay,
  `decontextualized_query`, error pass-through, flag gating.
- Live, with Explore calls forwarded to datacommons.org: "unemployment rate
  in california" gives 22 results; the follow-up "what about texas" with
  that `prev` gives the same 22 blocks for Texas.
- In the full local site (`FLASK_ENV=custom ENV_PREFIX=Local
  ENABLE_MODEL=true`, with a Data Commons API key): off without the flag
  (404); with it, the same two queries give 22 results each in 4–6 s, and
  "population of counties in texas" gives 37.

## Open questions

- A follow-up's `url` links to the follow-up text alone ("what about
  texas"), which Explore can't answer without the context. It could link to
  the decontextualized question, or to the places and variables.
- No values are returned. A client wanting numbers follows `url` or calls the
  observation API with the variables and places in `schema_object`.
