#!/usr/bin/env python3
"""Optional HTTP health checks and schedule-based runtime optimization estimates."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from scheduler_safety import parse_inventory, parse_schedule


def parse_health_checks(text: str) -> dict[str, str]:
    endpoints = {}
    for line_number, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = [part.strip() for part in line.split("|")]
        if len(parts) != 2 or not all(parts):
            raise ValueError(f"Health-check line {line_number}: expected 'api-name | https://health-url'.")
        name, endpoint = parts
        parsed = urlparse(endpoint)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError(f"Health-check line {line_number}: endpoint must be an HTTPS URL without embedded credentials.")
        if name in endpoints:
            raise ValueError(f"Health-check line {line_number}: duplicate endpoint for {name!r}.")
        endpoints[name] = endpoint
    return endpoints


def estimate_runtime(schedule: dict, inventory_count: int) -> dict:
    stop = schedule["stop"]
    start = schedule["start"]
    if not stop["enabled"] or not start["enabled"]:
        return {
            "status": "INCOMPLETE_SCHEDULE",
            "timezone": schedule["timezone"],
            "business_group": schedule["business_group"],
            "inventory_count": inventory_count,
            "estimated_stopped_hours_per_day": None,
            "estimated_api_hours_avoided_per_day": None,
            "note": "Both scheduled STOP and START must be enabled to estimate downtime.",
        }
    from datetime import datetime, timedelta
    stop_at = datetime.strptime(stop["time"], "%H:%M")
    start_at = datetime.strptime(start["time"], "%H:%M")
    if start_at <= stop_at:
        start_at += timedelta(days=1)
    stopped_hours = (start_at - stop_at).total_seconds() / 3600
    return {
        "status": "ESTIMATE",
        "timezone": schedule["timezone"],
        "business_group": schedule["business_group"],
        "inventory_count": inventory_count,
        "stop_time": stop["time"],
        "start_time": start["time"],
        "estimated_stopped_hours_per_day": round(stopped_hours, 2),
        "estimated_api_hours_avoided_per_day": round(stopped_hours * inventory_count, 2),
        "note": "Schedule-based estimate only; excludes manual runs, holidays, deployment state and actual billing rates. No currency savings are inferred.",
    }


def _probe(endpoint: str, timeout: int, retries: int) -> dict:
    started = time.monotonic()
    last_error = ""
    for attempt in range(retries + 1):
        try:
            request = Request(endpoint, headers={"User-Agent": "mule-scheduler-health-check/1.0"})
            with urlopen(request, timeout=timeout) as response:
                status = int(response.status)
                return {
                    "status": "HEALTHY" if 200 <= status < 300 else "UNHEALTHY",
                    "http_status": status,
                    "duration_seconds": round(time.monotonic() - started, 2),
                    "attempts": attempt + 1,
                    "error": "",
                }
        except (HTTPError, URLError, TimeoutError, OSError) as exc:
            last_error = str(exc)[:400]
            if attempt < retries:
                time.sleep(min(2 ** attempt, 8))
    return {
        "status": "UNHEALTHY",
        "http_status": None,
        "duration_seconds": round(time.monotonic() - started, 2),
        "attempts": retries + 1,
        "error": last_error,
    }


def run_health_checks(analytics: dict, endpoints: dict[str, str], timeout: int = 10, retries: int = 2) -> dict:
    if str(analytics.get("action", "")).lower() != "start":
        return {"overall_status": "NOT_APPLICABLE", "configured_endpoints": len(endpoints), "checks": []}
    started_apps = [
        row for row in analytics.get("results", [])
        if row.get("result") == "SUCCESS" and str(row.get("final_state", "")).upper() in {"STARTED", "RUNNING"}
    ]
    checks = []
    unconfigured = []
    for row in started_apps:
        name = row.get("api", "")
        endpoint = endpoints.get(name)
        if not endpoint:
            unconfigured.append(name)
            continue
        result = _probe(endpoint, timeout, retries)
        checks.append({
            "api": name,
            "environment": row.get("environment", ""),
            "endpoint": endpoint,
            **result,
        })
    unhealthy = sum(1 for item in checks if item["status"] != "HEALTHY")
    if not endpoints or not checks:
        overall = "NOT_CONFIGURED"
    elif unhealthy:
        overall = "DEGRADED"
    elif unconfigured:
        overall = "PARTIAL"
    else:
        overall = "HEALTHY"
    return {
        "overall_status": overall,
        "configured_endpoints": len(endpoints),
        "checked": len(checks),
        "unconfigured_apps": unconfigured,
        "unhealthy": unhealthy,
        "checks": checks,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("health", "estimate"), required=True)
    parser.add_argument("--analytics", default="mule-execution-analytics.json")
    parser.add_argument("--health-config", default="config/health-checks.txt")
    parser.add_argument("--schedule", default="config/schedules.yml")
    parser.add_argument("--inventory", default="config/all/apis.txt")
    parser.add_argument("--output", default="")
    parser.add_argument("--timeout", type=int, default=10)
    parser.add_argument("--retries", type=int, default=2)
    args = parser.parse_args()
    try:
        if args.mode == "estimate":
            schedule = parse_schedule(Path(args.schedule).read_text(encoding="utf-8"))
            inventory = parse_inventory(Path(args.inventory).read_text(encoding="utf-8"))
            unique_inventory = {(row["name"].lower(), row["environment"].lower(), row["region"]) for row in inventory}
            result = estimate_runtime(schedule, len(unique_inventory))
            output = Path(args.output or "runtime-optimization-estimate.json")
            output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            summary = Path(__import__("os").environ.get("GITHUB_STEP_SUMMARY", "/dev/null"))
            if str(summary) != "/dev/null":
                with summary.open("a", encoding="utf-8") as stream:
                    stream.write("\n## Scheduled runtime optimization estimate\n")
                    stream.write(f"- Estimated scheduled stopped time per API: **{result.get('estimated_stopped_hours_per_day', 'N/A')} hours/day**\n")
                    stream.write(f"- Estimated API-hours avoided: **{result.get('estimated_api_hours_avoided_per_day', 'N/A')} per day**\n")
                    stream.write("- This is a schedule estimate, not a billing or currency-savings figure.\n")
            print(json.dumps(result, indent=2))
            return 0
        analytics = json.loads(Path(args.analytics).read_text(encoding="utf-8"))
        health_text = Path(args.health_config).read_text(encoding="utf-8") if Path(args.health_config).exists() else ""
        endpoints = parse_health_checks(health_text)
        result = run_health_checks(analytics, endpoints, max(1, args.timeout), max(0, args.retries))
        output = Path(args.output or "health-check-results.json")
        output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(result, indent=2))
        return 1 if result["overall_status"] == "DEGRADED" else 0
    except Exception as exc:
        print(f"::error::{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
