#!/usr/bin/env python3
"""Offline test of scripts/validate_dashboards.py.

The dashboards have to pass their own validator, and the validator has to
catch the breakage that matters. Each check below copies the repo's saved
objects into a temp directory, breaks one thing, and asserts the validator
names it. Run from the repo root:

    python3 tests/test_validate_dashboards.py
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "validate_dashboards.py")
DASHBOARDS = os.path.join(ROOT, "opensearch", "dashboards", "lab-dashboards.ndjson")
TEMPLATE = os.path.join(ROOT, "opensearch", "index-template.json")
FLUENT_CONF = os.path.join(ROOT, "fluentd", "fluent.conf")

failures = []


def check(description, ok):
    print("[{}] {}".format("ok  " if ok else "FAIL", description))
    if not ok:
        failures.append(description)


def run(dashboards, template, conf):
    return subprocess.run(
        [sys.executable, SCRIPT, "--dashboards", dashboards, "--template", template,
         "--fluent-conf", conf],
        capture_output=True, text=True, cwd=ROOT)


def load(path):
    with open(path) as handle:
        return [json.loads(line) for line in handle if line.strip()]


def save(path, objects):
    with open(path, "w") as handle:
        for item in objects:
            handle.write(json.dumps(item, sort_keys=True) + "\n")


def find(objects, obj_id):
    return next(item for item in objects if item["id"] == obj_id)


def broken_copy(workdir, mutate_objects=None, mutate_template=None, mutate_conf=None):
    """A temp copy of the saved objects, index template and Fluentd config, one thing broken."""
    dashboards = os.path.join(workdir, "lab-dashboards.ndjson")
    template = os.path.join(workdir, "index-template.json")
    conf = os.path.join(workdir, "fluent.conf")
    shutil.copy(DASHBOARDS, dashboards)
    shutil.copy(TEMPLATE, template)
    shutil.copy(FLUENT_CONF, conf)

    if mutate_objects:
        objects = load(dashboards)
        mutate_objects(objects)
        save(dashboards, objects)
    if mutate_template:
        with open(template) as handle:
            document = json.load(handle)
        mutate_template(document)
        with open(template, "w") as handle:
            json.dump(document, handle)
    if mutate_conf:
        with open(conf) as handle:
            text = handle.read()
        with open(conf, "w") as handle:
            handle.write(mutate_conf(text))
    return dashboards, template, conf


def main():
    proc = run(DASHBOARDS, TEMPLATE, FLUENT_CONF)
    check("the dashboards pass their own validator", proc.returncode == 0)
    check("the validator reports a full pass",
          "All " in proc.stdout and "checks passed" in proc.stdout)

    with tempfile.TemporaryDirectory() as workdir:
        dashboards, template, conf = broken_copy(
            workdir,
            mutate_objects=lambda objects: find(objects, "lab-logs-index-pattern")["attributes"]
            .update({"title": "logs-*"}))
        proc = run(dashboards, template, conf)
        check("a wrong index pattern fails", proc.returncode == 1)
        check("a wrong index pattern is named",
              "the index pattern is lab-logs-*" in proc.stdout)

    with tempfile.TemporaryDirectory() as workdir:
        def drop_host_field(objects):
            state = json.loads(find(objects, "lab-top-hosts")["attributes"]["visState"])
            state["aggs"][1]["params"]["field"] = "hostname"
            find(objects, "lab-top-hosts")["attributes"]["visState"] = json.dumps(state)
        dashboards, template, conf = broken_copy(workdir, mutate_objects=drop_host_field)
        proc = run(dashboards, template, conf)
        check("a field the template does not map fails", proc.returncode == 1)
        check("a field the template does not map is named",
              "aggregation uses a mapped field 'hostname'" in proc.stdout)

    with tempfile.TemporaryDirectory() as workdir:
        def overlap(objects):
            panels = json.loads(find(objects, "lab-log-pipeline")["attributes"]["panelsJSON"])
            panels[1]["gridData"]["y"] = 0
            find(objects, "lab-log-pipeline")["attributes"]["panelsJSON"] = json.dumps(panels)
        dashboards, template, conf = broken_copy(workdir, mutate_objects=overlap)
        proc = run(dashboards, template, conf)
        check("overlapping panels fail", proc.returncode == 1)
        check("overlapping panels are named",
              "panels 'panel_0' and 'panel_1' do not overlap" in proc.stdout)

    with tempfile.TemporaryDirectory() as workdir:
        def orphan_panel(objects):
            dashboard = find(objects, "lab-log-pipeline")
            for reference in dashboard["references"]:
                if reference["name"] == "panel_2":
                    reference["id"] = "lab-top-hosts-gone"
        dashboards, template, conf = broken_copy(workdir, mutate_objects=orphan_panel)
        proc = run(dashboards, template, conf)
        check("a panel pointing at a missing object fails", proc.returncode == 1)
        check("a panel pointing at a missing object is named",
              "panel 'panel_2' points at a visualization that exists" in proc.stdout)

    with tempfile.TemporaryDirectory() as workdir:
        def duplicate_id(objects):
            copy = json.loads(json.dumps(find(objects, "lab-top-programs")))
            copy["id"] = "lab-top-hosts"
            objects.append(copy)
        dashboards, template, conf = broken_copy(workdir, mutate_objects=duplicate_id)
        proc = run(dashboards, template, conf)
        check("a duplicate object id fails", proc.returncode == 1)
        check("a duplicate object id is named", "every object id is unique" in proc.stdout)

    with tempfile.TemporaryDirectory() as workdir:
        def wider_template(document):
            document["index_patterns"] = ["logs-*"]
        dashboards, template, conf = broken_copy(workdir, mutate_template=wider_template)
        proc = run(dashboards, template, conf)
        check("a template that misses the index names fails", proc.returncode == 1)
        check("a template that misses the index names is named",
              "the index template covers lab-logs-*" in proc.stdout)

    with tempfile.TemporaryDirectory() as workdir:
        dashboards, template, conf = broken_copy(
            workdir, mutate_conf=lambda text: text.replace("logstash_prefix lab-logs",
                                                           "logstash_prefix pipeline"))
        proc = run(dashboards, template, conf)
        check("a prefix the dashboards do not use fails", proc.returncode == 1)
        check("a prefix the dashboards do not use is named",
              "the index pattern is pipeline-*" in proc.stdout)

    with tempfile.TemporaryDirectory() as workdir:
        def unparsable_vis_state(objects):
            find(objects, "lab-log-volume")["attributes"]["visState"] = "{not json"
        dashboards, template, conf = broken_copy(workdir, mutate_objects=unparsable_vis_state)
        proc = run(dashboards, template, conf)
        check("a visualization whose visState is broken fails", proc.returncode == 1)
        check("a visualization whose visState is broken is named",
              "visState parses" in proc.stdout)

    print()
    if failures:
        print("{} check(s) failed".format(len(failures)))
        sys.exit(1)
    print("All dashboard checks passed")


if __name__ == "__main__":
    main()
