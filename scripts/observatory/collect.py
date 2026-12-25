#!/usr/bin/env python3
"""Archive bounded summaries from public CoolCode sources, never private requests."""

import argparse
import gzip
import hashlib
import io
import json
import math
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "web/data"
API = "https://api.github.com/repos/jsdyer/jsdyer.github.io"
HUB = "https://github.com/jsdyer/jsdyer.github.io"
SITE = "https://coolcode.ca"
SOURCES = {
    "monitor": HUB + "/actions/workflows/service-monitor.yml",
    "builds": HUB + "/actions/workflows/pages.yml",
    "transfer": HUB + "/blob/collector-outcomes-log/collector-outcomes.json",
    "services": HUB + "/blob/collector-outcomes-log/service-checks.json",
    "catalogue": HUB + "/blob/main/data/tools.json",
    "cache": "https://github.com/jsdyer/observatory/blob/main/scripts/sources.json",
    "radar": SITE + "/radarscope/data/directory.json",
    "network": SITE + "/radarscope/data/current.json",
    "robots": SITE + "/robotwatch/data/requests.json",
}
AGENT = "CoolCodeCheck/1.0 (observatory)"
UTC = timezone.utc
LIMIT = 12_000_000
SLUG = re.compile("[a-z0-9]+(?:-[a-z0-9]+)*")
# Never copy arbitrary upstream strings into the public incident series.
GROUPS = {
    "checks": {
        "Browser tasks",
        "Render checks",
        "Catalogue dates",
        "Delivery checks",
        "Link audit",
        "Other checks",
    },
    "responses": set(
        (
            "malformed repository config discovery hidden backup cms admin api script "
            "asset data page server client other"
        ).split()
    ),
    "firewall": {
        "Browser Integrity Check",
        "Web Application Firewall",
        "Bot protection",
        "Rate limiting",
        "Access rules",
        "DDoS protection",
        "Other security service",
    },
    "verification": {
        "Academic Research",
        "Accessibility",
        "Advertising & Marketing",
        "Aggregator",
        "AI Assistant",
        "AI Crawler",
        "AI Search",
        "Archiver",
        "Feed Fetcher",
        "Monitoring & Analytics",
        "Page Preview",
        "Search Engine Crawler",
        "Search Engine Optimization",
        "Security",
        "Social Media Marketing",
        "Webhooks",
        "Other",
        "Other verified",
        "Unclassified",
    },
}


def expect(value):
    if not value:
        raise ValueError("Unexpected public source format")


def number(n):
    expect(type(n) is int and 0 <= n < 2**53)
    return n


def plain(s):
    expect(type(s) is str and 0 < len(s) <= 250 and not any(ord(c) < 32 for c in s))
    return s


def moment(value):
    d = datetime.fromisoformat(value)
    expect(d.tzinfo is not None)
    return d.astimezone(UTC)


def stamp(value):
    return value.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def day(s):
    expect(date.fromisoformat(s).isoformat() == s)
    return s


def digest(value):
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()[:12]


def atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n", encoding="utf-8"
    )
    tmp.replace(path)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read(url, *, headers_only=False, etag=None, raw=False):
    """Only talk to the selected public repository or CoolCode. Never follow redirects."""
    github = url.startswith(API + "/")
    expect(github or url.startswith(SITE + "/"))
    headers = {
        "User-Agent": AGENT,
        "Accept-Encoding": "gzip",
        "DNT": "1",
        "Sec-GPC": "1",
        "Accept": "application/vnd.github.raw+json" if raw else "application/json",
    }
    if etag:
        headers["If-None-Match"] = etag
    for attempt in range(3):
        try:
            req = Request(url, headers=headers, method="HEAD" if headers_only else "GET")
            with build_opener(NoRedirect()).open(req, timeout=24) as response:
                expect(response.status == 200 and response.geturl() == url)
                if headers_only:
                    return response.status, response.headers
                body = response.read(LIMIT + 1)
                expect(len(body) <= LIMIT)
                size = response.headers.get("Content-Length")
                expect(size is None or int(size) == len(body))
                encoding = response.headers.get("Content-Encoding", "identity").lower()
                if encoding == "gzip":
                    with gzip.GzipFile(fileobj=io.BytesIO(body)) as f:
                        body = f.read(LIMIT + 1)
                    expect(len(body) <= LIMIT)
                else:
                    expect(encoding == "identity")
                return json.loads(body)
        except HTTPError as error:
            if headers_only and etag and error.code == 304:
                return 304, error.headers
            if error.code < 500 or attempt == 2:
                raise
        except (TimeoutError, URLError, ConnectionError):
            if attempt == 2:
                raise
        time.sleep(1 + attempt)
    raise RuntimeError("Public source unavailable")


def workflow(key, now, options, get=read):
    slug = SOURCES[key].rsplit("/", 1)[1]
    days = number(options["workflowDays"])
    expect(0 < days <= 30)
    start = now - timedelta(days=days)
    index = {}
    total = None
    for page in range(1, 11):
        qs = urlencode(
            {"branch": "main", "created": stamp(start) + ".." + stamp(now), "per_page": 100, "page": page}
        )
        result = get(API + "/actions/workflows/" + slug + "/runs?" + qs)
        count = number(result["total_count"])
        if total is None:
            total = count
        expect(count == total and 0 < total <= 1000)
        rows = result["workflow_runs"]
        expect(len(rows) == min(100, total - (page - 1) * 100))
        for row in rows:
            uid = number(row["id"])
            expect(uid not in index)
            when = moment(row["created_at"])
            expect(start <= when <= now and row["head_branch"] == "main")
            triggered = row["event"]
            if triggered == "workflow_dispatch":
                triggered = (
                    "watchdog"
                    if (row.get("actor") or {}).get("login") == "jsdyer-coolcode-watchdog[bot]"
                    else "manual"
                )
            if triggered not in {"schedule", "watchdog", "manual", "push"}:
                triggered = "other"
            started = moment(row["run_started_at"]) if row.get("run_started_at") else None
            ended = moment(row["updated_at"]) if row["status"] == "completed" else None
            duration = (
                int((ended - started).total_seconds()) if ended and started and ended >= started else None
            )
            result_name = row["conclusion"] or row["status"]
            expect(re.fullmatch("[a-z_]{2,32}", result_name))
            index[uid] = dict(
                id=uid,
                created=stamp(when),
                trigger=triggered,
                attempt=number(row["run_attempt"]),
                result=result_name,
                started=stamp(started) if started else None,
                ended=stamp(ended) if ended else None,
                seconds=duration,
            )
        if len(index) == total:
            break
    expect(len(index) == total)
    out = dict(
        runs=sorted(index.values(), key=lambda r: (r["created"], r["id"]), reverse=True),
        start=stamp(start),
        until=stamp(now),
    )
    if key == "monitor":
        out["minute"] = number(options["monitorMinute"])
        expect(out["minute"] < 60)
    return out


def report(file):
    return read(API + "/contents/" + file + "?ref=collector-outcomes-log", raw=True)


def transfer(r):
    integrity = r["integrity"]
    tools = integrity["tools"]
    expect(tools and len({t["id"] for t in tools}) == len(tools))
    checks = sum(len(t["checks"]) for t in tools)
    expect(checks == number(integrity["expected_checks"]))

    def entry(item):
        measured = item["read_transfer"]
        return dict(
            checked=stamp(moment(item["checked_at"])),
            files=number(measured["files"]),
            body=number(measured["body_bytes"]),
            decoded=number(measured["decoded_bytes"]),
        )

    runs = [entry(x) for x in r["history"] if "read_transfer" in x]
    row = entry(r)
    expect(runs and runs[0] == row and row["files"] > 0 and row["body"] and row["decoded"])
    # Summarize only counts. No provider info, error text, identifiers or paths.
    outputs = Counter(v["output"]["status"] for v in r["rows"])
    deliveries = Counter(v["state"] for v in r["verification"]["delivery"].values())
    return dict(
        **row,
        history=runs,
        tools=len(tools),
        checks=checks,
        tested=sum(bool(t["checks"]) for t in tools),
        flags=sum(any(c.get("issues") for c in t["checks"]) for t in tools),
        workflows=len(r["rows"]),
        fresh=outputs["recent"],
        stale=outputs["stale"],
        pagesPassed=deliveries["pass"],
        pagesFailed=deliveries["failed"],
    )


def services(r):
    tests = []
    for test in r["checks"]:
        expect(type(test["ok"]) is bool)
        ms = test["ms"]
        expect(ms is None or (type(ms) in [int, float] and math.isfinite(ms) and ms >= 0))
        tests.append({"name": plain(test["name"]), "ok": test["ok"], "ms": ms})
    expect(tests)
    return dict(
        checked=stamp(moment(r["checked_at"])),
        tests=tests,
        total=len(tests),
        passed=sum(t["ok"] for t in tests),
    )


def catalogue_items(tools):
    expect(type(tools) is list and tools)
    found = {}
    for t in tools:
        key = t["id"]
        expect(SLUG.fullmatch(key) and key not in found)
        fields = []
        dates = []
        for probe in t["data_info"].get("probes", []):
            label = plain(probe["label"])
            value = probe.get("value")
            if value is not None:
                plain(value)
                if re.match(r"^\d{4}-\d\d-\d\d", value):
                    dates.append(day(value[:10]))
            fields.append((label, value, probe.get("count")))
        found[key] = dict(
            id=key,
            title=plain(t["title"]),
            fields=len(fields),
            hash=digest(sorted(fields, key=repr)) if fields else None,
            date=max(dates, default=None),
        )
    return list(found.values())


def catalogue(items, baseline, prior):
    old = {e["id"]: e for e in baseline}
    new = {e["id"]: e for e in items}
    expect(len(old) == len(baseline) and len(new) == len(items) and len(new) >= len(old) * 0.90)
    changes = []
    if old:
        for key in sorted(old.keys() | new.keys()):
            a, b = old.get(key), new.get(key)
            if a and b and a["hash"] == b["hash"]:
                continue
            kind = (
                "added" if not a else "removed" if not b else "date" if a["date"] != b["date"] else "metadata"
            )
            changes.append(
                dict(
                    id=key,
                    title=(b or a)["title"],
                    kind=kind,
                    prior=a["date"] if a else None,
                    current=b["date"] if b else None,
                )
            )
    return dict(
        items=items,
        tools=len(items),
        dated=sum(bool(t["date"]) for t in items),
        fingerprints=sum(bool(t["hash"]) for t in items),
        changes=changes,
        prior=prior,
    )


def get_catalogue(prior, now):
    items = catalogue_items(read(API + "/contents/data/tools.json?ref=main", raw=True))
    if prior:
        return catalogue(items, prior["items"], prior["checked"])
    try:
        # Seed one real comparison from the last published catalogue before today.
        qs = urlencode(
            dict(
                path="data/tools.json",
                until=stamp(now.replace(hour=0, minute=0, second=0) - timedelta(seconds=1)),
                per_page=1,
                sha="main",
            )
        )
        commit = read(API + "/commits?" + qs)[0]
        sha = commit["sha"]
        expect(re.fullmatch("[a-f0-9]{40}", sha))
        base = catalogue_items(read(API + "/contents/data/tools.json?ref=" + sha, raw=True))
        return dict(
            catalogue(items, base, stamp(moment(commit["commit"]["committer"]["date"]))), priorCommit=sha
        )
    except Exception:
        return catalogue(items, [], None)


def cache(previous, options, get=read):
    old = {r["path"]: r.get("validator") for r in (previous or {}).get("files", [])}
    files = []
    paths = options["cachePaths"]
    expect(0 < len(paths) <= 8 and len(set(paths)) == len(paths))
    for path in paths:
        expect(re.fullmatch(r"/[a-z0-9-]+/data/[a-z0-9_-]+\.json", path))
        status, headers = get(SITE + path, headers_only=True)
        mode = headers.get("CF-Cache-Status", "").upper()
        if mode not in {
            "HIT",
            "MISS",
            "BYPASS",
            "DYNAMIC",
            "UPDATING",
            "STALE",
            "REVALIDATED",
            "EXPIRED",
            "NONE",
            "UNKNOWN",
        }:
            mode = None
        maxage = re.search(r'(?:^|,)\s*max-age\s*=\s*"?(\d+)', headers.get("Cache-Control", ""), re.I)
        age = headers.get("Age", "")
        etag = headers.get("ETag")
        validator = digest(etag) if etag else None
        changed = validator != old[path] if validator and old.get(path) else None
        revalidate = None
        if etag:
            revalidate, _ = get(SITE + path, headers_only=True, etag=etag)
        files.append(
            dict(
                path=path,
                status=status,
                cache=mode,
                age=number(int(age)) if age.isdecimal() else None,
                ttl=number(int(maxage[1])) if maxage else None,
                validator=validator,
                etagChanged=changed,
                revalidate=revalidate,
            )
        )
    return dict(files=files)


def radar(data):
    current = day(data["asOf"])
    entries = data["entries"]
    expect(number(data["total"]) == len(entries) > 0)
    first = min(day(e["first"]) for e in entries)
    expect(first <= current)
    categories = Counter()
    patterns = added = changed = removed = 0
    for row in entries:
        expect(first <= row["first"] <= day(row["changed"]) <= current)
        if first < current:
            added += row["first"] == current
            changed += row["first"] < current and row["changed"] == current
        patterns += number(row["patternCount"])
        category = row["category"]
        expect(re.fullmatch(r"[A-Z0-9_]{1,64}", category))
        categories[category] += 1
    for row in data["removed"]:
        removed += day(row["date"]) == current
    return dict(
        day=current,
        first=first,
        total=len(entries),
        added=added,
        changed=changed,
        removed=removed,
        patterns=patterns,
        categories=dict(sorted(categories.items())),
    )


def network(data, options):
    expect(data["status"] == "ready")
    countries = []
    for country in options["networkCountries"]:
        expect(re.fullmatch("[A-Z]{2}", country))
        hours = {}
        for name, key, field, scale in (
            ("traffic", "values", "traffic", 100),
            ("ip_versions", "ipv6", "ipv6", 1),
        ):
            series = [s for s in data[name] if s["country"] == country]
            if not series:
                continue
            expect(len(series) == 1)
            row = series[0]
            expect(row["aggregation"] == "1h" and 0 < len(row[key]) == len(row["timestamps"]) <= 170)
            expect(row["normalization"] == ("MIN0_MAX" if scale == 100 else "PERCENTAGE"))
            seen = set()
            for time_string, v in zip(row["timestamps"], row[key]):
                at = stamp(moment(time_string))
                expect(at not in seen)
                seen.add(at)
                if v is not None:
                    expect(type(v) in (float, int) and 0 <= v * scale <= 100)
                    v = round(v * scale, 4)
                hours.setdefault(at, dict(at=at, ipv6=None, traffic=None))[field] = v
        if hours:
            countries.append(dict(country=country, hours=[hours[d] for d in sorted(hours)]))
    expect(countries and any(c["country"] == "CA" for c in countries))
    coverage = data.get("outage_coverage", {})
    count = None
    if (
        coverage.get("country") == "CA"
        and coverage.get("date_range") == "30d"
        and not coverage.get("truncated")
    ):
        count = number(coverage["received"])
    return dict(checked=stamp(moment(data["checked_at"])), outages=count, countries=countries)


def robots(data, now):
    start = day(data["start"])
    through = data["through"]
    if through:
        expect(start <= day(through) <= (now.date() - timedelta(days=2)).isoformat())
    else:
        expect(through is None and not data["days"])

    def released(n):
        if n is not None:
            expect(number(n) == 0 or n >= 10)
        return n

    def breakdown(field, rows, label, count, limit):
        out = {}
        for row in rows:
            kind = row[label]
            expect(kind not in out and number(row[count]) >= 10)
            if kind in GROUPS[field]:
                out[kind] = row[count]
        if limit is None:
            expect(not rows)
        else:
            released(limit - sum(out.values()))
        return out

    days = {}
    for row in data["days"]:
        when = day(row["day"])
        expect(start <= when <= through and when not in days)
        bots = row["bots"]
        own = None
        families = set()
        for bot in bots:
            family = bot["family"]
            expect(family not in families and number(bot["requests"]) >= 10)
            families.add(family)
            if family == "CoolCode checks":
                own = bot
            if "bytes" in bot:
                number(bot["bytes"])
            for key in ("missing", "large"):
                value = released(bot.get(key))
                if value is not None:
                    remainder = bot["requests"] - value
                    expect(remainder == 0 or remainder >= 10)

        def total(key, rows=bots):
            if not rows or any(bot.get(key) is None for bot in rows):
                return None
            return number(sum(number(bot[key]) for bot in rows))

        packet = dict(
            day=when,
            requests=total("requests"),
            bytes=total("bytes"),
            ownRequests=own["requests"] if own else None,
            ownBytes=own.get("bytes") if own else None,
            missing=total("missing"),
            large=total("large"),
            families=len(families),
        )
        for prop in ("partial", "sampled"):
            expect(type(row[prop]) is bool)
            packet[prop] = row[prop]
        if "checks" in row:
            packet["jobs"] = breakdown("checks", row["checks"], "job", "requests", packet["ownRequests"])
            expect(type(row.get("checksPartial", False)) is bool)
            packet["checksPartial"] = row.get("checksPartial", False)
        for field in ("responses", "firewall", "verification"):
            signal = row.get(field)
            packet[field] = None
            if signal is None:
                continue
            for prop in ("partial", "sampled"):
                expect(type(signal[prop]) is bool)
                packet[field + prop.title()] = signal[prop]
            if field == "verification":
                groups = signal["categories"]
                packet[field] = total("requests", groups)
                packet["categories"] = breakdown(field, groups, "category", "requests", packet[field])
                classified = [n for name, n in packet["categories"].items() if name != "Unclassified"]
                packet["classified"] = sum(classified) if classified else None
            else:
                packet[field] = released(signal["events"])
                packet[field + "Kinds"] = breakdown(field, signal["kinds"], "kind", "events", packet[field])
        days[when] = packet
    return dict(start=start, through=through, days=[days[d] for d in sorted(days)[-90:]])


def capture(now, previous, tasks):
    """Fail independently. Same-day retries only fill gaps in a partial day."""
    checked = stamp(now)
    today = checked[:10]
    same = previous.get("day") == today
    sample = dict(version=1, checked=checked, day=today, partial=False, sources={})
    recovered = 0
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = {
            key: pool.submit(task)
            for key, task in tasks.items()
            if not (same and previous["sources"][key]["status"] == "ok")
        }
        for key in tasks:
            if key not in jobs:
                sample[key] = previous[key]
                sample["sources"][key] = previous["sources"][key]
                continue
            prior = previous.get(key)
            try:
                value = jobs[key].result()
                value.setdefault("checked", checked)
                if prior:
                    expect(moment(value["checked"]) >= moment(prior["checked"]))
                    if key == "robots":
                        expect((value["through"] or "") >= (prior["through"] or ""))
                    if key == "radar":
                        expect(value["day"] >= prior["day"])
                status = "ok"
                recovered += 1
            except Exception as error:
                sample["partial"] = True
                value = prior
                status = "retained" if prior else "missing"
                print("::warning::Observatory " + key + " " + status + " (" + type(error).__name__ + ")")
            if value:
                sample[key] = value
            sample["sources"][key] = dict(
                status=status, url=SOURCES[key], checked=value["checked"] if value else None
            )
    if not recovered:
        raise RuntimeError("No new public observations. Kept all saved data.")
    return sample


def summarize(sample):
    def field(key, prop, fn=lambda v: v):
        if sample["sources"][key]["status"] == "ok":
            return fn(sample[key][prop])
        return None

    return dict(
        day=sample["day"],
        checked=sample["checked"],
        partial=sample["partial"],
        tools=field("catalogue", "tools"),
        dated=field("catalogue", "dated"),
        changes=field("catalogue", "changes", len) if sample.get("catalogue", {}).get("prior") else None,
        files=field("transfer", "files"),
        body=field("transfer", "body"),
        decoded=field("transfer", "decoded"),
        flags=field("transfer", "flags"),
        radar=field("radar", "total"),
        builds=field("builds", "runs", len),
        monitor=field("monitor", "runs", len),
        watchdog=field("monitor", "runs", lambda rows: sum(r["trigger"] == "watchdog" for r in rows)),
    )


def refresh(output, now, radar_input=None):
    options = json.loads(Path(__file__).with_name("sources.json").read_text())
    latest = output / "latest.json"
    history = output / "history.json"
    today = now.date().isoformat()
    snapshot = output / "archive" / (today + ".json")
    previous = {}
    summaries = []
    if latest.exists() or history.exists():
        previous = json.loads(latest.read_text(encoding="utf-8"))
        summaries = json.loads(history.read_text(encoding="utf-8"))["days"]
        expect(previous["version"] == 1 and moment(previous["checked"]) <= now and summaries)
        expect(day(previous["day"]) == summaries[-1]["day"] <= today)
        expect((output / "archive" / (previous["day"] + ".json")).is_file())
        if previous["day"] == today and not previous["partial"]:
            print("Observatory already captured today.")
            return
    expect(previous.get("day") == today or not snapshot.exists())

    def radar_source(section):
        if radar_input is None:
            return read(SOURCES[section])
        # Only the two public, already validated Radar Scope files from this run.
        path = radar_input / {"network": "current.json", "radar": "directory.json"}[section]
        expect(path.stat().st_size <= LIMIT)
        return json.loads(path.read_bytes())

    sample = capture(
        now,
        previous,
        {
            "monitor": lambda: workflow("monitor", now, options),
            "builds": lambda: workflow("builds", now, options),
            "catalogue": lambda: get_catalogue(previous.get("catalogue"), now),
            "transfer": lambda: transfer(report("collector-outcomes.json")),
            "services": lambda: services(report("service-checks.json")),
            "radar": lambda: radar(radar_source("radar")),
            "network": lambda: network(radar_source("network"), options),
            "robots": lambda: robots(read(SOURCES["robots"]), now),
            "cache": lambda: cache(previous.get("cache"), options),
        },
    )
    summary = summarize(sample)
    summaries = [s for s in summaries if s["day"] != today] + [summary]
    atomic(snapshot, sample)
    atomic(history, dict(version=1, checked=sample["checked"], days=summaries))
    atomic(latest, sample)
    print("Observatory", json.dumps(summary))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DATA)
    parser.add_argument("--radar-input", type=Path, help="Public Radar Scope data directory")
    args = parser.parse_args()
    refresh(args.output, datetime.now(UTC).replace(microsecond=0), args.radar_input)
