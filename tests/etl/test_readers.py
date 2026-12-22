import json
import unittest

from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from etl.readers.archive_reader import (
    iter_jsonl,
    iter_jsonl_numbered
)
from etl.readers.otlp_reader import iter_logs, iter_metrics


class ReaderTests(unittest.TestCase):

    def setUp(self):
        # Создаем временное синтетическое наблюдение.
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.path = Path(self.temp.name) / "test_001.zip"

        # Два события внутри одного scope.
        log_scope = {
            "scope": {"name": "test.logger"},
            "schemaUrl": "test-scope-schema",
            "logRecords": [
                {"body": {"stringValue": "first"}},
                {"body": {"stringValue": "second"}}
            ]
        }

        log_resource = {
            "resource": {"attributes": []},
            "schemaUrl": "test-resource-schema",
            "scopeLogs": [log_scope, log_scope]
        }

        logs = {
            "resourceLogs": [log_resource, log_resource]
        }

        # Метрика Sum с двумя метрическими точками.
        metric = {
            "name": "test.requests",
            "unit": "{requests}",
            "sum": {
                "aggregationTemporality": 2,
                "isMonotonic": True,
                "dataPoints": [
                    {"asInt": "10"},
                    {"asInt": "20"}
                ]
            }
        }

        metric_scope = {
            "scope": {"name": "test.metrics"},
            "schemaUrl": "test-scope-schema",
            "metrics": [metric, metric]
        }

        metric_resource = {
            "resource": {"attributes": []},
            "schemaUrl": "test-resource-schema",
            "scopeMetrics": [metric_scope, metric_scope]
        }

        metrics = {
            "resourceMetrics": [
                metric_resource,
                metric_resource
            ]
        }

        # В каждом JSONL две непустые строки
        # и одна пустая строка между ними.
        with ZipFile(self.path, "w") as archive:
            for filename, batch in [
                ("logs.jsonl", logs),
                ("metrics.jsonl", metrics)
            ]:
                content = json.dumps(batch)
                archive.writestr(
                    f"test_001/{filename}",
                    content + "\n\n" + content + "\n"
                )

    def test_jsonl_numbering(self):
        # Проверяем, что пустая строка не нарушает нумерацию.
        numbered = list(
            iter_jsonl_numbered(self.path, "logs.jsonl")
        )

        self.assertEqual(
            [number for number, _ in numbered],
            [1, 3]
        )

        # Старый генератор по-прежнему возвращает словари.
        batches = list(iter_jsonl(self.path, "logs.jsonl"))

        self.assertEqual(
            batches,
            [batch for _, batch in numbered]
        )

    def test_logs_coordinates_and_context(self):
        entries = list(iter_logs(self.path))

        self.assertEqual(len(entries), 16)

        # Проверяем координаты последнего события.
        entry = entries[-1]

        self.assertEqual(entry["raw_line_number"], 3)
        self.assertEqual(entry["raw_resource_index"], 1)
        self.assertEqual(entry["raw_scope_index"], 1)
        self.assertEqual(entry["raw_record_index"], 1)

        # Проверяем сохранение только дополнительного контекста.
        self.assertEqual(
            entry["resource_context"],
            {"schemaUrl": "test-resource-schema"}
        )

        self.assertEqual(
            entry["scope_context"],
            {"schemaUrl": "test-scope-schema"}
        )

    def test_metrics_coordinates_and_context(self):
        entries = list(iter_metrics(self.path))

        self.assertEqual(len(entries), 32)

        entry = entries[-1]

        self.assertEqual(entry["raw_line_number"], 3)
        self.assertEqual(entry["raw_resource_index"], 1)
        self.assertEqual(entry["raw_scope_index"], 1)
        self.assertEqual(entry["raw_metric_index"], 1)
        self.assertEqual(entry["raw_record_index"], 1)

        self.assertEqual(
            entry["resource_context"],
            {"schemaUrl": "test-resource-schema"}
        )

        self.assertEqual(
            entry["scope_context"],
            {"schemaUrl": "test-scope-schema"}
        )

        self.assertEqual(entry["metric"]["type"], "sum")
        self.assertTrue(entry["metric"]["isMonotonic"])
        self.assertEqual(entry["point"]["asInt"], "20")


if __name__ == "__main__":
    unittest.main()