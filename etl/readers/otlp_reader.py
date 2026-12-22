"""1.1.A. Чтение исходных данных"""
from pathlib import Path
from .archive_reader import iter_jsonl


def iter_logs(archive_path: Path):
    # Перебираем физические строки JSONL.
    for batch in iter_jsonl(archive_path, "logs.jsonl"):

        # Перебираем ресурсы.
        for resource_log in batch.get("resourceLogs", []):
            resource = resource_log.get("resource", {})

            # Перебираем scopes внутри текущего ресурса.
            for scope_log in resource_log.get("scopeLogs", []):
                scope = scope_log.get("scope", {})

                # Перебираем отдельные логовые события.
                for record in scope_log.get("logRecords", []):
                    yield {
                        "resource": resource,
                        "scope": scope,
                        "record": record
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
    for batch in iter_jsonl(archive_path, "metrics.jsonl"):

        # Перебираем ресурсы.
        for resource_item in batch.get("resourceMetrics", []):
            resource = resource_item.get("resource", {})

            # Перебираем scopes текущего ресурса.
            for scope_item in resource_item.get("scopeMetrics", []):
                scope = scope_item.get("scope", {})

                # Перебираем определения метрик.
                for metric in scope_item.get("metrics", []):

                    # Определяем тип текущей метрики.
                    for metric_type in METRIC_TYPES:
                        if metric_type not in metric:
                            continue

                        metric_data = metric[metric_type]

                        # Перебираем отдельные метрические точки.
                        for point in metric_data.get("dataPoints", []):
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
                                "point": point
                            }