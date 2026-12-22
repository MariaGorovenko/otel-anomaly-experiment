import pyarrow as pa


# Версия схем Staging.
STAGING_SCHEMA_VERSION = "1.0"


# Общие поля таблиц логов и метрик.
COMMON_FIELDS = [

    # Идентификатор наблюдения — из имени ZIP.
    pa.field("run_id", pa.string(), nullable=False),

    # Временные метки.
    pa.field("timestamp_ns", pa.int64()),
    pa.field("timestamp", pa.timestamp("ns", tz="UTC")),

    # Координаты исходной записи в JSONL.
    pa.field("raw_line_number", pa.int64(), nullable=False),
    pa.field("raw_resource_index", pa.int32(), nullable=False),
    pa.field("raw_scope_index", pa.int32(), nullable=False),
    pa.field("raw_record_index", pa.int32(), nullable=False),

    # Идентификация источника телеметрии.
    pa.field("service_name", pa.string()),
    pa.field("source_id", pa.string()),
    pa.field("source_kind", pa.string()),
    pa.field("source_method", pa.string()),
    pa.field("resource_service_name", pa.string()),

    # Информация о ресурсе.
    pa.field("resource_attributes_json", pa.string()),
    pa.field("resource_schema_url", pa.string()),
    pa.field("resource_dropped_attributes_count", pa.uint32()),

    # Информация об instrumentation scope.
    pa.field("scope_name", pa.string()),
    pa.field("scope_version", pa.string()),
    pa.field("scope_attributes_json", pa.string()),
    pa.field("scope_schema_url", pa.string()),
    pa.field("scope_dropped_attributes_count", pa.uint32()),

    # Атрибуты отдельной записи.
    pa.field("attributes_json", pa.string()),
    pa.field("dropped_attributes_count", pa.uint32()),

    # Служебные флаги.
    pa.field("flags", pa.uint32()),

    # Дополнительные исходные поля OTLP.
    pa.field("extra_json", pa.string())
]

# Специфические поля логовых событий.
LOG_FIELDS = [

    # Исходные временные метки.
    pa.field("event_time_ns", pa.int64()),
    pa.field("observed_time_ns", pa.int64()),
    pa.field("timestamp_source", pa.string()),

    # Исходные и нормализованный уровни логирования.
    pa.field("severity_number", pa.int32()),
    pa.field("severity_text", pa.string()),
    pa.field("severity_level", pa.string()),

    # Исходное тело сообщения и извлеченный текст.
    pa.field("body_json", pa.string()),
    pa.field("message", pa.string()),

    # Название события.
    pa.field("event_name", pa.string()),

    # Идентификаторы для связи с трассировками.
    pa.field("trace_id", pa.string()),
    pa.field("span_id", pa.string())
]


# Итоговая схема таблицы логов.
LOGS_SCHEMA = pa.schema(
    COMMON_FIELDS + LOG_FIELDS,
    metadata={
        "schema_version": STAGING_SCHEMA_VERSION,
        "signal": "logs"
    }
)

# Специфические поля метрических точек.
METRIC_FIELDS = [
    pa.field("raw_metric_index", pa.int32(), nullable=False),

    # Описание метрики.
    pa.field("metric_name", pa.string(), nullable=False),
    pa.field("description", pa.string()),
    pa.field("unit", pa.string()),
    pa.field("metric_type", pa.string(), nullable=False),
    pa.field("series_id", pa.string(), nullable=False),

    # Свойства временного ряда.
    pa.field("start_timestamp_ns", pa.int64()),
    pa.field("aggregation_temporality", pa.int32()),
    pa.field("is_monotonic", pa.bool_()),

    # Значения Gauge и Sum.
    pa.field("value_int", pa.int64()),
    pa.field("value_double", pa.float64()),

    # Значения Histogram.
    pa.field("histogram_count", pa.uint64()),
    pa.field("histogram_sum", pa.float64()),
    pa.field("histogram_min", pa.float64()),
    pa.field("histogram_max", pa.float64()),
    pa.field("bucket_counts", pa.list_(pa.uint64())),
    pa.field("explicit_bounds", pa.list_(pa.float64())),

    # Дополнительные измерения.
    pa.field("exemplars_json", pa.string())
]

# Итоговая схема таблицы метрик.
METRICS_SCHEMA = pa.schema(
    COMMON_FIELDS + METRIC_FIELDS,
    metadata={
        "schema_version": STAGING_SCHEMA_VERSION,
        "signal": "metrics"
    }
)