"""1.1.C. Итоговая инвентаризация. Последовательная инвентаризация и запись пяти согласованных отчетов."""
import csv
import hashlib
import json
import logging
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from etl.inventory.profiler import profile_run, canonical
from etl.inventory.validation import inspect_archive, sha256_file, validate_metadata
from etl.readers.archive_reader import find_archives

LOGGER = logging.getLogger(__name__)
REPORT_VERSION = 1


def expected_ids(config):
    prefixes = ["normal"] + ["fault_" + name for name in config["fault_services"]]
    return {f"{prefix}_{i:03d}" for prefix in prefixes
            for i in range(1, config["runs_per_scenario"] + 1)}


def write_csv(path, rows, first_columns):
    # Для вложенных значений сохраняем JSON, а не Python repr.
    columns = list(first_columns) + sorted({k for row in rows for k in row} - set(first_columns))
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: canonical(v) if isinstance(v, (list, dict)) else v
                             for k, v in row.items()})


def run_inventory(config, run_ids, strict, output):
    archives_dir = Path(config["archives_dir"])
    output = Path(output)
    # Отчеты никогда не пишем в Raw.
    if output.resolve().is_relative_to(archives_dir.resolve().parent):
        raise ValueError("Каталог отчетов не должен находиться в Raw")

    available = {p.stem: p for p in find_archives(archives_dir)}
    selected = sorted(set(run_ids) if run_ids else available)
    expected = expected_ids(config)
    issues, runs, metrics, sources = [], [], [], []
    totals, fields, field_groups = Counter(), defaultdict(Counter), Counter()
    attributes, scopes = Counter(), Counter()
    fingerprints = {}

    def issue(run_id, code, message, severity="error"):
        issues.append({"run_id": run_id, "severity": severity,
                       "code": code, "message": message})

    if strict:
        for missing in sorted(expected - set(available)):
            issue(missing, "missing_archive", "Отсутствует ожидаемый архив")
        for extra in sorted(set(available) - expected):
            issue(extra, "unexpected_archive", "Лишний архив в каноническом наборе")
    if not selected:
        issue("", "empty_selection", "Не найдено ни одного наблюдения")

    for index, run_id in enumerate(selected, 1):
        LOGGER.info("[%d/%d] %s", index, len(selected), run_id)
        row = {"run_id": run_id, "inventory_status": "error"}
        runs.append(row)
        if run_id not in available:
            issue(run_id, "missing_archive", "Архив не найден")
            continue
        path = available[run_id]
        try:
            before = sha256_file(path)
            fingerprints[run_id] = before
            row.update(archive_sha256=before, archive_bytes=path.stat().st_size)
            meta, locust, files = inspect_archive(path)
            row.update(scenario=meta.get("scenario"), fault_type=meta.get("fault_flag"),
                       root_service=meta.get("root_service"), metadata_status=meta.get("status"),
                       metadata_schema_version=meta.get("metadata_schema_version"),
                       warmup_seconds=meta.get("warmup_seconds"), duration_seconds=meta.get("duration_seconds"),
                       observation_started_at=meta.get("observation_started_at"),
                       observation_ended_at=meta.get("observation_ended_at"),
                       phases=meta.get("phases"), switch_events=meta.get("switch_events"),
                       locust=locust, files=files)
            issues.extend(validate_metadata(run_id, meta, locust, files, config))
            report = profile_run(path)
            # Независимая сверка: профиль должен содержать каждую считанную запись.
            for signal, data in report["signals"].items():
                counts = data["counts"]
                if counts.get("records", 0) != files[signal + ".jsonl"].get("records", 0):
                    raise ValueError(f"Не совпадает число исходных и извлеченных записей: {signal}")
                row[signal + "_records"] = counts.get("records", 0)
                row[signal + "_counts"] = counts
                row[signal + "_min_ns"] = data["min_timestamp_ns"]
                row[signal + "_max_ns"] = data["max_timestamp_ns"]
                for name in ("time_missing", "event_time_invalid"):
                    if counts.get(name, 0):
                        issue(run_id, name, f"{signal}: {counts[name]}", "warning")
            raw_types = files["metrics.jsonl"]
            for kind in ("gauge", "sum", "histogram", "exponentialHistogram", "summary"):
                if raw_types.get(kind, 0) != report["signals"]["metrics"]["counts"].get(kind, 0):
                    raise ValueError(f"Не совпадает число точек типа {kind}")

            # Сводим статистику без накопления самих записей телеметрии.
            for signal, data in report["signals"].items():
                for key, count in data["counts"].items():
                    totals[(signal, key)] += count
                for group, items in data["fields"].items():
                    field_groups[group] += data["counts"][group]
                    for item in items:
                        counter = fields[(group, item["field"])]
                        for name in ("present", "null", "empty", "zero", "zero_string"):
                            counter[name] += item[name]
                        for kind, count in item["types"].items():
                            counter["type:" + kind] += count
            metrics.extend({"run_id": run_id, **item} for item in report["metrics"])
            sources.extend({"run_id": run_id, **item} for item in report["sources"])
            for item in report["attributes"]:
                attributes[(item["level"], item["key"], item["type"])] += item["occurrences"]
            for item in report["scopes"]:
                scopes[(item["signal"], item["name"], item["version"])] += item["records"]
            row["inventory_status"] = "error" if any(
                i["run_id"] == run_id and i["severity"] == "error" for i in issues
            ) else "ok"
        except (OSError, BadZipFile, ValueError, KeyError, TypeError, AttributeError, RuntimeError) as error:
            issue(run_id, "archive_or_profile_error", str(error))
            LOGGER.error("%s: %s", run_id, error)
        finally:
            if run_id in fingerprints:
                try:
                    unchanged = sha256_file(path) == fingerprints[run_id]
                except OSError:
                    unchanged = False
                if not unchanged:
                    issue(run_id, "raw_changed", "Исходный ZIP изменился или недоступен")
                    row["inventory_status"] = "error"

    field_summary = []
    for (group, name), counter in sorted(fields.items()):
        field_summary.append({"group": group, "field": name,
                              "missing": field_groups[group] - counter["present"],
                              **{k: counter[k] for k in ("present", "null", "empty", "zero", "zero_string")},
                              "types": {k[5:]: v for k, v in counter.items() if k.startswith("type:")}})
    summary = {
        "inventory_version": REPORT_VERSION, "strict": strict,
        "status": "error" if any(i["severity"] == "error" for i in issues) else "ok",
        "expected_runs": len(expected), "available_runs": len(available),
        "selected_runs": len(selected),
        "profiled_runs": sum("logs_records" in r and "metrics_records" in r for r in runs),
        "selected_by_scenario": dict(Counter(r.rsplit("_", 1)[0] for r in selected)),
        "input_fingerprint": hashlib.sha256(canonical(fingerprints).encode()).hexdigest(),
        "successful_runs": sum(r["inventory_status"] == "ok" for r in runs),
        "issues": dict(Counter(i["severity"] for i in issues)),
        "archive_sha256": fingerprints,
        "counts": {signal: {k: v for (s, k), v in totals.items() if s == signal}
                   for signal in ("logs", "metrics")},
        "unique_metric_names": len({m["name"] for m in metrics if m["name"]}),
        "fields": field_summary,
        "attributes": [{"level": l, "key": k, "type": t, "occurrences": v}
                       for (l, k, t), v in attributes.items()],
        "scopes": [{"signal": s, "name": n, "version": v, "records": count}
                   for (s, n, v), count in scopes.items()],
    }
    # Подготавливаем все файлы до замены предыдущего результата; summary записываем последним.
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output) as temp:
        temp = Path(temp)
        write_csv(temp / "runs.csv", runs, ("run_id", "inventory_status"))
        write_csv(temp / "metrics.csv", metrics, ("run_id", "name", "type", "unit"))
        write_csv(temp / "sources.csv", sources, ("run_id", "signal", "resource", "record", "records"))
        write_csv(temp / "issues.csv", issues, ("run_id", "severity", "code", "message"))
        (temp / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        for filename in ("runs.csv", "metrics.csv", "sources.csv", "issues.csv", "summary.json"):
            (temp / filename).replace(output / filename)
    LOGGER.info("Отчеты: %s | успешно %s/%s | %s", output, summary["successful_runs"], len(selected), summary["status"])
    return summary
