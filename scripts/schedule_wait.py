#!/usr/bin/env python3
"""Resolve the next enabled daily IST action.

The scheduler deliberately does not use cron. If the next action is more than
4h45m away, this run hands off to a fresh workflow_dispatch run before the
GitHub-hosted runner reaches its six-hour maximum.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import os
import re
import time

CONFIG = Path("config/schedules.yml")
TZ_NAME = "Asia/Kolkata"
HANDOFF_AFTER_SECONDS = 4 * 60 * 60 + 45 * 60

schedule_text = CONFIG.read_text(encoding="utf-8")
from scheduler_safety import parse_schedule, next_enabled_action

try:
    schedule = parse_schedule(schedule_text)
    business_group = schedule["business_group"]
    now = datetime.now(ZoneInfo(TZ_NAME))
    target, action, configured_time = next_enabled_action(schedule, now)
except Exception as exc:
    raise SystemExit(str(exc))
seconds = max(0, int((target - now).total_seconds()))

print(f"Current IST time: {now:%Y-%m-%d %H:%M:%S}")
print(f"Business Group: {business_group}")
print(f"Next action: {action} at {configured_time} IST ({target:%Y-%m-%d %H:%M:%S})")
print(f"Seconds until action: {seconds}")


def dispatch_next_cycle() -> None:
    token = os.getenv("GITHUB_TOKEN", "").strip()
    repository = os.getenv("GITHUB_REPOSITORY", "").strip()
    server = os.getenv("GITHUB_SERVER_URL", "https://github.com").rstrip("/")
    if not token or not repository:
        raise SystemExit("GITHUB_TOKEN/GITHUB_REPOSITORY unavailable for scheduler handoff.")
    import json
    import urllib.request
    if server == "https://github.com":
        url = f"https://api.github.com/repos/{repository}/actions/workflows/mule-api-scheduler.yml/dispatches"
    else:
        url = f"{server}/api/v3/repos/{repository}/actions/workflows/mule-api-scheduler.yml/dispatches"
    scheduler_ref = os.getenv("SCHEDULER_REF", "main").strip() or "main"
    payload = json.dumps({"ref": scheduler_ref, "inputs": {"action": "schedule", "region": "all", "business_group": business_group, "execution_environment": os.getenv("MULE_EXECUTION_ENVIRONMENT", "sandbox")}}).encode("utf-8")
    request = urllib.request.Request(url,data=payload,method="POST",headers={"Accept":"application/vnd.github+json","Authorization":f"Bearer {token}","X-GitHub-Api-Version":"2022-11-28","Content-Type":"application/json","User-Agent":"sch-mule-stop-start-apis-scheduler"})
    with urllib.request.urlopen(request,timeout=30) as response:
        if response.status not in (200,201,204):
            raise SystemExit(f"workflow_dispatch returned HTTP {response.status}")
    print("Queued next scheduler cycle with workflow_dispatch.",flush=True)
    with open(os.environ["GITHUB_OUTPUT"],"a",encoding="utf-8") as out:
        out.write("handoff=true\n")
        out.write(f"business_group={business_group}\n")
        out.write("action=\n")
        out.write("configured_time=\n")

if seconds > HANDOFF_AFTER_SECONDS:
    print(f"Next action is {seconds / 3600:.2f}h away. Waiting {HANDOFF_AFTER_SECONDS / 3600:.2f}h, then handing off to a fresh workflow run.")
    time.sleep(HANDOFF_AFTER_SECONDS)
    dispatch_next_cycle()
    raise SystemExit(0)

with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
    out.write("handoff=false\n")
    out.write(f"business_group={business_group}\n")
    out.write(f"action={action}\n")
    out.write(f"configured_time={configured_time}\n")

if seconds:
    print(f"Waiting {seconds} seconds...")
    time.sleep(seconds)

print("Configured time reached.", flush=True)