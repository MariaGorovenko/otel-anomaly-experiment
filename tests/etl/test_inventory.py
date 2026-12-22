import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from etl.inventory.runner import expected_ids, run_inventory
from etl.inventory.validation import check_batch, inspect_archive, sha256_file


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.raw = self.root / "raw" / "archives"
        self.raw.mkdir(parents=True)
        self.out = self.root / "reports"
        self.config = {
            "archives_dir": str(self.raw), "runs_per_scenario": 1,
            "fault_services": {"adFailure": "ad"}, "metadata_schema_version": 3,
            "warmup_seconds": 1, "normal_duration_seconds": 8, "fault_duration_seconds": 8,
            "expected_locust_users": 5,
        }

    def make_archive(self, bad_metric=False):
        logs = {"resourceLogs": [{"resource": {}, "scopeLogs": [
            {"logRecords": [{"timeUnixNano": "3000000000"}]}]}]}
        metric = {"name": "test", "gauge": {"dataPoints": [
            {"timeUnixNano": "3000000000", "asInt": "1"}]}}
        if bad_metric:
            metric["futureType"] = metric.pop("gauge")
        metrics = {"resourceMetrics": [{"resource": {}, "scopeMetrics": [{"metrics": [metric]}]}]}
        locust = {"users_start": 5, "users_end": 5, "requests": 1, "failures": 0}
        payload = {"logs.jsonl": json.dumps(logs) + "\n", "metrics.jsonl": json.dumps(metrics) + "\n"}
        meta = {"run_id": "normal_001", "scenario": "normal", "status": "completed",
                "metadata_schema_version": 3, "collector_restored": True,
                "warmup_seconds": 1, "duration_seconds": 8,
                "collector_started_at": "1970-01-01T00:00:01Z",
                "observation_started_at": "1970-01-01T00:00:02Z",
                "observation_ended_at": "1970-01-01T00:00:10Z",
                "collector_stopped_at": "1970-01-01T00:00:11Z",
                "phases": {"normal": {"start": "1970-01-01T00:00:02Z", "end": "1970-01-01T00:00:10Z"}},
                **{"locust_" + key: value for key, value in locust.items()}}
        for signal in ("logs", "metrics"):
            meta[signal] = {"size_bytes": len(payload[signal + ".jsonl"].encode()),
                            "valid_lines": 1, "invalid_lines": 0}
        payload.update({"metadata.json": json.dumps(meta), "locust_stats.json": json.dumps(locust)})
        path = self.raw / "normal_001.zip"
        with ZipFile(path, "w") as archive:
            for name, text in payload.items():
                archive.writestr("normal_001/" + name, text)
        return path

    def test_structure_unknown_metric(self):
        path = self.make_archive(bad_metric=True)
        with self.assertRaisesRegex(ValueError, "строка 1"):
            inspect_archive(path)
        report = run_inventory(self.config, ["normal_001"], False, self.out)
        self.assertEqual(report["status"], "error")

    def test_inventory_idempotence_and_raw(self):
        path = self.make_archive()
        before = sha256_file(path)
        report = run_inventory(self.config, ["normal_001"], False, self.out)
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["counts"]["logs"]["records"], 1)
        self.assertEqual(report["counts"]["metrics"]["records"], 1)
        initial = {f.name: f.read_bytes() for f in self.out.iterdir()}
        self.assertEqual(len(initial), 5)
        run_inventory(self.config, ["normal_001"], False, self.out)
        self.assertEqual(initial, {f.name: f.read_bytes() for f in self.out.iterdir()})
        self.assertEqual(before, sha256_file(path))

    def test_strict_missing(self):
        self.make_archive()
        self.assertEqual(expected_ids(self.config), {"normal_001", "fault_adFailure_001"})
        report = run_inventory(self.config, None, True, self.out)
        self.assertEqual(report["status"], "error")
        self.assertIn("missing_archive", (self.out / "issues.csv").read_text())

    def test_malformed_batch(self):
        with self.assertRaises(ValueError):
            check_batch({"resourceLogs": "not an array"}, "logs")

    def test_raw_output_forbidden(self):
        with self.assertRaises(ValueError):
            run_inventory(self.config, None, False, self.raw)


if __name__ == "__main__":
    unittest.main()
