#!/usr/bin/env python3
"""Command-line preflight validation and execution audit generation."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import sys
from scheduler_safety import parse_inventory, parse_schedule, write_audit_record

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("preflight", "audit"), required=True)
    parser.add_argument("--inventory", default="config/all/apis.txt")
    parser.add_argument("--schedule", default="config/schedules.yml")
    parser.add_argument("--analytics", default="mule-execution-analytics.json")
    parser.add_argument("--output", default="scheduler-audit.json")
    parser.add_argument("--health-results", default="health-check-results.json")
    parser.add_argument("--runtime-estimate", default="runtime-optimization-estimate.json")
    args = parser.parse_args()
    try:
        if args.mode == "preflight":
            schedule = parse_schedule(Path(args.schedule).read_text(encoding="utf-8"))
            inventory = parse_inventory(Path(args.inventory).read_text(encoding="utf-8"))
            print(json.dumps({
                "status": "valid",
                "timezone": schedule["timezone"],
                "business_group": schedule["business_group"],
                "inventory_count": len(inventory),
                "environments": sorted({row["environment"] for row in inventory}, key=str.lower),
                "regions": sorted({row["region"] for row in inventory}),
            }, indent=2))
            return 0
        repository = os.getenv("GITHUB_REPOSITORY", "")
        metadata = {
            "repository": repository,
            "run_id": os.getenv("GITHUB_RUN_ID", ""),
            "run_url": os.getenv("GITHUB_SERVER_URL", "https://github.com").rstrip("/") + "/" + repository + "/actions/runs/" + os.getenv("GITHUB_RUN_ID", ""),
            "actor": os.getenv("GITHUB_ACTOR", ""),
            "commit_sha": os.getenv("GITHUB_SHA", ""),
            "ref": os.getenv("GITHUB_REF", ""),
            "execution_environment": os.getenv("MULE_EXECUTION_ENVIRONMENT", "sandbox"),
        }
        record = write_audit_record(Path(args.analytics), Path(args.output), metadata)
        health_path = Path(args.health_results)
        estimate_path = Path(args.runtime_estimate)
        if health_path.exists():
            health = json.loads(health_path.read_text(encoding="utf-8"))
            record["health"] = health
            if health.get("overall_status") == "DEGRADED":
                record["overall_result"] = "FAILED"
            elif health.get("overall_status") == "PARTIAL" and record["overall_result"] == "SUCCESS":
                record["overall_result"] = "PARTIAL"
        if estimate_path.exists():
            record["runtime_optimization_estimate"] = json.loads(estimate_path.read_text(encoding="utf-8"))
        Path(args.output).write_text(json.dumps(record, indent=2) + "\\n", encoding="utf-8")
        print(json.dumps({"audit_file": args.output, "overall_result": record["overall_result"], "applications": len(record["applications"])}, indent=2))
        return 0
    except Exception as exc:
        print(f"::error::{exc}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
