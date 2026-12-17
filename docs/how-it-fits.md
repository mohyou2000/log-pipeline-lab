# How the pieces fit together

One line of flow, and the files that make it work:

```
        two ways in, one way out
                                       |
                                       v
        +--------------------------------------------------------------+
        | fluentd   :24224 forward, :5140 udp syslog                   |
        | source blocks in fluentd/fluent.conf                         |
        +--------------------------------------------------------------+
                                       |
                                       v
        +--------------------------------------------------------------+
        | match **  ->  @type opensearch                               |
        | host opensearch:9200, logstash_format true,                  |
        | logstash_prefix lab-logs, flush every 5s                     |
        +--------------------------------------------------------------+
                                       |
                                       v
        +--------------------------------------------------------------+
        | opensearch   :9200   index lab-logs-YYYY.MM.DD               |
        | opensearch/index-template.json fixes the shape:              |
        | @timestamp, message, host, ident, pid mapped,                |
        | dynamic mapping off                                          |
        +--------------------------------------------------------------+
                                       |
                                       v
        +--------------------------------------------------------------+
        | opensearch dashboards   :5601                                |
        | index pattern lab-logs-* plus the saved objects              |
        | from opensearch/dashboards/lab-dashboards.ndjson             |
        +--------------------------------------------------------------+
```

Fluentd is the only thing that writes to OpenSearch. The dashboards never touch
Fluentd: they read the index that the template shapes, which is why the index
pattern, the template and the Fluentd prefix have to agree. That agreement is
what `scripts/validate_dashboards.py` checks, since none of it is visible until
something imports the objects and a panel comes up empty.

## Which file does what

| File | Job |
| --- | --- |
| `docker-compose.yml` | the three services: opensearch, dashboards, fluentd |
| `fluentd/fluent.conf` | the two sources and the one match that ships to OpenSearch |
| `fluentd/Dockerfile` | the Fluentd image with the opensearch output plugin |
| `opensearch/index-template.json` | the field mapping and the index name pattern |
| `opensearch/dashboards/lab-dashboards.ndjson` | the saved objects: index pattern, visualizations, search, dashboard |
| `scripts/validate_dashboards.py` | checks the three above against each other, without OpenSearch |
| `scripts/generate_logs.py` | synthetic syslog lines to feed the pipeline while learning the queries |
| `docs/dashboards.md` | how to import the objects and what each panel answers |
| `tests/test_validate_dashboards.py` | runs the validator against the repo and against broken copies |

## What runs without OpenSearch

`make check` runs the validator and its test suite. The validator reads the
Fluentd config, the index template and the ndjson, and checks the things that
silently break a dashboard: a prefix that does not match the index pattern, a
panel on a field the template does not map, a reference to an object that is
not in the file, panels stacked on the same grid slot. It does not prove the
stack starts or that a query returns rows: for that, `docker compose up -d`,
import the objects, and send a line with `logger -n 127.0.0.1 -P 5140`.
