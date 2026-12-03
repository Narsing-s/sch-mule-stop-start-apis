#!/usr/bin/env python3
"""Safely serialize the UI-provided scheduler configuration."""
import os
from pathlib import Path
from scheduler_safety import render_schedule

def main() -> int:
    content = render_schedule(
        os.environ.get("SCHEDULE_BG", ""),
        os.environ.get("STOP_TIME", ""),
        os.environ.get("STOP_ENABLED", ""),
        os.environ.get("START_TIME", ""),
        os.environ.get("START_ENABLED", ""),
    )
    Path("config/schedules.yml").write_text(content, encoding="utf-8")
    print("Validated scheduler configuration written to config/schedules.yml.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
