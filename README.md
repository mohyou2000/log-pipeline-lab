# Log Pipeline Lab (Fluentd + OpenSearch)

> Lab / learning project built on a personal test environment. Not production work and contains no employer data.

Small centralized logging lab: Fluentd receives logs over forward/syslog and writes them to OpenSearch, with OpenSearch Dashboards to search them.

```bash
docker compose up -d
logger -n 127.0.0.1 -P 5140 -d "test message from lab"
```
Dashboards: http://localhost:5601. Security is disabled for local lab use only. Do not expose these ports.

## Generate test logs
`python3 scripts/generate_logs.py --count 500 > sample.log` creates synthetic syslog lines (mixed hosts, apps, severities) to feed the pipeline while you learn OpenSearch queries. Use `--rate` to stream them live, `--seed` for reproducible output.
