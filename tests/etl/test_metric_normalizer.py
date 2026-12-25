import json
import unittest
from copy import deepcopy

import pyarrow as pa

from etl.normalizers.metrics import (
    normalize_metric,
    build_series_id,
    int_or_none,
    float_or_none
)

from etl.schemas.staging import METRICS_SCHEMA


class MetricNormalizerTests(unittest.TestCase):

    def setUp(self):
        """Создаем тестовую метрическую точку."""

        self.entry = {
            "resource": {
                "attributes": [
                    {
                        "key": "service.name",
                        "value": {"stringValue": "frontend"}
                    },
                    {
                        "key": "host.name",
                        "value": {"stringValue": "docker-desktop"}
                    }
                ]
            },

            "scope": {
                "name": "test_scope",
                "version": "1.0"
            },

            "metric": {
                "name": "http.requests",
                "description": "Number of requests",
                "unit": "{requests}",
                "type": "sum",
                "aggregationTemporality": 2,
                "isMonotonic": True
            },

            "point": {
                "timeUnixNano": "1794877810651193045",
                "startTimeUnixNano": "1794877809425274135",
                "asInt": "1148",
                "attributes": [
                    {
                        "key": "http.request.method",
                        "value": {"stringValue": "GET"}
                    },
                    {
                        "key": "http.response.status_code",
                        "value": {"intValue": "200"}
                    }
                ]
            },

            "resource_context": {},
            "scope_context": {},
            "metric_context": {},
            "metric_data_context": {},

            "raw_line_number": 1,
            "raw_resource_index": 0,
            "raw_scope_index": 0,
            "raw_metric_index": 0,
            "raw_record_index": 0
        }

    def test_numeric_conversion(self):
        """Проверяем преобразование чисел и пропусков."""

        self.assertEqual(int_or_none("1148"), 1148)
        self.assertEqual(int_or_none("0"), 0)
        self.assertEqual(float_or_none(0.005), 0.005)

        self.assertIsNone(int_or_none(None))
        self.assertIsNone(float_or_none(None))

        with self.assertRaises(ValueError):
            int_or_none(1.5)

    def test_sum(self):
        """Проверяем нормализацию Sum."""

        row = normalize_metric(self.entry, "normal_001")

        self.assertEqual(row["metric_type"], "sum")
        self.assertEqual(row["value_int"], 1148)
        self.assertTrue(row["is_monotonic"])
        self.assertEqual(row["aggregation_temporality"], 2)

        self.assertEqual(
            row["timestamp_ns"],
            1794877810651193045
        )

        self.assertEqual(
            row["start_timestamp_ns"],
            1794877809425274135
        )

        self.assertIsNone(row["histogram_count"])
        self.assertIsNone(row["extra_json"])

    def test_gauge(self):
        """Проверяем Gauge и сохранение нуля."""

        self.entry["metric"]["type"] = "gauge"
        self.entry["metric"]["aggregationTemporality"] = None
        self.entry["metric"]["isMonotonic"] = None

        self.entry["point"]["asInt"] = "0"

        row = normalize_metric(self.entry, "normal_001")

        self.assertEqual(row["value_int"], 0)
        self.assertIsNone(row["aggregation_temporality"])
        self.assertIsNone(row["is_monotonic"])

        # Проверяем также вещественное значение.
        self.entry["point"].pop("asInt")
        self.entry["point"]["asDouble"] = 0.25

        row = normalize_metric(self.entry, "normal_001")

        self.assertIsNone(row["value_int"])
        self.assertEqual(row["value_double"], 0.25)

    def test_histogram(self):
        """Проверяем нормализацию гистограммы."""

        self.entry["metric"]["type"] = "histogram"
        self.entry["metric"]["isMonotonic"] = None

        point = self.entry["point"]

        point.pop("asInt")
        point.update({
            "count": "10",
            "sum": 1.5,
            "min": 0.005,
            "max": 0.5,
            "bucketCounts": ["2", "3", "5"],
            "explicitBounds": [0.01, 0.1]
        })

        row = normalize_metric(self.entry, "normal_001")

        self.assertEqual(row["histogram_count"], 10)
        self.assertEqual(row["histogram_sum"], 1.5)
        self.assertEqual(row["histogram_min"], 0.005)
        self.assertEqual(row["histogram_max"], 0.5)
        self.assertEqual(row["bucket_counts"], [2, 3, 5])
        self.assertEqual(row["explicit_bounds"], [0.01, 0.1])

        self.assertIsNone(row["value_int"])
        self.assertIsNone(row["value_double"])
        self.assertIsNone(row["extra_json"])

    def test_series_id_stability(self):
        """Время, значение и порядок атрибутов не меняют ряд."""

        original_id = build_series_id(self.entry, "normal_001")

        changed = deepcopy(self.entry)

        changed["point"]["asInt"] = "2000"
        changed["point"]["timeUnixNano"] = "1794877910651193045"

        changed["resource"]["attributes"].reverse()
        changed["point"]["attributes"].reverse()

        changed_id = build_series_id(changed, "normal_001")

        self.assertEqual(original_id, changed_id)

    def test_series_id_separation(self):
        """Разные атрибуты и наблюдения определяют разные ряды."""

        original_id = build_series_id(self.entry, "normal_001")

        changed = deepcopy(self.entry)

        changed["point"]["attributes"][0]["value"] = {
            "stringValue": "POST"
        }

        self.assertNotEqual(
            original_id,
            build_series_id(changed, "normal_001")
        )

        self.assertNotEqual(
            original_id,
            build_series_id(self.entry, "normal_002")
        )

    def test_extra_fields(self):
        """Проверяем сохранение дополнительного контекста."""

        self.entry["point"]["custom"] = "point_value"
        self.entry["metric_context"]["custom"] = "metric_value"
        self.entry["metric_data_context"]["custom"] = "data_value"

        row = normalize_metric(self.entry, "normal_001")

        self.assertEqual(
            json.loads(row["extra_json"]),
            {
                "record": {"custom": "point_value"},
                "metric_context": {"custom": "metric_value"},
                "metric_data_context": {"custom": "data_value"}
            }
        )

    def test_schema(self):
        """Проверяем соответствие схеме PyArrow."""

        row = normalize_metric(self.entry, "normal_001")

        self.assertEqual(
            set(row),
            set(METRICS_SCHEMA.names)
        )

        table = pa.Table.from_pylist(
            [row],
            schema=METRICS_SCHEMA
        )

        self.assertEqual(table.num_rows, 1)
        self.assertEqual(table.num_columns, 42)
        self.assertEqual(table.schema, METRICS_SCHEMA)

        self.assertEqual(
            table["timestamp"].cast(pa.int64()).to_pylist(),
            [row["timestamp_ns"]]
        )