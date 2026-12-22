"""1.1.C. Итоговая инвентаризация. Проверки исходных архивов. Ни один исходный файл не изменяется."""
import hashlib
import json
from collections import Counter
from zipfile import ZipFile

from etl.inventory.profiler import iso_ns
from etl.readers.otlp_reader import METRIC_TYPES

FILES = ("metadata.json", "locust_stats.json", "logs.jsonl", "metrics.jsonl")


def sha256_file(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def objects(obj, key):
    # Отсутствующие/неверные структурные ключи не должны тихо теряться.
    value = obj.get(key)
    if not isinstance(value, list) or any(not isinstance(x, dict) for x in value):
        raise ValueError(f"{key}: ожидался список объектов")
    return value


def check_batch(batch, signal):
    """Независимый подсчет исходных записей для сверки с читателем."""
    counts = Counter()
    if not isinstance(batch, dict):
        raise ValueError("JSONL: ожидался объект")
    logs = signal == "logs"
    for resource in objects(batch, "resourceLogs" if logs else "resourceMetrics"):
        counts["resources"] += 1
        for scope in objects(resource, "scopeLogs" if logs else "scopeMetrics"):
            counts["scopes"] += 1
            if logs:
                counts["records"] += len(objects(scope, "logRecords"))
            else:
                for metric in objects(scope, "metrics"):
                    counts["definitions"] += 1
                    kinds = [kind for kind in METRIC_TYPES if kind in metric]
                    if len(kinds) != 1:
                        raise ValueError(f"Неизвестный/неоднозначный тип метрики: {metric.get('name')}")
                    points = objects(metric[kinds[0]], "dataPoints")
                    counts["records"] += len(points)
                    counts[kinds[0]] += len(points)
    return counts


def inspect_archive(path):
    """Проверяем структуру, хеши, CRC и все физические строки JSONL."""
    files = {}
    prefix = path.stem + "/"
    with ZipFile(path) as archive:
        members = [m.filename for m in archive.infolist() if not m.is_dir()]
        if len(members) != len(set(members)) or set(members) != {prefix + f for f in FILES}:
            raise ValueError("Неожиданный состав ZIP или дублирующиеся файлы")
        metadata = locust = None
        for name in FILES:
            digest = hashlib.sha256()
            counters = Counter()
            size = 0
            # Полное чтение ZipFile проверяет CRC без отдельной распаковки.
            with archive.open(prefix + name) as stream:
                if name.endswith(".json"):
                    payload = stream.read()
                    size = len(payload)
                    digest.update(payload)
                    value = json.loads(payload)
                    if not isinstance(value, dict):
                        raise ValueError(f"{name}: ожидался объект")
                    if name == "metadata.json":
                        metadata = value
                    else:
                        locust = value
                else:
                    for number, line in enumerate(stream, 1):
                        size += len(line)
                        digest.update(line)
                        counters["physical_lines"] += 1
                        if not line.strip():
                            counters["blank_lines"] += 1
                            continue
                        try:
                            counters.update(check_batch(json.loads(line), name[:-6]))
                            counters["valid_lines"] += 1
                        except (ValueError, TypeError, AttributeError) as error:
                            raise ValueError(f"{name}, строка {number}: {error}") from error
            if size == 0:
                raise ValueError(f"Пустой файл: {name}")
            files[name] = {"bytes": size, "sha256": digest.hexdigest(), **counters}
    return metadata, locust, files


def validate_metadata(run_id, meta, locust, files, config):
    issues = []
    def check(condition, code, message, severity="error"):
        if not condition:
            issues.append({"run_id": run_id, "severity": severity,
                           "code": code, "message": message})

    normal = run_id.startswith("normal_")
    fault = None if normal else run_id.removeprefix("fault_").rsplit("_", 1)[0]
    check(meta.get("run_id") == run_id, "run_id", "ID в метаданных отличается от имени ZIP")
    check(meta.get("metadata_schema_version") == config["metadata_schema_version"],
          "schema_version", "Неожиданная версия метаданных")
    check(meta.get("status") == "completed", "status", "Наблюдение не завершено")
    check(meta.get("scenario") == ("normal" if normal else "fault"), "scenario", "Не совпадает сценарий")
    check(meta.get("fault_flag") == fault, "fault_flag", "Не совпадает тип инъекции")
    check(meta.get("root_service") == config["fault_services"].get(fault), "root_service", "Не совпадает источник инъекции")
    check(meta.get("collector_restored") is True, "collector_restored", "Коллектор не восстановлен")
    if not normal:
        check(meta.get("flag_restored") is True, "flag_restored", "Флаг не восстановлен")
    check(meta.get("warmup_seconds") == config["warmup_seconds"], "warmup", "Неожиданная длительность прогрева")
    check(meta.get("duration_seconds") == config["normal_duration_seconds" if normal else "fault_duration_seconds"],
          "duration", "Неожиданная длительность наблюдения")
    start, obs_start, obs_end, stop = [iso_ns(meta[k]) for k in
        ("collector_started_at", "observation_started_at", "observation_ended_at", "collector_stopped_at")]
    check(start <= obs_start < obs_end <= stop, "time_order", "Нарушен порядок временных границ")
    expected_phases = ("normal",) if normal else ("normal", "fault", "recovery")
    check(set(meta["phases"]) == set(expected_phases), "phases", "Неожиданный состав фаз")
    previous = obs_start
    for name in expected_phases:
        if name not in meta["phases"]:
            continue
        phase = meta["phases"][name]
        left, right = iso_ns(phase["start"]), iso_ns(phase["end"])
        check(previous <= left < right <= obs_end, "phase_order", f"Нарушены границы фазы {name}")
        previous = right
    for key in ("users_start", "users_end", "requests", "failures"):
        check(locust.get(key) == meta.get("locust_" + key), "locust_mismatch", f"Не совпадает Locust: {key}")
    for key in ("users_start", "users_end"):
        check(locust.get(key) == config["expected_locust_users"], "load", f"Неожиданная нагрузка: {key}", "warning")
    for signal in ("logs", "metrics"):
        info = files[signal + ".jsonl"]
        saved = meta[signal]
        check(saved.get("size_bytes") == info["bytes"], "file_size", f"{signal}: не совпадает размер")
        check(saved.get("valid_lines") == info.get("valid_lines", 0), "line_count", f"{signal}: не совпадает число строк")
        check(saved.get("invalid_lines") == 0, "invalid_lines", f"{signal}: метаданные содержат битые строки")
        check(info.get("records", 0) > 0, "empty_signal", f"{signal}: нет записей")
    return issues
