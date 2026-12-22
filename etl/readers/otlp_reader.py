"""1.1.A. Чтение исходных данных"""
from pathlib import Path
from .archive_reader import iter_jsonl_numbered


def iter_logs(archive_path: Path):
    # Перебираем физические строки JSONL.
    for line_number, batch in iter_jsonl_numbered(
        archive_path, "logs.jsonl"
    ):

        # Перебираем ресурсы.
        for resource_index, resource_log in enumerate(
            batch.get("resourceLogs", [])
        ):
            resource = resource_log.get("resource", {})
            resource_context = {
                key: value
                for key, value in resource_log.items()
                if key not in ("resource", "scopeLogs")
            }

            # Перебираем scopes внутри текущего ресурса.
            for scope_index, scope_log in enumerate(
                resource_log.get("scopeLogs", [])
            ):
                scope = scope_log.get("scope", {})
                scope_context = {
                    key: value
                    for key, value in scope_log.items()
                    if key not in ("scope", "logRecords")
                }

                # Перебираем отдельные логовые события.
                for record_index, record in enumerate(
                    scope_log.get("logRecords", [])
                ):
                    yield {
                        "resource": resource,
                        "scope": scope,
                        "record": record,

                        "resource_context": resource_context,
                        "scope_context": scope_context,

                        "raw_line_number": line_number,
                        "raw_resource_index": resource_index,
                        "raw_scope_index": scope_index,
                        "raw_record_index": record_index
                    }


# Поддерживаемые типы метрик.
METRIC_TYPES = (
    "gauge",
    "sum",
    "histogram",
    "exponentialHistogram",
    "summary"
)


def iter_metrics(archive_path: Path):
    # Перебираем физические строки JSONL.
    for line_number, batch in iter_jsonl_numbered(archive_path, "metrics.jsonl"):

        # Перебираем ресурсы.
        for resource_index, resource_item in enumerate(
            batch.get("resourceMetrics", [])
        ):
            resource = resource_item.get("resource", {})
            resource_context = {
                key: value
                for key, value in resource_item.items()
                if key not in ("resource", "scopeMetrics")
            }

            # Перебираем scopes текущего ресурса.
            for scope_index, scope_item in enumerate(resource_item.get("scopeMetrics", [])):
                scope = scope_item.get("scope", {})
                scope_context = {
                    key: value
                    for key, value in scope_item.items()
                    if key not in ("scope", "metrics")
                }

                # Перебираем определения метрик.
                for metric_index, metric in enumerate(scope_item.get("metrics", [])):

                    # Определяем тип текущей метрики.
                    for metric_type in METRIC_TYPES:
                        if metric_type not in metric:
                            continue

                        metric_context = {
                            key: value
                            for key, value in metric.items()
                            if key not in ("name", "description", "unit", metric_type)
                        }

                        metric_data = metric[metric_type]
                        metric_data_context = {
                            key: value
                            for key, value in metric_data.items()
                            if key not in (
                                "dataPoints",
                                "aggregationTemporality",
                                "isMonotonic"
                            )
                        }

                        # Перебираем отдельные метрические точки.
                        for point_index, point in enumerate(metric_data.get("dataPoints", [])):
                            yield {
                                "resource": resource,
                                "scope": scope,
                                "metric": {
                                    "name": metric.get("name"),
                                    "description": metric.get("description"),
                                    "unit": metric.get("unit"),
                                    "type": metric_type,
                                    "aggregationTemporality": metric_data.get(
                                        "aggregationTemporality"
                                    ),
                                    "isMonotonic": metric_data.get("isMonotonic")
                                },
                                "point": point,
                                "resource_context": resource_context,
                                "scope_context": scope_context,
                                "metric_context": metric_context,
                                "metric_data_context": metric_data_context,
                                "raw_line_number": line_number,
                                "raw_resource_index": resource_index,
                                "raw_scope_index": scope_index,
                                "raw_metric_index": metric_index,
                                "raw_record_index": point_index
                            }