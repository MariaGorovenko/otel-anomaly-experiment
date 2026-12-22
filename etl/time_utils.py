def timestamp_ns(value):
    """Проверка и преобразование наносекундной метки."""
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return None
    try:
        number = int(value)
    except ValueError:
        return None
    return number if 0 < number <= 2**63 - 1 else None