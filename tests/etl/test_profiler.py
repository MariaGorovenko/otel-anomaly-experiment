import unittest
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json

from etl.inventory.profiler import (
    timestamp_ns, iso_ns, context_key, profile_fields, field_rows, profile_run
)


class ProfilerTests(unittest.TestCase):
    def test_fields(self):
        fields = defaultdict(Counter)
        profile_fields(fields, {"a": 0, "b": False, "c": None, "d": ""})
        profile_fields(fields, {"a": "0", "b": True, "d": {}})
        rows = {r["field"]: r for r in field_rows(fields, 2, ("absent",))}
        self.assertEqual(rows["a"]["zero"], 1)
        self.assertEqual(rows["a"]["zero_string"], 1)
        self.assertEqual(rows["b"]["zero"], 0)
        self.assertEqual(rows["c"]["missing"], 1)
        self.assertEqual(rows["d"]["empty"], 2)
        self.assertEqual(rows["absent"]["missing"], 2)

    def test_time(self):
        self.assertEqual(timestamp_ns("123"), 123)
        for value in (None, True, 0, "0", "", "invalid", 1.5, 2**63):
            self.assertIsNone(timestamp_ns(value))
        self.assertEqual(iso_ns("1970-01-01T00:00:00.000001+00:00"), 1000)

    def test_attribute_order(self):
        self.assertEqual(context_key({"attributes": [{"key": "a"}, {"key": "b"}]}),
                         context_key({"attributes": [{"key": "b"}, {"key": "a"}]}))

    def test_observation(self):
        meta = {"collector_started_at": "1970-01-01T00:00:01Z",
                "observation_started_at": "1970-01-01T00:00:02Z",
                "observation_ended_at": "1970-01-01T00:00:10Z",
                "phases": {"normal": {"start": "1970-01-01T00:00:02Z",
                                      "end": "1970-01-01T00:00:10Z"}}}
        attr = {"key": "service.name", "value": {"stringValue": "ad"}}
        resource = {"attributes": [attr]}
        logs = {"resourceLogs": [{"resource": resource, "scopeLogs": [
            {"logRecords": [{"observedTimeUnixNano": "3000000000"}, {}]}]}]}
        metrics = {"resourceMetrics": [{"resource": resource, "scopeMetrics": [
            {"metrics": [{"name": "test", "gauge": {"dataPoints": [
                {"timeUnixNano": "3000000000", "asInt": "1"},
                {"timeUnixNano": "5000000000", "asInt": "2"}]}}]}]}]}
        with TemporaryDirectory() as directory:
            path = Path(directory) / "normal_001.zip"
            with ZipFile(path, "w") as archive:
                for name, obj in (("metadata.json", meta), ("logs.jsonl", logs),
                                  ("metrics.jsonl", metrics)):
                    archive.writestr("normal_001/" + name, json.dumps(obj) + "\n")
            report = profile_run(path)
        counts = report["signals"]["logs"]["counts"]
        self.assertEqual(counts["records"], 2)
        self.assertEqual(counts["observed_time_used"], 1)
        self.assertEqual(counts["time_missing"], 1)
        self.assertEqual(report["metrics"][0]["median_series_interval_seconds"], 2)
        self.assertEqual(report["metrics"][0]["points"], 2)
        self.assertEqual(report["attributes"][0]["occurrences"], 2)


if __name__ == "__main__":
    unittest.main()
