import json
import unittest

import pyarrow as pa

from etl.normalizers.logs import (
    normalize_log,
    normalize_severity
)
from etl.schemas.staging import LOGS_SCHEMA


class LogNormalizerTests(unittest.TestCase):

    def setUp(self):
        """Создаем тестовое раскрытое логовое событие."""
        self.entry = {
            "resource": {
                "attributes": [
                    {
                        "key": "service.name",
                        "value": {"stringValue": "currency"}
                    }
                ]
            },
            "scope": {
                "name": "currency",
                "version": "1.28.0"
            },
            "record": {
                "timeUnixNano": "1794877810246012225",
                "severityNumber": 9,
                "severityText": "INFO",
                "body": {
                    "stringValue": "conversion successful"
                }
            },
            "resource_context": {},
            "scope_context": {},
            "raw_line_number": 1,
            "raw_resource_index": 0,
            "raw_scope_index": 0,
            "raw_record_index": 0
        }

    def test_severity(self):
        """Проверяем нормализацию уровня логирования."""
        self.assertEqual(normalize_severity(17, None), "ERROR")
        self.assertEqual(normalize_severity(None, "warn"), "WARN")
        self.assertEqual(normalize_severity(0, "WARNING"), "WARN")
        self.assertEqual(normalize_severity(25, "INFO"), "INFO")
        self.assertEqual(normalize_severity(9, "ERROR"), "INFO")
        self.assertIsNone(normalize_severity(None, None))

    def test_normalize_log(self):
        """Проверяем преобразование обычного лога."""
        row = normalize_log(self.entry, "normal_001")

        self.assertEqual(row["run_id"], "normal_001")
        self.assertEqual(row["resource_service_name"], "currency")
        self.assertEqual(row["message"], "conversion successful")
        self.assertEqual(row["severity_level"], "INFO")
        self.assertEqual(row["timestamp_source"], "event")

        self.assertEqual(
            row["timestamp_ns"],
            1794877810246012225
        )

        self.assertIsNone(row["extra_json"])

    def test_observed_time(self):
        """Проверяем использование резервного времени."""
        record = self.entry["record"]

        record.pop("timeUnixNano")
        record["observedTimeUnixNano"] = "1794877810246012225"

        row = normalize_log(self.entry, "normal_001")

        self.assertIsNone(row["event_time_ns"])
        self.assertEqual(row["timestamp_source"], "observed")
        self.assertEqual(
            row["timestamp_ns"],
            1794877810246012225
        )

    def test_missing_fields(self):
        """Проверяем обработку отсутствующих полей."""
        self.entry["record"] = {}

        row = normalize_log(self.entry, "normal_001")

        self.assertIsNone(row["timestamp_ns"])
        self.assertIsNone(row["timestamp_source"])
        self.assertIsNone(row["severity_level"])
        self.assertIsNone(row["message"])
        self.assertIsNone(row["body_json"])

    def test_non_string_body(self):
        """Сохраняем тело сообщения, даже если оно не строковое."""
        self.entry["record"]["body"] = {"intValue": "42"}

        row = normalize_log(self.entry, "normal_001")

        self.assertIsNone(row["message"])
        self.assertEqual(
            json.loads(row["body_json"]),
            {"intValue": "42"}
        )

    def test_extra_fields(self):
        """Проверяем сохранение дополнительных полей."""
        self.entry["record"]["custom"] = "record_value"
        self.entry["resource"]["custom"] = "resource_value"

        row = normalize_log(self.entry, "normal_001")

        self.assertEqual(
            json.loads(row["extra_json"]),
            {
                "resource": {"custom": "resource_value"},
                "record": {"custom": "record_value"}
            }
        )

    def test_schema(self):
        """Проверяем соответствие схеме PyArrow."""
        row = normalize_log(self.entry, "normal_001")

        self.assertEqual(
            set(row),
            set(LOGS_SCHEMA.names)
        )

        table = pa.Table.from_pylist(
            [row],
            schema=LOGS_SCHEMA
        )

        self.assertEqual(table.num_rows, 1)
        self.assertEqual(table.schema, LOGS_SCHEMA)

        self.assertEqual(
            table["timestamp"].cast(pa.int64()).to_pylist(),
            [row["timestamp_ns"]]
        )