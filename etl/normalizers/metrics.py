from .common import (
    normalize_common,
    json_or_none,
    collect_extra
)

from etl.time_utils import timestamp_ns
from etl.json_utils import canonical, context_key

import hashlib


KNOWN_POINT_FIELDS = (
    "attributes",
    "droppedAttributesCount",
    "flags",
    "timeUnixNano",
    "startTimeUnixNano",
    "asInt",
    "asDouble",
    "count",
    "sum",
    "min",
    "max",
    "bucketCounts",
    "explicitBounds",
    "exemplars"
)


def int_or_none(value):
    """Преобразуем целочисленное значение метрики."""
    if value is None:
        return None

    if type(value) not in (int, str):
        raise ValueError(f"Некорректное целое число: {value!r}")

    return int(value)


def float_or_none(value):
    """Преобразуем вещественное значение метрики."""
    if value is None:
        return None

    if type(value) not in (int, float, str):
        raise ValueError(f"Некорректное вещественное число: {value!r}")

    return float(value)


def build_series_id(entry, run_id):
    """Формируем стабильный идентификатор временного ряда."""

    metric = entry["metric"]
    resource = entry["resource"]
    scope = entry["scope"]
    point = entry["point"]

    identity = {
        "run_id": run_id,

        "resource": context_key({
            "attributes": resource.get("attributes", [])
        }),

        "scope": context_key({
            "name": scope.get("name"),
            "version": scope.get("version"),
            "attributes": scope.get("attributes", [])
        }),

        "metric_name": metric["name"],
        "metric_type": metric["type"],
        "unit": metric.get("unit"),
        "temporality": metric.get("aggregationTemporality"),
        "monotonic": metric.get("isMonotonic"),

        "point": context_key({
            "attributes": point.get("attributes", [])
        })
    }

    serialized = canonical(identity)

    return hashlib.sha256(
        serialized.encode("utf-8")
    ).hexdigest()


def normalize_metric(entry, run_id):
    """Преобразуем метрическую точку в запись Staging."""

    metric = entry["metric"]
    point = entry["point"]

    # Поддерживаем исследованные типы метрик.
    if metric["type"] not in ("gauge", "sum", "histogram"):
        raise ValueError(
            f"Неподдерживаемый тип метрики: {metric['type']}"
        )

    # 1. Получаем общие поля.
    row = normalize_common(entry, run_id, point)

    # 2. Преобразуем основное время измерения.
    timestamp = timestamp_ns(point.get("timeUnixNano"))

    # 3. Преобразуем количества и границы интервалов.
    bucket_counts = point.get("bucketCounts")

    if bucket_counts is not None:
        bucket_counts = [
            int_or_none(value)
            for value in bucket_counts
        ]

    explicit_bounds = point.get("explicitBounds")

    if explicit_bounds is not None:
        explicit_bounds = [
            float_or_none(value)
            for value in explicit_bounds
        ]

    # 4. Дополняем общие поля специфическими.
    row.update({
        "timestamp_ns": timestamp,
        "timestamp": timestamp,

        # Координаты и описание метрики.
        "raw_metric_index": entry["raw_metric_index"],
        "metric_name": metric["name"],
        "description": metric.get("description"),
        "unit": metric.get("unit"),
        "metric_type": metric["type"],

        # Идентификатор временного ряда.
        "series_id": build_series_id(entry, run_id),

        # Время начала и свойства агрегации.
        "start_timestamp_ns": timestamp_ns(
            point.get("startTimeUnixNano")
        ),
        "aggregation_temporality": metric.get(
            "aggregationTemporality"
        ),
        "is_monotonic": metric.get("isMonotonic"),

        # Числовые значения.
        "value_int": int_or_none(point.get("asInt")),
        "value_double": float_or_none(point.get("asDouble")),

        # Поля гистограммы.
        "histogram_count": int_or_none(point.get("count")),
        "histogram_sum": float_or_none(point.get("sum")),
        "histogram_min": float_or_none(point.get("min")),
        "histogram_max": float_or_none(point.get("max")),
        "bucket_counts": bucket_counts,
        "explicit_bounds": explicit_bounds,

        # Дополнительные данные измерения.
        "exemplars_json": json_or_none(point.get("exemplars")),

        "extra_json": collect_extra(
            entry,
            point,
            KNOWN_POINT_FIELDS,
            additional_context={
                "metric_context": entry["metric_context"],
                "metric_data_context": entry["metric_data_context"]
            }
        )
    })

    return row