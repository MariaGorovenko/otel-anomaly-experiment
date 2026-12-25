import json


def canonical(value):
    """Стабильное представление вложенных JSON-объектов."""
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":")
    )


def context_key(obj):
    """Сравнение контекста независимо от порядка атрибутов."""
    result = dict(obj)

    if "attributes" in result:
        result["attributes"] = sorted(
            result["attributes"],
            key=canonical
        )

    return canonical(result)