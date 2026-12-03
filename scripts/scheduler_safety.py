#!/usr/bin/env python3
"""Pure validation and audit helpers for the MuleSoft scheduler."""
from __future__ import annotations
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo
import json
import re

REGIONS = {"west", "westb", "east", "all", "auto"}
TIME_PATTERN = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")

def parse_schedule(text: str) -> dict[str, Any]:
    timezone_match = re.search(r'^\s*timezone:\s*["\']?([^\r\n"\']+)["\']?\s*$', text, re.MULTILINE)
    bg_match = re.search(r"""^\s*business_group:\s*(.*?)\s*$""", text, re.MULTILINE)
    timezone = timezone_match.group(1).strip() if timezone_match else "Asia/Kolkata"
    raw_business_group = bg_match.group(1).strip() if bg_match else ""
    try:
        if raw_business_group.startswith('"'):
            business_group = json.loads(raw_business_group)
        elif raw_business_group.startswith("'") and raw_business_group.endswith("'"):
            business_group = raw_business_group[1:-1]
        else:
            business_group = raw_business_group
    except json.JSONDecodeError as exc:
        raise ValueError("business_group must be a valid YAML/JSON string.") from exc
    if timezone != "Asia/Kolkata":
        raise ValueError(f"Only Asia/Kolkata is supported; found {timezone!r}.")
    if not business_group or any(ord(ch) < 32 for ch in business_group):
        raise ValueError("business_group is required and cannot contain control characters.")
    actions = {}
    for action in ("stop", "start"):
        section = re.search(rf"(?ms)^{action}:\s*\n(.*?)(?=^[A-Za-z0-9_-]+:\s*$|\Z)", text)
        body = section.group(1) if section else ""
        enabled = re.search(r"^\s*enabled:\s*(true|false)\s*$", body, re.MULTILINE | re.IGNORECASE)
        configured = re.search(r"""^\s*time:\s*["']?(\d{2}:\d{2})["']?\s*$""", body, re.MULTILINE)
        if not enabled:
            raise ValueError(f"{action}.enabled must be true or false.")
        if not configured or not TIME_PATTERN.fullmatch(configured.group(1)):
            raise ValueError(f"{action}.time must be a valid 24-hour HH:MM value.")
        actions[action] = {"enabled": enabled.group(1).lower() == "true", "time": configured.group(1)}
    if not any(item["enabled"] for item in actions.values()):
        raise ValueError("At least one scheduled action must be enabled.")
    return {"timezone": timezone, "business_group": business_group, **actions}

def parse_inventory(text: str) -> list[dict[str, str]]:
    rows = []
    for line_number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        for entry in line.split(","):
            entry = entry.split("#", 1)[0].strip()
            if not entry:
                continue
            parts = [part.strip() for part in entry.split("|")]
            if len(parts) != 3 or not all(parts):
                raise ValueError(f"Inventory line {line_number}: expected 'api-name | environment | region'.")
            name, environment, region = parts
            if region.lower() not in REGIONS:
                raise ValueError(f"Inventory line {line_number}: unsupported region {region!r}.")
            if any(ord(ch) < 32 for ch in name + environment + region):
                raise ValueError(f"Inventory line {line_number}: control characters are not allowed.")
            rows.append({"name": name, "environment": environment, "region": region.lower()})
    if not rows:
        raise ValueError("API inventory contains no application entries.")
    return rows

def next_enabled_action(schedule: dict[str, Any], now: datetime):
    timezone = ZoneInfo(schedule["timezone"])
    local_now = now.astimezone(timezone) if now.tzinfo else now.replace(tzinfo=timezone)
    candidates = []
    for action in ("stop", "start"):
        item = schedule[action]
        if not item["enabled"]:
            continue
        hour, minute = map(int, item["time"].split(":"))
        target = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if target <= local_now:
            target += timedelta(days=1)
        candidates.append((target, action, item["time"]))
    if not candidates:
        raise ValueError("No enabled stop/start schedule is configured.")
    return min(candidates, key=lambda row: row[0])

def build_audit_record(analytics: dict[str, Any], metadata: dict[str, str]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "recorded_at_utc": datetime.now(ZoneInfo("UTC")).isoformat(),
        "repository": metadata.get("repository", ""),
        "workflow_run_id": metadata.get("run_id", ""),
        "workflow_run_url": metadata.get("run_url", ""),
        "actor": metadata.get("actor", ""),
        "commit_sha": metadata.get("commit_sha", ""),
        "ref": metadata.get("ref", ""),
        "execution_environment": metadata.get("execution_environment", ""),
        "action": analytics.get("action", "unknown"),
        "business_group": analytics.get("business_group", ""),
        "total": int(analytics.get("total", 0)),
        "successful": int(analytics.get("successful", 0)),
        "failed": int(analytics.get("failed", 0)),
        "skipped": int(analytics.get("skipped", 0)),
        "duration_seconds": analytics.get("total_duration_seconds", 0),
        "overall_result": ("FAILED" if int(analytics.get("failed", 0)) else "PARTIAL" if int(analytics.get("skipped", 0)) else "SUCCESS"),
        "applications": [
            {"api": row.get("api", ""), "environment": row.get("environment", ""),
             "region": row.get("region", ""), "result": row.get("result", ""),
             "final_state": str(row.get("final_state", ""))[:500],
             "duration_seconds": row.get("duration_seconds", 0)}
            for row in analytics.get("results", [])
        ],
    }

def render_schedule(business_group: str, stop_time: str, stop_enabled: str, start_time: str, start_enabled: str) -> str:
    if not business_group.strip() or any(ord(ch) < 32 for ch in business_group):
        raise ValueError("Business Group must be non-empty and contain no control characters.")
    for label, value in (("STOP_TIME", stop_time), ("START_TIME", start_time)):
        if not TIME_PATTERN.fullmatch(value):
            raise ValueError(f"{label} must be a valid HH:MM time.")
    for label, value in (("STOP_ENABLED", stop_enabled), ("START_ENABLED", start_enabled)):
        if value not in {"true", "false"}:
            raise ValueError(f"{label} must be true or false.")
    lines = [
        "# Managed by MuleSoft Scheduler UI.",
        "timezone: Asia/Kolkata",
        f"business_group: {json.dumps(business_group)}",
        "",
        "stop:",
        f"  enabled: {stop_enabled}",
        f'  time: "{stop_time}"',
        "",
        "start:",
        f"  enabled: {start_enabled}",
        f'  time: "{start_time}"',
    ]
    return "\n".join(lines) + "\n"

def write_audit_record(analytics_path, output_path, metadata):
    analytics = json.loads(analytics_path.read_text(encoding="utf-8"))
    record = build_audit_record(analytics, metadata)
    output_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return record
