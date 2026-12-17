#!/usr/bin/env python3
"""Validate the OpenSearch Dashboards saved objects against the pipeline config.

The dashboards are code here: an ndjson file of saved objects plus an index
template. Importing them into a running OpenSearch Dashboards is the only way
to see the panels render, but most of what breaks an import or leaves a panel
empty is checkable from the files:

- the index pattern matches the index names the Fluentd config writes
- the index template covers the same names and maps every field the panels use
- every reference between the objects resolves, and in the right direction
- the visualizations and the saved search parse and name fields the template maps
- the dashboard panels sit on the grid without overlapping each other

    python3 scripts/validate_dashboards.py

Exit codes: 0 every check passed, 1 at least one failed.

Lab / learning project. Standard library only.
"""

import argparse
import json
import os
import re
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FLUENT_CONF = os.path.join(REPO_ROOT, "fluentd", "fluent.conf")
TEMPLATE = os.path.join(REPO_ROOT, "opensearch", "index-template.json")
DASHBOARDS = os.path.join(REPO_ROOT, "opensearch", "dashboards", "lab-dashboards.ndjson")

REQUIRED_OBJECT_KEYS = ("attributes", "id", "type", "references")
OBJECT_TYPES = {"index-pattern", "visualization", "search", "dashboard"}
QUERY_FIELD = re.compile(r"^\s*([A-Za-z_@][A-Za-z0-9_.@]*)\s*:")

failures = []
checks = 0


def check(description, ok):
    global checks
    checks += 1
    print("[{}] {}".format("ok  " if ok else "FAIL", description))
    if not ok:
        failures.append(description)


def read_json(path, label):
    try:
        with open(path) as handle:
            return json.load(handle)
    except OSError as exc:
        check("{} reads ({})".format(label, exc.strerror or exc), False)
    except ValueError as exc:
        check("{} parses as JSON ({})".format(label, exc), False)
    return None


def read_objects(path):
    objects = []
    try:
        with open(path, errors="replace") as handle:
            lines = handle.read().splitlines()
    except OSError as exc:
        check("the dashboards file reads ({})".format(exc.strerror or exc), False)
        return objects
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            objects.append(json.loads(line))
        except ValueError as exc:
            check("line {} parses as JSON ({})".format(number, exc), False)
    return objects


def fluent_prefix():
    """The index prefix the Fluentd output writes, from fluent.conf."""
    try:
        with open(FLUENT_CONF, errors="replace") as handle:
            text = handle.read()
    except OSError as exc:
        check("fluentd/fluent.conf reads ({})".format(exc.strerror or exc), False)
        return None
    match = re.search(r"^\s*logstash_prefix\s+(\S+)", text, re.MULTILINE)
    if not match:
        check("fluent.conf sets logstash_prefix", False)
        return None
    check("fluent.conf sets logstash_prefix", True)
    check("fluent.conf writes with logstash_format",
          re.search(r"^\s*logstash_format\s+true", text, re.MULTILINE) is not None)
    return match.group(1)


def template_fields(template):
    """Field names the index template maps, subfields included."""
    properties = (((template or {}).get("template") or {}).get("mappings") or {}).get("properties") or {}
    names = set()
    for name, definition in properties.items():
        names.add(name)
        for sub in (definition.get("fields") or {}):
            names.add("{}.{}".format(name, sub))
    return names


def search_source(attributes, label):
    raw = (attributes.get("kibanaSavedObjectMeta") or {}).get("searchSourceJSON")
    if not raw:
        check("{} has a searchSourceJSON".format(label), False)
        return None
    try:
        source = json.loads(raw)
    except ValueError as exc:
        check("{} searchSourceJSON parses ({})".format(label, exc), False)
        return None
    check("{} searchSourceJSON parses".format(label), True)
    return source


def index_pattern_target(obj, source):
    """The index pattern a search source points at, resolved through the references."""
    name = (source or {}).get("indexRefName")
    for reference in obj.get("references") or []:
        if reference.get("name") == name:
            return reference.get("type"), reference.get("id")
    return None, None


def check_index_pattern(obj, source, label, ids):
    kind, target = index_pattern_target(obj, source)
    check("{} points at an index pattern that exists".format(label),
          kind == "index-pattern" and target in ids.get("index-pattern", set()))


def check_query_field(source, label, fields):
    query = str(((source or {}).get("query") or {}).get("query") or "")
    match = QUERY_FIELD.match(query)
    if match:
        check("{} query uses a mapped field '{}'".format(label, match.group(1)),
              match.group(1) in fields)


def validate_visualization(obj, fields, ids):
    label = "visualization '{}'".format(obj.get("id"))
    attributes = obj.get("attributes") or {}
    try:
        state = json.loads(attributes.get("visState") or "")
    except ValueError as exc:
        check("{} visState parses ({})".format(label, exc), False)
        return
    check("{} visState parses".format(label), True)
    check("{} has a title and a type".format(label),
          bool(state.get("title")) and bool(state.get("type")))
    aggregations = state.get("aggs") or []
    check("{} has at least one aggregation".format(label), len(aggregations) > 0)
    for agg in aggregations:
        field = (agg.get("params") or {}).get("field")
        if field:
            check("{} aggregation uses a mapped field '{}'".format(label, field), field in fields)
    try:
        json.loads(attributes.get("uiStateJSON") or "{}")
        check("{} uiStateJSON parses".format(label), True)
    except ValueError as exc:
        check("{} uiStateJSON parses ({})".format(label, exc), False)
    source = search_source(attributes, label)
    check_query_field(source, label, fields)
    check_index_pattern(obj, source, label, ids)


def validate_search(obj, fields, ids):
    label = "search '{}'".format(obj.get("id"))
    attributes = obj.get("attributes") or {}
    check("{} has a title".format(label), bool(attributes.get("title")))
    columns = attributes.get("columns") or []
    check("{} shows at least one column".format(label), len(columns) > 0)
    for column in columns:
        check("{} column '{}' is a mapped field".format(label, column), column in fields)
    for sort in attributes.get("sort") or []:
        check("{} sorts on a mapped field '{}'".format(label, sort[0]), sort[0] in fields)
    source = search_source(attributes, label)
    check_query_field(source, label, fields)
    check_index_pattern(obj, source, label, ids)


def overlaps(first, second):
    ax, ay, aw, ah = (first["gridData"][key] for key in ("x", "y", "w", "h"))
    bx, by, bw, bh = (second["gridData"][key] for key in ("x", "y", "w", "h"))
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


def validate_dashboard(obj, ids, references_by_name):
    label = "dashboard '{}'".format(obj.get("id"))
    attributes = obj.get("attributes") or {}
    check("{} has a title".format(label), bool(attributes.get("title")))
    try:
        panels = json.loads(attributes.get("panelsJSON") or "")
    except ValueError as exc:
        check("{} panelsJSON parses ({})".format(label, exc), False)
        return
    check("{} panelsJSON parses".format(label), True)
    check("{} has panels".format(label), len(panels) > 0)

    indexes = [panel.get("panelIndex") for panel in panels]
    check("{} panel indexes are unique".format(label), len(indexes) == len(set(indexes)))
    for panel in panels:
        name = panel.get("panelIndex")
        check("{} panel '{}' has a grid position".format(label, name),
              isinstance(panel.get("gridData"), dict)
              and all(key in panel["gridData"] for key in ("x", "y", "w", "h")))
        target = references_by_name.get(panel.get("panelRefName"))
        check("{} panel '{}' resolves to an object".format(label, name), target is not None)
        if target:
            check("{} panel '{}' points at a {} that exists".format(label, name, target[0]),
                  target[1] in ids.get(target[0], set()))

    for index, first in enumerate(panels):
        for second in panels[index + 1:]:
            if "gridData" not in first or "gridData" not in second:
                continue
            check("{} panels '{}' and '{}' do not overlap".format(
                label, first.get("panelIndex"), second.get("panelIndex")),
                not overlaps(first, second))
    search_source(attributes, label)


def build_parser():
    parser = argparse.ArgumentParser(description="Validate the dashboard saved objects.")
    parser.add_argument("--dashboards", default=DASHBOARDS,
                        help="saved objects ndjson (default: opensearch/dashboards/lab-dashboards.ndjson)")
    parser.add_argument("--template", default=TEMPLATE,
                        help="index template JSON (default: opensearch/index-template.json)")
    parser.add_argument("--fluent-conf", default=FLUENT_CONF,
                        help="Fluentd config to read the index prefix from (default: fluentd/fluent.conf)")
    return parser


def main(argv=None):
    global DASHBOARDS, TEMPLATE, FLUENT_CONF
    args = build_parser().parse_args(argv)
    DASHBOARDS, TEMPLATE, FLUENT_CONF = args.dashboards, args.template, args.fluent_conf

    prefix = fluent_prefix()
    template = read_json(TEMPLATE, "opensearch/index-template.json")
    objects = read_objects(DASHBOARDS)
    if not objects:
        print()
        print("No saved objects read, nothing else to check")
        sys.exit(1)

    fields = template_fields(template)
    check("the index template maps at least one field", len(fields) > 0)

    if prefix:
        expected = "{}-*".format(prefix)
        patterns = (template or {}).get("index_patterns") or []
        check("the index template covers {}".format(expected), expected in patterns)

    ids = {}
    references_by_name = {}
    for obj in objects:
        check("object '{}' has {}".format(obj.get("id", "?"),
              ", ".join(REQUIRED_OBJECT_KEYS)), all(key in obj for key in REQUIRED_OBJECT_KEYS))
        kind = obj.get("type")
        check("object '{}' has a known type".format(obj.get("id")),
              kind in OBJECT_TYPES)
        ids.setdefault(kind, set()).add(obj.get("id"))
        for reference in obj.get("references") or []:
            references_by_name[reference.get("name")] = (reference.get("type"),
                                                         reference.get("id"))

    total_ids = sum(len(values) for values in ids.values())
    check("every object id is unique", total_ids == len(objects))
    check("exactly one index pattern", len(ids.get("index-pattern", set())) == 1)
    check("the dashboards file has a dashboard", len(ids.get("dashboard", set())) >= 1)

    patterns = [obj for obj in objects if obj.get("type") == "index-pattern"]
    for pattern in patterns:
        title = (pattern.get("attributes") or {}).get("title")
        if prefix:
            check("the index pattern is {}".format("{}-*".format(prefix)),
                  title == "{}-*".format(prefix))
        time_field = (pattern.get("attributes") or {}).get("timeFieldName")
        check("the index pattern uses a mapped time field '{}'".format(time_field),
              time_field in fields)

    for obj in objects:
        kind = obj.get("type")
        label = "object '{}'".format(obj.get("id"))
        for reference in obj.get("references") or []:
            check("{} reference '{}' resolves".format(label, reference.get("name")),
                  reference.get("id") in ids.get(reference.get("type"), set()))
        if kind == "visualization":
            validate_visualization(obj, fields, ids)
        elif kind == "search":
            validate_search(obj, fields, ids)
        elif kind == "dashboard":
            validate_dashboard(obj, ids, references_by_name)

    compose_path = os.path.join(REPO_ROOT, "docker-compose.yml")
    check("docker-compose.yml exists", os.path.exists(compose_path))
    published = []
    if os.path.exists(compose_path):
        with open(compose_path) as handle:
            for line in handle:
                if "ports:" not in line:
                    continue
                published.extend(re.findall(r'"([^"]+)"', line))
    check("docker-compose.yml publishes at least one port", bool(published))
    check(
        "every published port is bound to 127.0.0.1",
        all(entry.startswith("127.0.0.1:") for entry in published),
    )

    print()
    if failures:
        print("{} of {} checks failed".format(len(failures), checks))
        sys.exit(1)
    print("All {} checks passed".format(checks))


if __name__ == "__main__":
    main()
