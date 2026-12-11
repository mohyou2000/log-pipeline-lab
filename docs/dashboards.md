# Dashboards as code

The dashboard for this pipeline lives in the repo, not in a running OpenSearch Dashboards:

- `opensearch/index-template.json`: the index template for `lab-logs-*`, the index names the Fluentd config writes (`logstash_prefix lab-logs` with `logstash_format true` gives one index per day).
- `opensearch/dashboards/lab-dashboards.ndjson`: the saved objects, one JSON object per line, in the format Dashboards imports and exports.

## What the index template fixes

Without a template OpenSearch maps what it sees. `message` becomes a `text` field with a 256 character keyword subfield, `pid` becomes a number, and the field list of the index pattern fills with whatever a log line happened to contain. The template maps the five fields the pipeline actually writes (`@timestamp`, `message`, `host`, `ident`, `pid`), turns dynamic mapping off so a stray field cannot change the shape of the index, and keeps one shard with no replica, which is right for a single node lab.

## The panels

| Panel | Question it answers |
| --- | --- |
| Lab log volume | Is the pipeline still receiving lines, and did the rate change? |
| Lab error-pattern lines | How many lines per interval match an error pattern (`message:(error OR failed OR refused OR panic OR crit)`)? |
| Lab top hosts | Which host is filling the index? |
| Lab top programs | Which program, from the syslog `ident` field, is noisiest? |
| Lab recent lines | What do the newest lines say, with host, program and message side by side? |

The error panel matches the message text. Fluentd's syslog input does not label severity here, so this is a text search and not a severity level; a line that says "no errors" matches it too. Labelling severity properly means a filter in `fluentd/fluent.conf` that maps the syslog PRI to a `severity` field, which the panels would then group on.

## Import

```bash
# 1. index template
curl -sS -X PUT "http://localhost:9200/_index_template/lab-logs" \
  -H 'Content-Type: application/json' \
  --data-binary @opensearch/index-template.json

# 2. saved objects
#    Dashboards -> Stack Management -> Saved Objects -> Import
#    choose opensearch/dashboards/lab-dashboards.ndjson
```

Send a few lines through the pipeline first (`scripts/generate_logs.py`), otherwise the index does not exist yet and the panels have nothing to read. Importing the objects into a running Dashboards is what confirms the panels render; the saved-object format is written by hand against the 2.x export format, so a field the importer rejects shows up there.

## The validator

```bash
python3 scripts/validate_dashboards.py
```

Checks, none of which need OpenSearch running:

- the index pattern matches the `logstash_prefix` read from `fluentd/fluent.conf`
- the index template covers the same index names and maps every field the panels use
- every object has an id, a known type and a unique id
- every reference resolves, and in the right direction (a panel points at a visualization or a search, a visualization points at an index pattern)
- `visState`, `uiStateJSON`, `panelsJSON` and `searchSourceJSON` parse, and the aggregations, columns, sort fields and leading query field are all mapped fields
- the dashboard panels sit on the grid without overlapping

`tests/test_validate_dashboards.py` runs the validator against the repo's objects and then against eight broken copies (wrong index pattern, unmapped field, overlapping panels, a panel pointing at a missing object, a duplicate id, a template that misses the index names, a prefix the dashboards do not use, a broken visState), asserting each one is caught and named.

What the validator cannot see: whether the panels render, whether the visualizations are the right chart type for the question, and whether the index is actually receiving data. Those need a running stack.

Lab / learning project.
