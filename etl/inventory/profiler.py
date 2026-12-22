"""1.1.B. Профилирование данных. Диагностическое профилирование одного наблюдения, без изменения Raw."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
from statistics import median

from etl.readers.archive_reader import read_metadata
from etl.readers.otlp_reader import iter_logs, iter_metrics

NS = 1_000_000_000
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
LOG_FIELDS = ("timeUnixNano", "observedTimeUnixNano", "severityNumber",
              "severityText", "body", "attributes", "traceId", "spanId", "flags", "eventName")
COMMON_METRIC_FIELDS = ("timeUnixNano", "startTimeUnixNano", "attributes", "flags", "exemplars")
METRIC_FIELDS = {
    "gauge": ("asInt", "asDouble"),
    "sum": ("asInt", "asDouble"),
    "histogram": ("count", "sum", "min", "max", "bucketCounts", "explicitBounds"),
}
SOURCE_KEYS = ("service.name", "container.name", "container.id",
               "host.name", "process.pid", "k8s.container.name")


def timestamp_ns(value):
    """Проверка и преобразование наносекундной метки."""
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return None
    try:
        number = int(value)
    except ValueError:
        return None
    return number if 0 < number <= 2**63 - 1 else None


def iso_ns(value):
    """Преобразование времени из метаданных в наносекунды без float."""
    # Метаданные имеют точность до микросекунд; не используем float.
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("В метаданных требуется часовой пояс")
    delta = dt - EPOCH
    return (delta.days * 86400 + delta.seconds) * NS + delta.microseconds * 1000


def canonical(value):
    """Стабильное представление для сравнения вложенных JSON-объектов."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def context_key(obj):
    """Сравнение ресурсов и наборов атрибутов независимо от порядка атрибутов."""
    # Порядок OTLP-атрибутов не определяет идентичность ресурса/ряда.
    result = dict(obj)
    if "attributes" in result:
        result["attributes"] = sorted(result["attributes"], key=canonical)
    return canonical(result)


def profile_fields(fields, obj):
    """Подсчет типов, пустых и нулевых значений."""
    # Считаем наличие отдельно от null, пустых значений и нулей.
    for name, value in obj.items():
        fields[name]["present"] += 1
        fields[name]["type:" + type(value).__name__] += 1
        if value is None:
            fields[name]["null"] += 1
        elif value in ("", [], {}):
            fields[name]["empty"] += 1
        elif type(value) in (int, float) and value == 0:
            fields[name]["zero"] += 1
        elif value == "0":
            fields[name]["zero_string"] += 1


def field_rows(fields, total, expected=()):
    """Формирование статистики по полям, включая пропуски."""
    for name in expected:
        fields.setdefault(name, Counter())
    return [
        {"field": name, "present": counts["present"],
         "missing": total - counts["present"],
         "null": counts["null"], "empty": counts["empty"],
         "zero": counts["zero"], "zero_string": counts["zero_string"],
         "types": {k[5:]: v for k, v in sorted(counts.items()) if k.startswith("type:")}}
        for name, counts in sorted(fields.items())
    ]


def profile_attributes(catalog, level, obj, weight=1):
    """Подсчет встречаемости атрибутов."""
    for attr in obj.get("attributes", []):
        value = attr.get("value", {})
        # Типы AnyValue сохраняем, не приводим числовые строки к float.
        for kind in value or {"<empty>": None}:
            catalog[(level, attr.get("key"), kind)] += weight


def source_candidates(obj):
    """Извлечение потенциальных идентификаторов источников."""
    # Сохраняем только признаки идентификации; сервис пока не назначаем.
    return {a["key"]: a.get("value") for a in obj.get("attributes", [])
            if a.get("key") in SOURCE_KEYS}


def profile_run(archive_path: Path):
    """Основная функция профилирования наблюдения. Читаем по одному наблюдению. Результат пригоден для JSON/CSV."""
    metadata = read_metadata(archive_path)
    phases = [(name, iso_ns(p["start"]), iso_ns(p["end"]))
              for name, p in metadata["phases"].items()]
    collector_start = iso_ns(metadata["collector_started_at"])
    observation_start = iso_ns(metadata["observation_started_at"])
    observation_end = iso_ns(metadata["observation_ended_at"])

    result = {"run_id": archive_path.stem, "signals": {}}
    attributes, sources, scopes, metrics = Counter(), Counter(), Counter(), Counter()
    series = defaultdict(list)

    for signal, reader in (("logs", iter_logs), ("metrics", iter_metrics)):
        counts = Counter()
        fields = defaultdict(lambda: defaultdict(Counter))
        first = last = None
        # Один ресурс и scope часто повторяются для многих точек OTLP.
        # Кешируем только последний объект, чтобы не увеличивать память.
        last_resource = last_scope = None
        resource_key = scope_key = None
        resource_sources = {}
        resource_weight = scope_weight = 0

        for entry in reader(archive_path):
            counts["records"] += 1
            resource, scope = entry["resource"], entry["scope"]
            record = entry["record"] if signal == "logs" else entry["point"]
            group = signal if signal == "logs" else entry["metric"]["type"]
            counts[group] += 1
            profile_fields(fields[group], record)
            if resource is not last_resource:
                if last_resource is not None:
                    profile_attributes(attributes, signal + ".resource", last_resource, resource_weight)
                last_resource = resource
                resource_weight = 0
                resource_key = context_key(resource)
                resource_sources = source_candidates(resource)
            if scope is not last_scope:
                if last_scope is not None:
                    profile_attributes(attributes, signal + ".scope", last_scope, scope_weight)
                last_scope = scope
                scope_weight = 0
                scope_key = context_key(scope)
            resource_weight += 1
            scope_weight += 1
            profile_attributes(attributes, signal + ".record", record)

            candidate = canonical({"resource": resource_sources,
                                   "record": source_candidates(record)})
            sources[(signal, candidate)] += 1
            scopes[(signal, scope.get("name"), scope.get("version"))] += 1

            t = timestamp_ns(record.get("timeUnixNano"))
            if t is None:
                raw_time = record.get("timeUnixNano")
                if raw_time is None or raw_time == "":
                    counts["event_time_missing"] += 1
                elif str(raw_time) == "0":
                    counts["event_time_zero"] += 1
                else:
                    counts["event_time_invalid"] += 1
                if signal == "logs":
                    t = timestamp_ns(record.get("observedTimeUnixNano"))
                    if t is not None:
                        counts["observed_time_used"] += 1

            if t is None:
                counts["time_missing"] += 1
            else:
                first = t if first is None else min(first, t)
                last = t if last is None else max(last, t)
                if t < collector_start:
                    phase = "before_collector"
                elif t < observation_start:
                    phase = "warmup"
                elif t >= observation_end:
                    phase = "after_observation"
                else:
                    phase = next((name for name, start, end in phases
                                  if start <= t < end), "phase_gap")
                counts["phase:" + phase] += 1

            if signal == "metrics":
                metric = entry["metric"]
                key = (metric["name"], group, metric["unit"],
                       metric["aggregationTemporality"], metric["isMonotonic"])
                metrics[key] += 1
                # Ряд определяется ресурсом, scope, метрикой и атрибутами точки.
                # Никакой агрегации значений здесь нет.
                series_key = (key, resource_key, scope_key,
                              context_key({"attributes": record.get("attributes", [])}))
                if t is not None:
                    series[series_key].append(t)

        if last_resource is not None:
            profile_attributes(attributes, signal + ".resource", last_resource, resource_weight)
        if last_scope is not None:
            profile_attributes(attributes, signal + ".scope", last_scope, scope_weight)

        result["signals"][signal] = {
            "counts": dict(counts), "min_timestamp_ns": first, "max_timestamp_ns": last,
            "fields": {g: field_rows(f, counts[g], LOG_FIELDS if g == "logs" else
                                     COMMON_METRIC_FIELDS + METRIC_FIELDS.get(g, ()))
                       for g, f in fields.items()}
        }

    # Интервалы считаем внутри отдельных рядов, а не между всеми
    # точками одной метрики. Медианы рядов не взвешиваются размером ряда.
    intervals = defaultdict(list)
    series_counts = Counter()
    repeated_times = Counter()
    for (metric_key, *_), times in series.items():
        series_counts[metric_key] += 1
        ordered = sorted(set(times))
        repeated_times[metric_key] += len(times) - len(ordered)
        if len(ordered) > 1:
            intervals[metric_key].append(median(
                b - a for a, b in zip(ordered, ordered[1:])
            ) / NS)

    result["metrics"] = []
    for key, count in metrics.items():
        name, kind, unit, temporality, monotonic = key
        gaps = intervals[key]
        result["metrics"].append({
            "name": name, "type": kind, "unit": unit, "temporality": temporality,
            "monotonic": monotonic, "points": count,
            "series_with_time": series_counts[key],
            "series_with_interval": len(gaps),
            "repeated_timestamp_points": repeated_times[key],
            "median_series_interval_seconds": median(gaps) if gaps else None,
        })
    result["sources"] = [
        {"signal": signal, **json.loads(candidate), "records": count}
        for (signal, candidate), count in sources.items()
    ]
    result["scopes"] = [{"signal": s, "name": n, "version": v, "records": count}
                        for (s, n, v), count in scopes.items()]
    result["attributes"] = [{"level": level, "key": key, "type": kind, "occurrences": count}
                            for (level, key, kind), count in attributes.items()]
    return result
