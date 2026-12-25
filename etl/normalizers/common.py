import json


def json_or_none(value):
    """Сохраняем вложенные данные в виде JSON-строки."""
    if value is None:
        return None

    return json.dumps(value, ensure_ascii=False)


def get_string_attribute(attributes, name):
    """Извлекаем строковое значение атрибута OTLP."""
    for attribute in attributes:
        if attribute.get("key") == name:
            value = attribute.get("value", {})
            return value.get("stringValue")

    return None


def remaining_fields(data, known_fields):
    """Возвращаем поля, не вынесенные в отдельные столбцы."""
    return {
        key: value
        for key, value in data.items()
        if key not in known_fields
    }


def normalize_common(entry, run_id, record):
    resource = entry["resource"]
    scope = entry["scope"]

    resource_context = entry["resource_context"]
    scope_context = entry["scope_context"]

    return {
        "run_id": run_id,

        # Время определим отдельно для логов и метрик.
        "timestamp_ns": None,
        "timestamp": None,

        # Координаты записи в исходном файле.
        "raw_line_number": entry["raw_line_number"],
        "raw_resource_index": entry["raw_resource_index"],
        "raw_scope_index": entry["raw_scope_index"],
        "raw_record_index": entry["raw_record_index"],

        # Идентификацию источников реализуем позднее.
        "service_name": None,
        "source_id": None,
        "source_kind": None,
        "source_method": None,

        # Имя сервиса непосредственно из Raw.
        "resource_service_name": get_string_attribute(
            resource.get("attributes", []),
            "service.name"
        ),

        # Контекст ресурса.
        "resource_attributes_json": json_or_none(
            resource.get("attributes")
        ),
        "resource_schema_url": resource_context.get("schemaUrl"),
        "resource_dropped_attributes_count": resource.get(
            "droppedAttributesCount"
        ),

        # Контекст инструмента сбора телеметрии.
        "scope_name": scope.get("name"),
        "scope_version": scope.get("version"),
        "scope_attributes_json": json_or_none(
            scope.get("attributes")
        ),
        "scope_schema_url": scope_context.get("schemaUrl"),
        "scope_dropped_attributes_count": scope.get(
            "droppedAttributesCount"
        ),

        # Атрибуты конкретной записи.
        "attributes_json": json_or_none(record.get("attributes")),
        "dropped_attributes_count": record.get(
            "droppedAttributesCount"
        ),
        "flags": record.get("flags"),

        "extra_json": None
    }


def collect_extra(entry, record, known_record_fields, additional_context=None):
    """Собираем поля, не представленные в отдельных столбцах."""

    extra = {
        "resource": remaining_fields(
            entry["resource"],
            ("attributes", "droppedAttributesCount")
        ),

        "scope": remaining_fields(
            entry["scope"],
            ("name", "version", "attributes", "droppedAttributesCount")
        ),

        "resource_context": remaining_fields(
            entry["resource_context"],
            ("schemaUrl",)
        ),

        "scope_context": remaining_fields(
            entry["scope_context"],
            ("schemaUrl",)
        ),

        "record": remaining_fields(
            record,
            known_record_fields
        )
    }
    
    # Добавляем специфический контекст сигнала.
    if additional_context is not None:
        extra.update(additional_context)

    # Удаляем пустые группы дополнительных полей.
    extra = {
        key: value
        for key, value in extra.items()
        if value
    }

    return json_or_none(extra) if extra else None