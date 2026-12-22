from .common import normalize_common, json_or_none, collect_extra
from etl.time_utils import timestamp_ns


KNOWN_LOG_FIELDS = (
    "attributes",
    "body",
    "eventName",
    "flags",
    "timeUnixNano",
    "observedTimeUnixNano",
    "severityNumber",
    "severityText",
    "spanId",
    "traceId",
    "droppedAttributesCount"
)


def normalize_severity(number, text):
    """Нормализация уровня логирования."""

    # Определяем уровень по числовому значению.
    if type(number) is int:
        if 1 <= number <= 4:
            return "TRACE"
        elif 5 <= number <= 8:
            return "DEBUG"
        elif 9 <= number <= 12:
            return "INFO"
        elif 13 <= number <= 16:
            return "WARN"
        elif 17 <= number <= 20:
            return "ERROR"
        elif 21 <= number <= 24:
            return "FATAL"

    # Если числовой уровень неизвестен, используем текст.
    if isinstance(text, str):
        text = text.strip().upper()

        if text == "WARNING":
            text = "WARN"

        if text in ["TRACE", "DEBUG", "INFO", "WARN", "ERROR", "FATAL"]:
            return text

    return None


def normalize_log(entry, run_id):
    """Преобразование логового события в запись Staging."""

    record = entry["record"]

    # Получаем общие поля.
    row = normalize_common(entry, run_id, record)

    # 1. Извлекаем оба исходных времени.
    event_time = timestamp_ns(record.get("timeUnixNano"))
    observed_time = timestamp_ns(record.get("observedTimeUnixNano"))

    # 2. Выбираем основное время и его источник.
    if event_time is not None:
        timestamp = event_time
        timestamp_source = "event"

    elif observed_time is not None:
        timestamp = observed_time
        timestamp_source = "observed"

    else:
        timestamp = None
        timestamp_source = None

    # 3. Извлекаем уровень логирования.
    severity_number = record.get("severityNumber")
    severity_text = record.get("severityText")

    # 4. Извлекаем тело сообщения.
    body = record.get("body")
    message = None

    if isinstance(body, dict):
        value = body.get("stringValue")

        if isinstance(value, str):
            message = value

    # 5. Дополняем общие поля специфическими.
    row.update({
        "timestamp_ns": timestamp,
        "timestamp": timestamp,
        "event_time_ns": event_time,
        "observed_time_ns": observed_time,
        "timestamp_source": timestamp_source,

        "severity_number": severity_number,
        "severity_text": severity_text,
        "severity_level": normalize_severity(
            severity_number, severity_text
        ),

        "body_json": json_or_none(body),
        "message": message,

        "event_name": record.get("eventName"),
        "trace_id": record.get("traceId"),
        "span_id": record.get("spanId"),

        "extra_json": collect_extra(
            entry, record, KNOWN_LOG_FIELDS
        )
    })

    return row