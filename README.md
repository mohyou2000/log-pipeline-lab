# Log Pipeline Lab (Fluentd + OpenSearch)

> Lab / learning project built on a personal test environment. Not production work and contains no employer data.

Small centralized logging lab: Fluentd receives logs over forward/syslog and writes them to OpenSearch, with OpenSearch Dashboards to search them.

## Checks you can run here

```bash
make check
```

122 checks, none of which need OpenSearch: the dashboard saved objects, index template and published ports against the Fluentd config (104) and the validator against eight deliberately broken copies (18). Needs `python3`.

```bash
docker compose up -d
logger -n 127.0.0.1 -P 5140 -d "test message from lab"
```
Dashboards: http://localhost:5601. Every published port is bound to 127.0.0.1, so the stack answers on this machine only, which is what makes the disabled security acceptable here. Do not change that binding or put this stack on a shared network.

`docs/how-it-fits.md` has the one-page map: the two inputs, the index the template shapes, and which file is responsible for each part.

## Dashboards as code
`opensearch/index-template.json` maps the five fields the pipeline writes (`@timestamp`, `message`, `host`, `ident`, `pid`) and turns dynamic mapping off, so a stray field cannot change the shape of the index. `opensearch/dashboards/lab-dashboards.ndjson` holds the saved objects for the dashboard: log volume, error-pattern lines, top hosts, top programs and a table of recent lines. Both are version controlled and imported into a running stack; `docs/dashboards.md` has the commands and explains what each panel answers.

`python3 scripts/validate_dashboards.py` checks the objects without OpenSearch: the index pattern matches the `logstash_prefix` in `fluentd/fluent.conf`, the template covers the same index names and maps every field the panels use, every reference between objects resolves, the visualization and search JSON parses, and the panels do not overlap. `tests/test_validate_dashboards.py` runs it against the repo's objects and against eight broken copies, one per check.

## Generate test logs
`python3 scripts/generate_logs.py --count 500 > sample.log` creates synthetic syslog lines (mixed hosts, apps, severities) to feed the pipeline while you learn OpenSearch queries. Use `--rate` to stream them live, `--seed` for reproducible output.

## Other labs in this series

- [zabbix-monitoring-lab](https://github.com/mohyou2000/zabbix-monitoring-lab) - Compose Zabbix stack, hand-written templates, a Python API toolkit, and NOC checks that run against a saved `/proc` tree.
- [grafana-prometheus-lab](https://github.com/mohyou2000/grafana-prometheus-lab) - Provisioned Grafana with Prometheus and Zabbix datasources, dashboards as JSON, and an alert rule audit that runs on the files.
- [ansible-zabbix-agent](https://github.com/mohyou2000/ansible-zabbix-agent) - Ansible role that rolls out Zabbix Agent 2 on Debian/Ubuntu, with host registration through the JSON-RPC API.
- [windows-server-virtualization-lab](https://github.com/mohyou2000/windows-server-virtualization-lab) - PowerShell for Hyper-V and PowerCLI inventory, with Python reviews that read the saved exports.

Each one stands alone: its own compose file or playbook, its own checks, nothing shared between them.
