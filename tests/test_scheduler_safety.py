import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from scheduler_safety import build_audit_record, next_enabled_action, parse_inventory, parse_schedule, render_schedule, write_audit_record
from operations_insights import estimate_runtime, parse_health_checks, run_health_checks

VALID = """timezone: Asia/Kolkata
business_group: "Learning"
stop:
  enabled: true
  time: "21:03"
start:
  enabled: true
  time: "06:15"
"""

class ScheduleTests(unittest.TestCase):
    def test_parses_existing_schedule_shape(self):
        parsed = parse_schedule(VALID)
        self.assertEqual(parsed["business_group"], "Learning")
        self.assertEqual(parsed["start"]["time"], "06:15")
    def test_rejects_invalid_time(self):
        with self.assertRaisesRegex(ValueError, "valid 24-hour"):
            parse_schedule(VALID.replace("21:03", "25:90"))
    def test_rejects_all_disabled(self):
        with self.assertRaisesRegex(ValueError, "At least one"):
            parse_schedule(VALID.replace("enabled: true", "enabled: false"))
    def test_selects_nearest_action(self):
        now = datetime(2026, 12, 3, 20, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
        target, action, clock = next_enabled_action(parse_schedule(VALID), now)
        self.assertEqual((action, clock, target.day), ("stop", "21:03", 3))
    def test_rolls_to_next_day(self):
        now = datetime(2026, 12, 3, 22, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
        target, action, clock = next_enabled_action(parse_schedule(VALID), now)
        self.assertEqual((action, clock, target.day), ("start", "06:15", 4))
    def test_schedule_serializer_escapes_business_group(self):
        content = render_schedule('Ops "Team" $1', "21:03", "true", "06:15", "false")
        self.assertIn('business_group: "Ops \\"Team\\" $1"', content)
        self.assertEqual(parse_schedule(content)["business_group"], 'Ops "Team" $1')
    def test_schedule_serializer_rejects_invalid_time(self):
        with self.assertRaisesRegex(ValueError, "HH:MM"):
            render_schedule("Learning", "25:90", "true", "06:15", "true")

class InventoryTests(unittest.TestCase):
    def test_accepts_auto_and_explicit_rows(self):
        rows = parse_inventory("# header\napi-one | auto | auto\napi-two | Development | east")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["region"], "auto")
    def test_accepts_comma_separated_rows(self):
        rows = parse_inventory("api-one | Sandbox | west, api-two | QA | east")
        self.assertEqual([r["name"] for r in rows], ["api-one", "api-two"])
    def test_rejects_malformed_row(self):
        with self.assertRaisesRegex(ValueError, "expected"):
            parse_inventory("api-one | Sandbox")
    def test_rejects_invalid_region(self):
        with self.assertRaisesRegex(ValueError, "unsupported region"):
            parse_inventory("api-one | Sandbox | north")
    def test_rejects_empty_inventory(self):
        with self.assertRaisesRegex(ValueError, "no application"):
            parse_inventory("# no applications")

class OperationsInsightsTests(unittest.TestCase):
    def test_health_config_accepts_https_only(self):
        result = parse_health_checks("orders-api | https://orders.example.com/health")
        self.assertIn("orders-api", result)
        with self.assertRaisesRegex(ValueError, "HTTPS"):
            parse_health_checks("orders-api | http://orders.example.com/health")
    def test_health_config_rejects_embedded_credentials(self):
        with self.assertRaisesRegex(ValueError, "embedded credentials"):
            parse_health_checks("orders-api | https://user:pass@example.com/health")
    def test_runtime_estimate_calculates_overnight_window(self):
        schedule = parse_schedule(VALID)
        result = estimate_runtime(schedule, 14)
        self.assertEqual(result["estimated_stopped_hours_per_day"], 9.2)
        self.assertEqual(result["estimated_api_hours_avoided_per_day"], 128.8)
    def test_health_check_reports_not_configured_without_fake_checks(self):
        analytics = {"action":"start","results":[{"api":"orders-api","result":"SUCCESS","final_state":"STARTED"}]}
        result = run_health_checks(analytics, {})
        self.assertEqual(result["overall_status"], "NOT_CONFIGURED")
        self.assertEqual(result["checks"], [])

class AuditTests(unittest.TestCase):
    def test_audit_is_sanitized_and_has_api_details(self):
        analytics = {"action":"start","business_group":"Learning","total":1,"successful":1,"failed":0,
                     "skipped":0,"total_duration_seconds":2.5,
                     "results":[{"api":"orders-api","environment":"QA","region":"east","result":"SUCCESS",
                                 "final_state":"STARTED","duration_seconds":2.5}]}
        record = build_audit_record(analytics, {"actor":"operator","run_id":"123"})
        self.assertEqual(record["overall_result"], "SUCCESS")
        self.assertEqual(record["applications"][0]["api"], "orders-api")
        self.assertNotIn("client_secret", json.dumps(record).lower())
    def test_skipped_apis_are_reported_as_partial(self):
        record = build_audit_record({"action":"start","total":1,"successful":1,"failed":0,"skipped":2,"results":[]}, {})
        self.assertEqual(record["overall_result"], "PARTIAL")
    def test_writes_json_file(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = Path(directory)/"analytics.json", Path(directory)/"audit.json"
            source.write_text(json.dumps({"action":"stop","total":0,"failed":0,"results":[]}))
            write_audit_record(source, target, {})
            self.assertEqual(json.loads(target.read_text())["action"], "stop")

if __name__ == "__main__":
    unittest.main()
