#!/usr/bin/env python3
"""Generate synthetic syslog lines to feed the Fluentd lab pipeline.

Produces RFC 3164 style lines on stdout or into a file, mixing hosts,
applications and severities so OpenSearch Dashboards has something
interesting to show. Pipe it to `logger`, netcat, or a file that Fluentd
tails.

    python3 scripts/generate_logs.py --count 500 > sample.log
    python3 scripts/generate_logs.py --count 100 --rate 10 | nc -u 127.0.0.1 5140

Stdlib only. Lab / learning project.
"""

import argparse
import random
import sys
import time
from datetime import datetime, timedelta

HOSTS = ["lab-web-01", "lab-web-02", "lab-db-01", "lab-proxy-01"]
APPS = ["sshd", "nginx", "cron", "systemd", "myapp"]

# (severity keyword, message template, weight)
MESSAGES = [
    ("info", "Accepted password for labuser from 10.0.0.{n} port {port} ssh2", 30),
    ("info", "GET /index.html 200 {bytes}b", 25),
    ("info", "Session opened for user labuser", 10),
    ("notice", "Configuration reloaded", 5),
    ("warning", "Failed password for invalid user admin from 10.0.0.{n} port {port} ssh2", 10),
    ("warning", "Disk usage above 80% on /var", 5),
    ("err", "Connection refused: upstream 10.0.0.{n}:5432", 8),
    ("err", "Out of memory: kill process {pid} (myapp) score {score}", 3),
    ("crit", "Kernel panic simulated entry for alerting tests", 1),
]

SEVERITY_CODE = {
    "info": 6,
    "notice": 5,
    "warning": 4,
    "err": 3,
    "crit": 2,
}

PRI_FACILITY = 1  # user-level messages


def build_line(rng, when):
    keyword, template, _ = random.choices(
        MESSAGES, weights=[m[2] for m in MESSAGES], k=1
    )[0]
    pri = PRI_FACILITY * 8 + SEVERITY_CODE[keyword]
    stamp = when.strftime("%b %d %H:%M:%S")
    host = rng.choice(HOSTS)
    app = rng.choice(APPS)
    message = template.format(
        n=rng.randint(2, 254),
        port=rng.randint(1024, 65000),
        bytes=rng.randint(200, 50000),
        pid=rng.randint(100, 30000),
        score=rng.randint(1, 1000),
    )
    return "<{}>{} {} {}[{}]: {}".format(pri, stamp, host, app, rng.randint(100, 9999), message)


def main():
    parser = argparse.ArgumentParser(description="Synthetic syslog generator for the lab")
    parser.add_argument("--count", type=int, default=100, help="number of lines (default 100)")
    parser.add_argument("--rate", type=float, default=0, help="lines per second; 0 = as fast as possible")
    parser.add_argument("--seed", type=int, default=None, help="random seed for reproducible output")
    parser.add_argument("--span-minutes", type=int, default=60, help="spread timestamps over the last N minutes")
    args = parser.parse_args()

    rng = random.Random(args.seed)
    now = datetime.now()
    delay = 1.0 / args.rate if args.rate > 0 else 0

    for i in range(args.count):
        when = now - timedelta(seconds=rng.uniform(0, args.span_minutes * 60))
        sys.stdout.write(build_line(rng, when) + "\n")
        if delay:
            sys.stdout.flush()
            time.sleep(delay)


if __name__ == "__main__":
    main()
